import hashlib
import struct
import warnings
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from fastapi import HTTPException, UploadFile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlmodel import Session, select

from app.core.config import settings
from app.domain.documents.models import Document
from app.domain.documents.schemas import DocumentView
from app.domain.jobs.models import Job
from app.domain.jobs.service import view as job_view
from app.domain.shipments.service import owned_shipment
from app.models import User

MAX_FILE = 20 * 1024 * 1024
MAX_PAGES = 20
MAX_PIXELS = 25_000_000
MAX_UNPACKED = 50 * 1024 * 1024
MAX_ROWS = 5000
MEDIA = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def reject(message="文件结构或真实格式无效", status=422):
    raise HTTPException(status, message)


def check_xlsx(path: Path, document_type: str):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = [i.filename for i in entries]
        if len(entries) > 2048 or len(set(names)) != len(names):
            reject("Excel 压缩结构无效")
        total = 0
        for item in entries:
            name = PurePosixPath(item.filename)
            if (
                item.flag_bits & 1
                or name.is_absolute()
                or ".." in name.parts
                or "\\" in item.filename
                or item.compress_type not in (0, 8)
            ):
                reject("拒绝加密或不安全 Excel 压缩结构")
            total += item.file_size
            if total > MAX_UNPACKED:
                reject("Excel 解压总量超过 50 MiB", 413)
            lowered = item.filename.lower()
            if any(
                s in lowered
                for s in (
                    "vbaproject",
                    "macrosheet",
                    "externallink",
                    "embeddings/",
                    "activex/",
                )
            ):
                reject("不支持宏、外部链接或嵌入内容")
        if not {"[Content_Types].xml", "xl/workbook.xml"} <= set(names):
            reject("不是 XLSX 工作簿")
        # Validate central-directory limits before reading any compressed member.
        actual_total = 0
        data_rows = 0
        for item in entries:
            if item.is_dir():
                continue
            with archive.open(item) as member:
                chunks = []
                count = 0
                while chunk := member.read(min(65536, MAX_UNPACKED - actual_total + 1)):
                    count += len(chunk)
                    actual_total += len(chunk)
                    if actual_total > MAX_UNPACKED or count > item.file_size:
                        reject("Excel 实际解压量超限", 413)
                    chunks.append(chunk)
            if count != item.file_size:
                reject("Excel 压缩长度无效")
            if not item.filename.endswith((".xml", ".rels")):
                continue
            root = SafeET.fromstring(b"".join(chunks))
            for node in root.iter():
                local = node.tag.rsplit("}", 1)[-1]
                if local in {"f", "externalReference", "definedName"}:
                    reject("不支持公式、外部引用或定义名称")
                if local == "Relationship":
                    target = node.attrib.get("Target", "")
                    if (
                        node.attrib.get("TargetMode") == "External"
                        or "://" in target
                        or target.startswith("//")
                    ):
                        reject("不支持外部链接")
                if local in {"Override", "Default"}:
                    content_type = node.attrib.get("ContentType", "").lower()
                    if "macroenabled" in content_type or "vba" in content_type:
                        reject("不支持宏")
                if local == "dimension":
                    # Ignore attacker-supplied inflated dimensions in openpyxl below.
                    continue
            if item.filename.startswith("xl/worksheets/") and item.filename.endswith(
                ".xml"
            ):
                rows = [
                    node
                    for node in root.iter()
                    if node.tag.rsplit("}", 1)[-1] == "row"
                    and any(c.tag.rsplit("}", 1)[-1] == "c" for c in node)
                ]
                # The first nonempty row is the sheet header, all later rows are data.
                data_rows += max(0, len(rows) - 1)
                if data_rows > MAX_ROWS:
                    reject("Excel 总数据行超过 5000", 413)
                for row in rows:
                    if int(row.attrib.get("r", "1")) > MAX_ROWS + 2:
                        reject("Excel 行索引超限", 413)
        source = path.open("rb")
        workbook = load_workbook(
            source, read_only=True, data_only=False, keep_links=False
        )
        try:
            if document_type not in ("invoice", "packing_list"):
                reject("XLSX 仅支持发票或装箱单")
            expected = f"wm-document-{document_type}-v1"
            if (
                "_template" not in workbook.sheetnames
                or workbook["_template"]["A1"].value != expected
            ):
                reject("缺少受支持的单证模板标识")
        finally:
            workbook.close()
            source.close()


def validate_file(path: Path, suffix: str, document_type: str) -> str:
    try:
        with path.open("rb") as stream:
            magic = stream.read(8)
        if suffix == ".pdf":
            if not magic.startswith(b"%PDF-"):
                reject()
            with path.open("rb") as stream:
                reader = PdfReader(stream, strict=True)
                if reader.is_encrypted:
                    reject("不支持加密 PDF")
                if len(reader.pages) > MAX_PAGES:
                    reject("PDF 超过 20 页", 413)
                if not reader.pages:
                    reject("PDF 没有页面")
        elif suffix in (".jpg", ".jpeg", ".png"):
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as image:
                    expected = "PNG" if suffix == ".png" else "JPEG"
                    if image.format != expected:
                        reject("扩展名与图片格式不一致")
                    if image.width * image.height > MAX_PIXELS:
                        reject("图片超过 25MP", 413)
                    if getattr(image, "n_frames", 1) != 1:
                        reject("不支持动态图片")
                    image.verify()
                with Image.open(path) as image:
                    image.load()
        elif suffix == ".xlsx":
            if magic[:4] != b"PK\x03\x04":
                reject()
            check_xlsx(path, document_type)
        else:
            reject("仅支持 PDF、JPEG、PNG、XLSX")
    except Image.DecompressionBombError, Image.DecompressionBombWarning:
        reject("图片超过 25MP", 413)
    except (
        PdfReadError,
        UnidentifiedImageError,
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        SafeET.ParseError,
        OSError,
        ValueError,
        KeyError,
        EOFError,
        struct.error,
    ):
        reject()
    return MEDIA[suffix]


def document_view(session, document):
    job = session.get(Job, document.job_id, populate_existing=True)
    return DocumentView(**document.model_dump(), job=job_view(session, job))


def store_document(
    session: Session,
    actor: User,
    shipment_id: UUID,
    upload: UploadFile,
    document_type: str,
    profile: str = "small_parcel",
) -> DocumentView:
    credential_version = actor.credential_version
    owned_shipment(session, actor, shipment_id)
    session.rollback()  # Never hold account/shipment locks during file I/O or parsing.
    if document_type not in (
        "invoice",
        "packing_list",
        "bill_of_lading",
        "customs_declaration",
    ) or profile not in ("small_parcel", "four_documents"):
        reject("单证类型或场景无效")
    if profile == "small_parcel" and document_type not in ("invoice", "packing_list"):
        reject("小包场景仅支持发票和装箱单")
    if upload.filename is None or len(upload.filename) > 512:
        reject("缺少文件名或文件名过长")
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in MEDIA:
        reject("仅支持 PDF、JPEG、PNG、XLSX")
    root = Path(settings.UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    key = uuid4().hex
    path = root / key
    created = False
    committed = False
    try:
        size = 0
        digest = hashlib.sha256()
        with path.open("xb") as target:
            created = True
            while chunk := upload.file.read(65536):
                size += len(chunk)
                if size > MAX_FILE:
                    reject("单文件超过 20 MiB", 413)
                digest.update(chunk)
                target.write(chunk)
        if not size:
            reject("文件为空")
        media = validate_file(path, suffix, document_type)
        source = owned_shipment(session, actor, shipment_id, lock=True)
        if actor.credential_version != credential_version:
            raise HTTPException(401, "登录已失效，请重新登录")
        doc_id = uuid4()
        job = Job(
            owner_id=actor.id,
            shipment_id=source.id,
            input_versions={"shipment": source.version, f"document:{doc_id}": 1},
            payload={
                "document_id": str(doc_id),
                "profile": profile,
                "document_type": document_type,
            },
        )
        session.add(job)
        session.flush()
        document = Document(
            id=doc_id,
            shipment_id=source.id,
            job_id=job.id,
            profile=profile,
            document_type=document_type,
            storage_key=key,
            original_name=upload.filename,
            media_type=media,
            size=size,
            sha256=digest.hexdigest(),
        )
        session.add(document)
        session.flush()
        response = document_view(session, document)
        session.commit()
        committed = True
        return response
    finally:
        if not committed:
            session.rollback()
            if created:
                path.unlink(missing_ok=True)


def owned_document(session, actor, document_id):
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(404, "单证不存在")
    owned_shipment(session, actor, document.shipment_id)
    return document


def list_documents(session, actor, shipment_id):
    from datetime import UTC, datetime

    from app.domain.jobs.service import expire

    owned_shipment(session, actor, shipment_id, lock=True)
    documents = session.exec(
        select(Document)
        .where(Document.shipment_id == shipment_id)
        .order_by(Document.created_at, Document.id)
    ).all()
    for document in documents:
        job = session.get(
            Job, document.job_id, populate_existing=True, with_for_update=True
        )
        expire(job, datetime.now(UTC))
        session.add(job)
    response = [document_view(session, d) for d in documents]
    session.commit()
    return response
