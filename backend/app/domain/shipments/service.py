from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from app.api.deps import require_business_user
from app.domain.shipments.models import (
    Package,
    PackingAllocation,
    Shipment,
    ShipmentItem,
    ShipmentRevision,
)
from app.domain.shipments.schemas import (
    AllocationView,
    ItemInput,
    PackageInput,
    RevisionView,
    ShipmentInput,
    ShipmentView,
)
from app.models import User


def check_actor(session: Session, actor: User, *, lock: bool = False) -> User:
    version = actor.credential_version
    current = session.get(User, actor.id, populate_existing=True, with_for_update=lock)
    if (
        current is None
        or not current.is_active
        or current.credential_version != version
    ):
        raise HTTPException(401, "登录已失效，请重新登录")
    return require_business_user(current)


def owned_shipment(
    session: Session, actor: User, shipment_id: UUID, *, lock: bool = False
) -> Shipment:
    check_actor(session, actor, lock=lock)
    statement = select(Shipment).where(
        Shipment.id == shipment_id, Shipment.owner_id == actor.id
    )
    if lock:
        statement = statement.with_for_update()
    else:
        statement = statement.with_for_update(read=True)
    shipment = session.exec(statement.execution_options(populate_existing=True)).first()
    if shipment is None:
        raise HTTPException(404, "任务不存在")
    return shipment


def view(session: Session, shipment: Shipment) -> ShipmentView:
    items = session.exec(
        select(ShipmentItem)
        .where(ShipmentItem.shipment_id == shipment.id)
        .order_by(ShipmentItem.id)
    ).all()
    packages = session.exec(
        select(Package).where(Package.shipment_id == shipment.id).order_by(Package.id)
    ).all()
    allocations = session.exec(
        select(PackingAllocation)
        .where(PackingAllocation.shipment_id == shipment.id)
        .order_by(PackingAllocation.id)
    ).all()
    skus = {item.id: item.sku for item in items}
    # DTO operands have at most 24 digits; summing N products needs N's digits too.
    with localcontext() as context:
        context.prec = 2 * 24 + len(str(len(items)))
        total = sum(
            ((i.quantity * i.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
             for i in items),
            Decimal("0.00"),
        )
    return ShipmentView(
        **shipment.model_dump(),
        items=[ItemInput.model_validate(i) for i in items],
        packages=[PackageInput.model_validate(p) for p in packages],
        allocations=[
            AllocationView(**a.model_dump(exclude={"shipment_id"}), sku=skus[a.item_id])
            for a in allocations
        ],
        total_amount=total,
    )


def list_shipments(session: Session, actor: User) -> list[ShipmentView]:
    check_actor(session, actor)
    return [
        view(session, s)
        for s in session.exec(
            select(Shipment)
            .where(Shipment.owner_id == actor.id)
            .order_by(Shipment.order_reference)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        ).all()
    ]


def get_shipment(session: Session, actor: User, shipment_id: UUID) -> ShipmentView:
    return view(session, owned_shipment(session, actor, shipment_id))


def shipment_history(
    session: Session, actor: User, shipment_id: UUID
) -> list[RevisionView]:
    owned_shipment(session, actor, shipment_id)
    return [
        RevisionView.model_validate(r)
        for r in session.exec(
            select(ShipmentRevision)
            .where(ShipmentRevision.shipment_id == shipment_id)
            .order_by(ShipmentRevision.version)
        ).all()
    ]


def save_rows(session: Session, shipment: Shipment, data: ShipmentInput):
    for model, rows in (
        (ShipmentItem, data.items),
        (Package, data.packages),
        (PackingAllocation, data.allocations),
    ):
        for row in rows:
            session.add(model(**row.model_dump(), shipment_id=shipment.id))
        session.flush()


def commit(session: Session):
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "订单引用或明细编号已存在，请检查后重试")


def create_shipment(session: Session, actor: User, data: ShipmentInput, *, commit_now: bool = True) -> ShipmentView:
    data = ShipmentInput.model_validate(data.model_dump())
    check_actor(session, actor, lock=True)
    shipment = Shipment(
        **data.model_dump(exclude={"items", "packages", "allocations"}),
        owner_id=actor.id,
    )
    session.add(shipment)
    try:
        session.flush()
        save_rows(session, shipment, data)
        from app.domain.tracking.models import TrackingClock

        session.add(TrackingClock(shipment_id=shipment.id))
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "订单引用或明细编号已存在，请检查后重试")
    result = view(session, shipment)
    if commit_now:
        commit(session)
    return result


def update_shipment(
    session: Session,
    actor: User,
    shipment_id: UUID,
    expected_version: int,
    data: ShipmentInput,
    *,
    commit_now: bool = True,
) -> ShipmentView:
    data = ShipmentInput.model_validate(data.model_dump())
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    if shipment.version != expected_version:
        raise HTTPException(409, "任务已更新，请重新查看后确认")
    from app.domain.quotes.rules import input_signature

    previous = view(session, shipment)
    from app.domain.tracking.models import TrackingEvent

    tracked = set(session.exec(select(TrackingEvent.package_id).where(TrackingEvent.shipment_id == shipment.id)).all())
    if tracked - {p.id for p in data.packages}:
        raise HTTPException(409, "有轨迹历史的包裹不能删除或替换编号，请复制新案例重播")
    old = previous.model_dump(mode="json")
    if input_signature(previous) != input_signature(data):
        shipment.quote_version += 1
    for key, value in data.model_dump(
        exclude={"items", "packages", "allocations"}
    ).items():
        setattr(shipment, key, value)
    shipment.version += 1
    session.add(shipment)
    try:
        for model in (PackingAllocation, ShipmentItem):
            session.exec(delete(model).where(model.shipment_id == shipment.id))
        incoming = {p.id for p in data.packages}
        for package in session.exec(select(Package).where(Package.shipment_id == shipment.id)).all():
            if package.id not in incoming:
                session.delete(package)
        # Free old unique references before assigning swapped references to stable rows.
        for package in session.exec(select(Package).where(Package.shipment_id == shipment.id)).all():
            if package.id in incoming:
                package.reference = str(package.id)
                session.add(package)
        session.flush()
        for row in data.items:
            session.add(ShipmentItem(**row.model_dump(), shipment_id=shipment.id))
        for row in data.packages:
            package = session.get(Package, row.id)
            if package is not None and package.shipment_id != shipment.id:
                raise HTTPException(409, "包裹编号已被使用")
            if package is None:
                package = Package(**row.model_dump(), shipment_id=shipment.id)
            else:
                for key, value in row.model_dump().items():
                    setattr(package, key, value)
            session.add(package)
        session.flush()
        for row in data.allocations:
            session.add(PackingAllocation(**row.model_dump(), shipment_id=shipment.id))
        session.flush()
        result = view(session, shipment)
        new = result.model_dump(mode="json")
        session.add(
            ShipmentRevision(
                shipment_id=shipment.id,
                version=shipment.version,
                actor_id=actor.id,
                old_value=old,
                new_value=new,
            )
        )
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "订单引用或明细编号已存在，请检查后重试")
    if commit_now:
        commit(session)
    return result
