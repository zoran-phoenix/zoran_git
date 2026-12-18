from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import Session, select

from app import crud
from app.core.db import engine
from app.models import UserCreate
from tests.utils.utils import random_email, random_lower_string


def shipment_input():
    items, packages = [str(uuid4()), str(uuid4())], [str(uuid4()), str(uuid4())]
    return {
        "order_reference": "000" + uuid4().hex,
        "origin_address": "深圳市南山区科技路1号",
        "origin_country": "CN",
        "destination_address": "123 Main St",
        "destination_country": "US",
        "destination_postcode": "00123",
        "sender": "深圳发件人 13800000000",
        "recipient": "收件人 +12025550123",
        "expected_days": 10,
        "cargo_category": "普通货",
        "currency": "USD",
        "trade_terms": "DAP",
        "items": [
            {
                "id": items[i],
                "sku": sku,
                "name_cn": "商品" + sku,
                "name_en": "Item " + sku,
                "unit": "pcs",
                "quantity": "10",
                "unit_price": "1.005",
            }
            for i, sku in enumerate(["A", "B"])
        ],
        "packages": [
            {
                "id": p,
                "reference": str(i + 1),
                "length_cm": "20",
                "width_cm": "15",
                "height_cm": "10",
                "actual_weight_kg": "1.2",
            }
            for i, p in enumerate(packages)
        ],
        "allocations": [
            {
                "id": str(uuid4()), "item_id": items[i], "package_id": packages[i], "quantity": "10"
            }
            for i in range(2)
        ],
    }


@pytest.fixture
def actor(db):
    user = crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=random_lower_string()),
    )
    user.must_change_password = False
    db.add(user)
    db.commit()
    return user


def test_packing_and_optimistic_update(db, actor):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import (
        create_shipment,
        shipment_history,
        update_shipment,
    )

    data = ShipmentInput(**shipment_input())
    saved = create_shipment(db, actor, data)
    assert saved.version == 1
    assert sum(a.quantity for a in saved.allocations if a.sku == "A") == Decimal("10")
    assert saved.total_amount == Decimal("20.10")
    updated = data.model_copy(deep=True)
    updated.packages[0].actual_weight_kg = Decimal("2.5")
    changed = update_shipment(db, actor, saved.id, 1, updated)
    assert changed.version == 2
    assert changed.packages[0].id == saved.packages[0].id
    revisions = shipment_history(db, actor, saved.id)
    assert len(revisions) == 1
    assert revisions[0].actor_id == actor.id
    assert revisions[0].old_value["packages"][0]["actual_weight_kg"] == "1.2"
    assert (
        next(
            p
            for p in revisions[0].new_value["packages"]
            if p["id"] == str(updated.packages[0].id)
        )["actual_weight_kg"]
        == "2.5"
    )
    with pytest.raises(HTTPException) as error:
        update_shipment(db, actor, saved.id, 1, data)
    assert error.value.status_code == 409
    assert len(shipment_history(db, actor, saved.id)) == 1


@pytest.mark.parametrize("field", ["quantity", "unit_price"])
@pytest.mark.parametrize("bad", [None, "", "0", "-1", "NaN", "Infinity", "-Infinity"])
def test_invalid_item_numbers(field, bad):
    from app.domain.shipments.schemas import ShipmentInput

    data = shipment_input()
    data["items"][0][field] = bad
    with pytest.raises(ValidationError):
        ShipmentInput(**data)


@pytest.mark.parametrize(
    "field", ["length_cm", "width_cm", "height_cm", "actual_weight_kg"]
)
@pytest.mark.parametrize("bad", [None, "", "0", "-1", "NaN", "Infinity"])
def test_invalid_package_numbers(field, bad):
    from app.domain.shipments.schemas import ShipmentInput

    data = shipment_input()
    data["packages"][0][field] = bad
    with pytest.raises(ValidationError):
        ShipmentInput(**data)


@pytest.mark.parametrize(
    "change",
    [
        "unbalanced",
        "item_reference",
        "package_reference",
        "duplicate",
        "sku",
        "package",
        "currency",
        "owner",
        "missing",
    ],
)
def test_invalid_packing(change):
    from app.domain.shipments.schemas import ShipmentInput

    data = shipment_input()
    if change == "unbalanced":
        data["allocations"][0]["quantity"] = "9"
    if change == "item_reference":
        data["allocations"][0]["item_id"] = str(uuid4())
    if change == "package_reference":
        data["allocations"][0]["package_id"] = str(uuid4())
    if change == "duplicate":
        data["allocations"].append(deepcopy(data["allocations"][0]))
    if change == "sku":
        data["items"][1]["sku"] = "A"
    if change == "package":
        data["packages"][1]["reference"] = "1"
    if change == "currency":
        data["currency"] = "CNY"
    if change == "owner":
        data["owner_id"] = str(uuid4())
    if change == "missing":
        del data["packages"][0]["actual_weight_kg"]
    with pytest.raises(ValidationError):
        ShipmentInput(**data)


def test_concurrent_updates_are_atomic(db, actor):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import (
        create_shipment,
        shipment_history,
        update_shipment,
    )

    data = ShipmentInput(**shipment_input())
    saved = create_shipment(db, actor, data)
    actor_id = actor.id
    ready = Barrier(2)
    from app.models import User

    def write(weight):
        with Session(engine) as connection:
            current = connection.get(User, actor_id)
            changed = data.model_copy(deep=True)
            changed.packages[0].actual_weight_kg = Decimal(weight)
            ready.wait(timeout=10)
            try:
                return update_shipment(
                    connection, current, saved.id, 1, changed
                ).version
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ["2", "3"]))
    assert sorted(results) == [2, 409]
    assert len(shipment_history(db, actor, saved.id)) == 1


def test_same_owner_order_unique_and_unsupported_route_storable(db, actor):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    data = ShipmentInput(**shipment_input())
    data.destination_country = "DE"
    data.cargo_category = "含电池"
    saved = create_shipment(db, actor, data)
    assert saved.order_reference.startswith("000")
    assert saved.destination_country == "DE"
    with pytest.raises(HTTPException) as error:
        create_shipment(db, actor, data)
    assert error.value.status_code == 409
    assert db.exec(select(type(actor)).where(type(actor).id == actor.id)).one()


def test_duplicate_order_update_rolls_back_everything(db, actor):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import (
        create_shipment,
        get_shipment,
        shipment_history,
        update_shipment,
    )

    first = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    second = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    data = ShipmentInput(**shipment_input())
    data.order_reference = first.order_reference
    with pytest.raises(HTTPException) as error:
        update_shipment(db, actor, second.id, 1, data)
    assert error.value.status_code == 409
    assert get_shipment(db, actor, second.id) == second
    assert shipment_history(db, actor, second.id) == []


def test_service_rejects_revoked_actor_from_another_connection(db, actor):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment
    from app.models import User

    actor_id = actor.id
    with Session(engine) as writer:
        current = writer.get(User, actor_id)
        current.credential_version += 1
        writer.add(current)
        writer.commit()
    with pytest.raises(HTTPException) as error:
        create_shipment(db, actor, ShipmentInput(**shipment_input()))
    assert error.value.status_code == 401


@pytest.mark.parametrize("path,cut", [("detail", "shipment"), ("detail", "shipmentitem"), ("list", "shipment"), ("list", "shipmentitem"), ("history", "shipment")])
def test_read_aggregate_is_one_version(db, actor, path, cut):
    from threading import Event
    from time import monotonic

    from sqlalchemy import event, text

    from app.domain.shipments import service
    from app.domain.shipments.schemas import ShipmentInput
    from app.models import User

    original = ShipmentInput(**shipment_input())
    saved = service.create_shipment(db, actor, original)
    actor_id = actor.id
    db.rollback()  # release any read transaction from create
    paused, resume, writer_ready = Event(), Event(), Event()
    writer_pid = []

    def read():
        with Session(engine) as session:
            current = session.get(User, actor_id)

            def pause(_connection, _cursor, statement, _parameters, _context, _executemany):
                if statement.lstrip().startswith("SELECT " + cut + ".") and not paused.is_set():
                    paused.set()
                    assert resume.wait(10)

            connection = session.connection()
            event.listen(connection, "after_cursor_execute", pause)
            try:
                if path == "detail":
                    return service.get_shipment(session, current, saved.id)
                if path == "list":
                    return next(s for s in service.list_shipments(session, current) if s.id == saved.id)
                return service.shipment_history(session, current, saved.id)
            finally:
                event.remove(connection, "after_cursor_execute", pause)

    def write():
        with Session(engine) as session:
            current = session.get(User, actor_id)
            writer_pid.append(session.exec(text("select pg_backend_pid()")).scalar())
            writer_ready.set()
            replacement = ShipmentInput(**shipment_input())  # replaces all child UUIDs
            replacement.order_reference = original.order_reference
            return service.update_shipment(session, current, saved.id, 1, replacement)

    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(read)
        assert paused.wait(10)
        writer = pool.submit(write)
        try:
            assert writer_ready.wait(10)
            deadline = monotonic() + 5
            blocked = False
            with engine.connect() as observer:
                while monotonic() < deadline and not writer.done():
                    blocked = bool(observer.execute(text("select cardinality(pg_blocking_pids(:pid))"), {"pid": writer_pid[0]}).scalar())
                    if blocked:
                        break
            assert blocked or writer.done(), "writer neither completed nor reached a PostgreSQL lock"
        finally:
            resume.set()
        result = reader.result(timeout=10)
        changed = writer.result(timeout=10)
    assert changed.version == 2
    if path == "history":
        assert result == []  # the header read happened before the revision committed
    else:
        assert result.version == 1
        assert {i.id for i in result.items} == {i.id for i in saved.items}
        assert {a.item_id for a in result.allocations} == {i.id for i in saved.items}
