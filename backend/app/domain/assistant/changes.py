from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import TypeAdapter, ValidationError
from sqlmodel import Session, select

from app.domain.assistant.models import PendingChange
from app.domain.assistant.schemas import (
    ChangePatch,
    ChangeResult,
    DocumentChange,
    PackageChange,
    PendingChangeView,
)
from app.domain.audits import service as audits
from app.domain.audits.dependencies import signature
from app.domain.audits.schemas import RevisionPatch
from app.domain.quotes.rules import input_signature
from app.domain.shipments.models import Package
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import (
    check_actor,
    commit,
    owned_shipment,
    update_shipment,
    view,
)
from app.models import User


def utc_now():
    return datetime.now(UTC)


def shipment_input(source):
    data = source.model_dump(include=set(ShipmentInput.model_fields))
    data["allocations"] = [a.model_dump(exclude={"sku"}) for a in source.allocations]
    return data


def prepare(session, actor, target_id, expected_version, patch):
    check_actor(session, actor, lock=True)
    if isinstance(patch, DocumentChange):
        document, shipment = audits.locked_document(session, actor, target_id)
        if document.version != expected_version:
            raise HTTPException(409, "单证已更新，请重新预览")
        current = audits.current_revision(session, document)
        if current is None or current.id != patch.revision_id:
            raise HTTPException(409, "提取修订已更新，请重新预览")
        values = current.model_dump(mode="json", include={"fields", "details"})
        detail_fields = {d["id"]: d["fields"] for d in values["details"]}
        groups = [(values["fields"], patch.fields)]
        for identifier, fields in patch.details.items():
            if identifier not in detail_fields:
                raise HTTPException(422, "单证明细不存在")
            groups.append((detail_fields[identifier], fields))
        for fields, edits in groups:
            for name, edit in edits.items():
                if name not in fields:
                    raise HTTPException(422, "只能修改当前提取修订已有的规范字段")
                fields[name].update(edit.model_dump(exclude_unset=True))
        revision_patch = RevisionPatch.model_validate(values)
        result = audits.prepare_revision(session, actor, document, revision_patch)
        new = result.model_dump(mode="json", include={"fields", "details"})
        old = current.model_dump(mode="json", include={"fields", "details"})
        if old == new:
            raise HTTPException(422, "没有字段变化")
        return shipment.id, current.id, old, new, ["audits"], revision_patch

    if isinstance(patch, PackageChange):
        candidate = session.get(Package, target_id)
        if candidate is None:
            raise HTTPException(404, "包裹不存在")
        shipment = owned_shipment(session, actor, candidate.shipment_id, lock=True)
    else:
        shipment = owned_shipment(session, actor, target_id, lock=True)
    if shipment.version != expected_version:
        raise HTTPException(409, "任务已更新，请重新预览")
    previous = view(session, shipment)
    raw = shipment_input(previous)
    edits = patch.model_dump(exclude_unset=True, exclude={"kind"})
    if isinstance(patch, PackageChange):
        edits = {"packages": {target_id: edits}}
    for collection in ("items", "packages", "allocations"):
        if collection not in edits:
            continue
        rows = {row["id"]: row for row in raw[collection]}
        for identifier, fields in edits.pop(collection).items():
            if identifier not in rows:
                raise HTTPException(422, "修改行必须属于当前任务")
            if collection == "allocations":
                rows[identifier]["quantity"] = fields
            else:
                rows[identifier].update(fields)
    raw.update(edits)
    updated = ShipmentInput.model_validate(raw)
    before = ShipmentInput.model_validate(shipment_input(previous))
    old, new = before.model_dump(mode="json"), updated.model_dump(mode="json")
    if old == new:
        raise HTTPException(422, "没有字段变化")
    invalidation = []
    if input_signature(before) != input_signature(updated):
        invalidation.extend(["quotes", "selection"])
    from app.domain.shipments.schemas import AllocationView

    skus = {item.id: item.sku for item in updated.items}
    candidate = previous.model_copy(update={
        **{name: getattr(updated, name) for name in ShipmentInput.model_fields},
        "allocations": [AllocationView(**a.model_dump(), sku=skus[a.item_id]) for a in updated.allocations],
    })
    if signature(previous) != signature(candidate):
        invalidation.append("audits")
    return shipment.id, None, old, new, invalidation, updated


def validated_prepare(session, actor, target_id, expected_version, patch):
    try:
        patch = TypeAdapter(ChangePatch).validate_python(patch)
        return patch, prepare(session, actor, target_id, expected_version, patch)
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_context=False)) from error


def preview_change(
    session: Session, actor: User, target_id: UUID, expected_version: int, patch: ChangePatch
) -> PendingChangeView:
    patch, (shipment_id, revision_id, old, new, invalidation, _) = validated_prepare(
        session, actor, target_id, expected_version, patch
    )
    now = utc_now()
    record = PendingChange(
        owner_id=actor.id, shipment_id=shipment_id, target_id=target_id,
        target_type=patch.kind, expected_version=expected_version,
        source_revision_id=revision_id, patch=patch.model_dump(mode="json", exclude_unset=True) | {"kind": patch.kind},
        old_value=old, new_value=new, invalidation=invalidation,
        created_at=now, expires_at=now + timedelta(minutes=15),
    )
    session.add(record)
    session.commit()
    return PendingChangeView.model_validate(record)


def confirm_change(session: Session, actor: User, pending_change_id: UUID) -> ChangeResult:
    check_actor(session, actor, lock=True)
    # Resolve only this owner's parent before locking owner → shipment → confirmation.
    candidate = session.exec(select(PendingChange).where(
        PendingChange.id == pending_change_id, PendingChange.owner_id == actor.id
    )).first()
    if candidate is None:
        raise HTTPException(404, "待确认修改不存在")
    owned_shipment(session, actor, candidate.shipment_id, lock=True)
    record = session.get(PendingChange, pending_change_id, populate_existing=True, with_for_update=True)
    if record.result is not None:
        result = ChangeResult.model_validate(record.result)
        session.commit()
        return result
    if utc_now() >= record.expires_at:
        raise HTTPException(409, "修改预览已过期，请重新预览")
    patch, (_, revision_id, old, new, invalidation, data) = validated_prepare(
        session, actor, record.target_id, record.expected_version, record.patch
    )
    if revision_id != record.source_revision_id or old != record.old_value or new != record.new_value or invalidation != record.invalidation:
        raise HTTPException(409, "修改来源已变化，请重新预览")
    if isinstance(patch, DocumentChange):
        saved = audits.save_revision(session, actor, record.target_id, record.expected_version, data, commit_now=False)
        version = saved.document_version
    else:
        saved = update_shipment(session, actor, record.shipment_id, record.expected_version, data, commit_now=False)
        version = saved.version
    result = ChangeResult(result_id=uuid4(), pending_change_id=record.id,
        target_id=record.target_id, target_type=record.target_type, version=version,
        snapshot=saved.model_dump(mode="json"), invalidation=invalidation)
    record.result = result.model_dump(mode="json")
    session.add(record)
    commit(session)
    return result
