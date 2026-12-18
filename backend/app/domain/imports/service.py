import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from sqlmodel import Session, select

from app.core.config import settings
from app.domain.documents.files import MAX_FILE, CellFormatError, validate_file
from app.domain.imports.models import ImportPreflight
from app.domain.imports.parser import SHEETS, parse_workbook
from app.domain.imports.schemas import ImportErrorView, ImportPreview, ImportResult
from app.domain.shipments.models import Shipment
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import check_actor, commit, create_shipment
from app.models import User


def snapshot_hash(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def preflight_import(session: Session, actor: User, upload: UploadFile) -> ImportPreview:
    check_actor(session, actor)
    credential = actor.credential_version
    owner_id = actor.id
    session.rollback()
    if not upload.filename or Path(upload.filename).suffix.lower() != ".xlsx":
        raise HTTPException(422, "仅支持固定订单 .xlsx 模板")
    root = Path(settings.UPLOAD_DIR) / "imports"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{uuid4().hex}.xlsx"
    persisted = False
    try:
        digest = hashlib.sha256()
        size = 0
        with path.open("xb") as stream:
            while chunk := upload.file.read(65536):
                size += len(chunk)
                if size > MAX_FILE:
                    raise HTTPException(413, "单文件超过 20 MiB")
                stream.write(chunk)
                digest.update(chunk)
        errors = []
        shipments, order_rows = [], {}
        try:
            validate_file(path, ".xlsx", "shipment")
            shipments, errors, order_rows = parse_workbook(path)
        except CellFormatError as exc:
            sheet = exc.sheet
            labels = list(SHEETS[sheet]) if sheet in SHEETS else []
            field = labels[exc.column - 1] if exc.column <= len(labels) else f"第{exc.column}列"
            errors = [ImportErrorView(sheet=sheet, row=exc.row, field=field, message=exc.detail)]
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            errors = [ImportErrorView(sheet="工作簿", row=1, field="文件", message=str(exc.detail))]
        check_actor(session, actor, lock=True)
        if actor.credential_version != credential or actor.id != owner_id:
            raise HTTPException(401, "登录已失效，请重新登录")
        if order_rows:
            existing = session.exec(select(Shipment.order_reference).where(
                Shipment.owner_id == owner_id, Shipment.order_reference.in_(order_rows))).all()
            errors.extend(ImportErrorView(sheet="发货任务", row=order_rows[ref], field="订单号", message="当前用户订单号已存在") for ref in existing)
        file_hash = digest.hexdigest()
        snapshot = {"file_hash": file_hash, "owner_id": str(owner_id), "version": 1,
            "shipments": [s.model_dump(mode="json") for s in shipments],
            "errors": [e.model_dump() for e in errors], "order_count": len(order_rows)}
        record = ImportPreflight(owner_id=owner_id, storage_path=str(path), file_hash=file_hash,
            snapshot=snapshot, snapshot_hash=snapshot_hash(snapshot))
        session.add(record)
        session.commit()
        persisted = True
        return ImportPreview(id=record.id, file_hash=file_hash, order_count=len(order_rows), errors=errors)
    finally:
        if not persisted:
            path.unlink(missing_ok=True)


def confirm_import(session: Session, actor: User, preflight_id: UUID) -> ImportResult:
    check_actor(session, actor, lock=True)
    record = session.exec(select(ImportPreflight).where(ImportPreflight.id == preflight_id,
        ImportPreflight.owner_id == actor.id).with_for_update().execution_options(populate_existing=True)).first()
    if record is None:
        raise HTTPException(404, "预检不存在")
    if snapshot_hash(record.snapshot) != record.snapshot_hash or record.snapshot["file_hash"] != record.file_hash or record.snapshot["owner_id"] != str(actor.id):
        raise HTTPException(409, "预检快照已变化，请重新上传预检")
    path = Path(record.storage_path)
    if not path.is_file():
        raise HTTPException(409, "预检源文件已变化，请重新上传")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != record.file_hash:
            raise HTTPException(409, "预检源文件已变化，请重新上传")
    if record.shipment_ids is not None:
        return ImportResult(shipment_ids=record.shipment_ids)
    if record.snapshot["errors"]:
        raise HTTPException(422, "预检存在错误，不能导入")
    data = [ShipmentInput.model_validate(s) for s in record.snapshot["shipments"]]
    existing = session.exec(select(Shipment.id).where(Shipment.owner_id == actor.id,
        Shipment.order_reference.in_([s.order_reference for s in data]))).first()
    if existing is not None:
        raise HTTPException(409, "订单号已被创建，请重新上传预检")
    # One outer transaction owns all shipment rows and the persisted replay result.
    ids = [create_shipment(session, actor, s, commit_now=False).id for s in data]
    record.shipment_ids = [str(i) for i in ids]
    session.add(record)
    commit(session)
    return ImportResult(shipment_ids=ids)
