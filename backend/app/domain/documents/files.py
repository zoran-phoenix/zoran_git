import hashlib
import json
import re
import struct
import warnings
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from fastapi import HTTPException, UploadFile
from openpyxl.utils.datetime import from_ISO8601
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
MAX_SHEET_ROW = 100_000
MAX_SHEET_COLUMN = 1024
MAX_EXPANDED_CELLS = 2_000_000
MAX_XML_NODES = 2_000_000
MAX_XML_DEPTH = 64
MAX_XML_TEXT = 128 * 1024 * 1024
MAX_SHARED_STRINGS = 500_000
MAX_XML_VALUE = 1_000_000
MAX_XML_TOKEN = 65536
MAX_XML_NAMESPACE = 1024
CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
WORKBOOK_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
)
WORKBOOK_CONTENT_TYPES = {
    WORKBOOK_CONTENT_TYPE,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml",
    "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    "application/vnd.ms-excel.template.macroEnabled.main+xml",
}
WORKSHEET_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
WORKSHEET_RELATIONSHIP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
FROZEN_ROOT = Path(__file__).resolve().parents[4]


MEDIA = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class CellFormatError(HTTPException):
    def __init__(self, sheet, row, column):
        super().__init__(422, "Excel 单元格编码无效")
        self.sheet, self.row, self.column = sheet, row, column


class BoundedXMLParser(SafeET.DefusedXMLParser):
    """Bound Expat's unfinished-token buffer before callbacks can run."""

    def __init__(self, target):
        super().__init__(target=target, forbid_dtd=True)
        self.fed = 0

    def feed(self, data):
        offset = 0
        while offset < len(data):
            pending = self.fed - self.parser.CurrentByteIndex
            size = min(8192, MAX_XML_TOKEN - pending + 1)
            piece = data[offset : offset + size]
            super().feed(piece)
            self.fed += len(piece)
            offset += len(piece)
            if self.fed - self.parser.CurrentByteIndex > MAX_XML_TOKEN:
                reject("Excel XML token 缓冲超限", 413)
            # ElementTree otherwise retains every distinct expanded name.
            self._names.clear()
            self.parser.intern.clear()


class WorkbookXML:
    """DefusedXMLParser target: validate callbacks without building an XML tree."""

    def __init__(self, document_type, *, frozen_template=False):
        self.order_import = document_type == "shipment"
        self.frozen_template = frozen_template
        self.expected = f"wm-document-{document_type}-v1"
        if frozen_template:
            self.expected = f"WM-DOCUMENT:{document_type}:v1"
        self.nodes = self.text_size = self.strings = self.data_rows = 0
        self.sheets = {}
        self.relationships = {}
        self.relationship_types = {}
        self.content_types = {}
        self.default_types = {}
        self.worksheet_parts = set()
        self.first_cells = {}
        self.marker_strings = set()
        self.workbook_declared = False
        self.invalid_content_types = False
        self.expanded_cells = 0
        self.cell_errors = []

    def part(self, name):
        self.name = name
        self.worksheet = name in self.worksheet_parts
        self.stack = []
        self.header = 0
        self.row_data = False
        self.cell = None
        self.capture = None
        self.value = []
        self.value_size = 0
        self.content_types_root = False
        self.row_index = self.column_index = self.max_row = self.max_column = 0
        self.formula = False

    def bound_coordinates(self, row, column):
        if row < 1 or column < 1:
            reject("Excel 坐标无效")
        if row > MAX_SHEET_ROW or column > MAX_SHEET_COLUMN:
            reject("Excel 行列坐标超限", 413)
        previous = self.max_row * self.max_column
        self.max_row = max(self.max_row, row)
        self.max_column = max(self.max_column, column)
        self.expanded_cells += self.max_row * self.max_column - previous
        if self.expanded_cells > MAX_EXPANDED_CELLS:
            reject("Excel 展开单元格规模超限", 413)

    def coordinate(self, value):
        match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,9})", value)
        if match is None:
            reject("Excel 行列坐标超限或无效", 413)
        column = 0
        for letter in match[1]:
            column = column * 26 + ord(letter) - ord("A") + 1
        row = int(match[2])
        self.bound_coordinates(row, column)
        return row, column

    def start(self, tag, attrs):
        local = tag.rsplit("}", 1)[-1]
        self.nodes += 1
        if self.nodes > MAX_XML_NODES:
            reject("Excel XML 累计节点超限", 413)
        if len(self.stack) >= MAX_XML_DEPTH:
            reject("Excel XML 深度超限", 413)
        self.account(len(tag) + sum(len(k) + len(v) for k, v in attrs.items()))
        self.stack.append(local)
        if self.name == "xl/_rels/workbook.xml.rels" and len(self.stack) == 1:
            if tag != f"{{{RELATIONSHIPS_NS}}}Relationships":
                reject("Excel 工作簿关系结构无效")
        if self.name == "[Content_Types].xml":
            if len(self.stack) == 1:
                self.content_types_root = tag == f"{{{CONTENT_TYPES_NS}}}Types"
                if not self.content_types_root:
                    self.invalid_content_types = True
            elif len(self.stack) != 2 or tag not in {
                f"{{{CONTENT_TYPES_NS}}}Override", f"{{{CONTENT_TYPES_NS}}}Default"
            }:
                self.invalid_content_types = True
            # openpyxl selects main parts by content type, including template types.
            if attrs.get("ContentType") in WORKBOOK_CONTENT_TYPES and (
                tag != f"{{{CONTENT_TYPES_NS}}}Override"
                or attrs.get("PartName") != "/xl/workbook.xml"
                or attrs["ContentType"] != WORKBOOK_CONTENT_TYPE
            ):
                reject("Excel 主工作簿声明不唯一或不受支持")
            if (
                self.content_types_root
                and len(self.stack) == 2
                and tag == f"{{{CONTENT_TYPES_NS}}}Override"
                and attrs.get("PartName") == "/xl/workbook.xml"
            ):
                if attrs.get("ContentType") != WORKBOOK_CONTENT_TYPE:
                    reject("XLSX 工作簿内容类型无效")
                self.workbook_declared = True
            if self.content_types_root and len(self.stack) == 2:
                if tag == f"{{{CONTENT_TYPES_NS}}}Override":
                    key = attrs["PartName"]
                    if not key.startswith("/") or key in self.content_types:
                        reject("Excel 内容类型声明重复或无效")
                    self.content_types[key] = attrs["ContentType"]
                elif tag == f"{{{CONTENT_TYPES_NS}}}Default":
                    key = attrs["Extension"]
                    if key in self.default_types:
                        reject("Excel 默认内容类型重复")
                    self.default_types[key] = attrs["ContentType"]
        if local in {"externalReference", "definedName"} or (local == "f" and not self.order_import):
            reject("不支持公式、外部引用或定义名称")
        if local == "Relationship":
            target = attrs.get("Target", "")
            if (
                attrs.get("TargetMode") == "External"
                or "://" in target
                or target.startswith("//")
            ):
                reject("不支持外部链接")
            if self.name == "xl/_rels/workbook.xml.rels":
                if tag != f"{{{RELATIONSHIPS_NS}}}Relationship" or self.stack != ["Relationships", "Relationship"]:
                    reject("Excel 工作簿关系结构无效")
                relation = attrs["Id"]
                if not relation or relation in self.relationships:
                    reject("Excel 工作簿关系重复")
                if attrs.get("TargetMode", "Internal") != "Internal":
                    reject("不支持外部链接")
                # Reject ambiguous URI spellings rather than disagreeing with openpyxl.
                part = target[1:] if target.startswith("/") else "xl/" + target
                if (not target or any(c in target for c in "\\%?#:")
                    or any(p in {"", ".", ".."} for p in part.split("/"))):
                    reject("Excel 工作簿关系路径无效")
                self.relationships[relation] = part
                self.relationship_types[relation] = attrs["Type"]
        if local in {"Override", "Default"}:
            content_type = attrs.get("ContentType", "").lower()
            if "macroenabled" in content_type or "vba" in content_type:
                reject("不支持宏")
        if local == "sheet" and self.name == "xl/workbook.xml":
            if attrs["name"] in self.sheets:
                reject("Excel 工作表名称重复")
            self.sheets[attrs["name"]] = attrs[
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            ]
        if local == "si":
            self.strings += 1
            if self.strings > MAX_SHARED_STRINGS:
                reject("Excel 共享字符串数量超限", 413)
            self.capture = "si"
            self.value = []
            self.value_size = 0
        if self.worksheet:
            if local == "dimension":
                for value in attrs.get("ref", "A1").split(":"):
                    self.coordinate(value)
            if local == "row":
                self.row_index = int(attrs.get("r", self.row_index + 1))
                self.column_index = 0
                self.bound_coordinates(self.row_index, 1)
                self.row_data = False
            if local == "c":
                self.column_index += 1
                self.cell_row = self.row_index
                if attrs.get("r"):
                    self.cell_row, self.column_index = self.coordinate(attrs["r"])
                self.bound_coordinates(self.cell_row, self.column_index)
                self.cell = (attrs.get("r"), attrs.get("t"))
                self.formula = False
                self.capture = "c"
                self.value = []
                self.value_size = 0
            if local == "f":
                self.formula = True

    def account(self, size):
        self.text_size += size
        if self.text_size > MAX_XML_TEXT:
            reject("Excel XML 累计文本及属性超限", 413)

    def start_ns(self, prefix, uri):
        if len(uri) > MAX_XML_NAMESPACE:
            reject("Excel XML 命名空间超限", 413)
        self.account(len(prefix) + len(uri))

    def end_ns(self, prefix):
        pass

    def data(self, text):
        self.account(len(text))
        if self.capture and self.stack[-1] in {"t", "v"}:
            self.value_size += len(text)
            if self.value_size > MAX_XML_VALUE:
                reject("Excel XML 单值文本超限", 413)
            self.value.append(text)

    def end(self, tag):
        local = tag.rsplit("}", 1)[-1]
        if local == "si":
            if "".join(self.value) == self.expected:
                self.marker_strings.add(self.strings - 1)
            self.capture = None
            self.value = []
        if local == "c" and self.cell is not None:
            value = "".join(self.value)
            if value and not self.formula:
                try:
                    kind = self.cell[1] or "n"
                    if kind == "n":
                        float(value) if any(c in value for c in ".eE") else int(value)
                    elif kind in {"b", "s"}:
                        int(value)
                    elif kind == "d":
                        from_ISO8601(value)
                except (ValueError, OverflowError):
                    if not self.cell_errors:
                        self.cell_errors.append((self.name, self.cell_row, self.column_index))
            self.row_data |= bool(value)
            if self.cell[0] == "A1":
                self.first_cells[self.name] = (self.cell[1], value)
            self.cell = self.capture = None
            self.value = []
        if local == "row" and self.worksheet and self.row_data:
            if self.header >= (2 if self.order_import else 1):
                self.data_rows += 1
                if self.data_rows > MAX_ROWS:
                    reject("Excel 总数据行超过 5000", 413)
            self.header += 1
        self.stack.pop()

    def close(self):
        return None

    def resolve_worksheets(self, names):
        if self.invalid_content_types:
            reject("Excel 内容类型结构无效")
        if not self.workbook_declared:
            reject("缺少有效的 XLSX 工作簿内容类型声明")
        for relation in self.sheets.values():
            part = self.relationships.get(relation)
            if (part not in names or self.relationship_types.get(relation) != WORKSHEET_RELATIONSHIP
                or part in self.worksheet_parts
                or part in {"[Content_Types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"}):
                reject("Excel 工作表关系缺失、重复或类型无效")
            content_type = self.content_types.get("/" + part,
                self.default_types.get(part.rsplit(".", 1)[-1]))
            if content_type != WORKSHEET_CONTENT_TYPE:
                reject("Excel 工作表内容类型无效")
            self.worksheet_parts.add(part)

    def validate_template(self):
        if self.order_import:
            return  # The fixed three-sheet parser validates markers and cell locations.
        if self.frozen_template and set(self.sheets) != {"单证"}:
            reject("冻结评测工作表无效")
        relation = self.sheets.get("单证" if self.frozen_template else "_template")
        name = self.relationships.get(relation)
        cell = self.first_cells.get(name)
        if cell is not None:
            kind, value = cell
            if (kind == "s" and int(value) in self.marker_strings) or (
                kind in {"inlineStr", "str"} and value == self.expected
            ):
                return
        reject("缺少受支持的单证模板标识")


def reject(message="文件结构或真实格式无效", status=422):
    raise HTTPException(status, message)


def check_xlsx(path: Path, document_type: str, *, development_only: bool = False):
    if document_type == "shipment":
        check_xlsx_archive(path, document_type)
        return
    # Only server hash-pinned v2 evaluation files may use this legacy layout.
    anchor = json.loads((FROZEN_ROOT / "eval/manifest.json").read_text(encoding="utf-8"))
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    frozen_template = False
    datasets = ("development",) if development_only else ("development", "acceptance")
    for dataset in datasets:
        data = (FROZEN_ROOT / f"samples/{dataset}/manifest.json").read_bytes()
        if hashlib.sha256(data).hexdigest() != anchor["sets"][dataset]["manifest_sha256"]:
            reject("Frozen manifest hash invalid")
        manifest = json.loads(data)
        if manifest["version"] != 2 or manifest["split"] != dataset:
            reject("Frozen manifest version invalid")
        frozen_template = frozen_template or any(
            entry["format"] == "xlsx" and entry["document_type"] == document_type
            and entry["sha256"] == digest for entry in manifest["files"])
    check_xlsx_archive(path, document_type, frozen_template=frozen_template)


def check_xlsx_archive(path: Path, document_type: str, *, frozen_template=False):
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
                or item.filename.rstrip("/") != name.as_posix()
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
        # Central-directory totals are checked before opening any member.
        if document_type not in ("invoice", "packing_list", "shipment"):
            reject("XLSX 仅支持发票或装箱单")
        target = WorkbookXML(document_type, frozen_template=frozen_template)
        actual_total = 0
        metadata = ["[Content_Types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"]
        if not set(metadata) <= set(names):
            reject("缺少 XLSX 工作簿关系")
        ordered = [archive.getinfo(name) for name in metadata]
        ordered.extend(item for item in entries if item.filename not in metadata)
        for index, item in enumerate(ordered):
            if item.is_dir():
                continue
            parser = None
            if item.filename in target.worksheet_parts or item.filename.lower().endswith((".xml", ".rels")):
                target.part(item.filename)
                parser = BoundedXMLParser(target)
            with archive.open(item) as member:
                count = 0
                while chunk := member.read(min(65536, MAX_UNPACKED - actual_total + 1)):
                    count += len(chunk)
                    actual_total += len(chunk)
                    if actual_total > MAX_UNPACKED or count > item.file_size:
                        reject("Excel 实际解压量超限", 413)
                    if parser is not None:
                        parser.feed(chunk)
                if count != item.file_size:
                    reject("Excel 压缩长度无效")
                if parser is not None:
                    parser.close()
            if index == len(metadata) - 1:
                target.resolve_worksheets(set(names))
        if not target.workbook_declared:
            reject("缺少有效的 XLSX 工作簿内容类型声明")
        target.validate_template()
        if target.cell_errors:
            part, row, column = target.cell_errors[0]
            sheet = next((name for name, relation in target.sheets.items()
                if target.relationships.get(relation) == part), part)
            raise CellFormatError(sheet, row, column)


def validate_file(
    path: Path, suffix: str, document_type: str, *, fixed_excel: bool = False, development_only: bool = False
) -> str:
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
            if fixed_excel:
                # Public v1 has its own strict marker and never needs frozen datasets.
                check_xlsx_archive(path, document_type)
            else:
                check_xlsx(path, document_type, development_only=development_only)
        else:
            reject("仅支持 PDF、JPEG、PNG、XLSX")
    except Image.DecompressionBombError, Image.DecompressionBombWarning:
        reject("图片超过 25MP", 413)
    except (
        PdfReadError,
        UnidentifiedImageError,
        BadZipFile,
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
    *,
    fixed_excel: bool = False,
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
    if fixed_excel and suffix != ".xlsx":
        reject("固定 Excel 单证入口仅支持 .xlsx")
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
        parsed = None
        if fixed_excel:
            from app.domain.documents.excel import parse_document_workbook

            parsed = parse_document_workbook(path, document_type)
            media = MEDIA[suffix]
        else:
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
        if parsed is not None:
            result = {"document_version": 1, "fields": parsed.model_dump(mode="json")["fields"],
                      "details": parsed.model_dump(mode="json")["details"]}
            job.stage = "structure"
            job.status = "succeeded"
            job.attempt = 1
            job.stage_results = {"structure": result}
            job.payload = {**job.payload, "_structure_history": [{"attempt": 1,
                "reservation_id": None, "input_versions": job.input_versions, "result": result}]}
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
