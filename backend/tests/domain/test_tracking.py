from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlmodel import Session, select

from app.core.db import engine
from app.domain.shipments.cases import copy_case
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import get_shipment, update_shipment

pytest_plugins = ["tests.api.test_ownership"]


def active(view, rule=None):
    return [
        a
        for a in view.alerts
        if a.closed_at is None
        and a.corrected_at is None
        and (rule is None or a.rule == rule)
    ]


def advance(db, actor, shipment_id, hours):
    from app.domain.tracking.service import advance_demo

    return advance_demo(db, actor, shipment_id, hours, uuid4())


@pytest.mark.parametrize("scenario", ["early_scan", "blocked_identity"])
def test_fixround2_stable_history_matches_batch(db, business_accounts, scenario):
    from app.domain.shipments.service import create_shipment
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    template = copy_case(db, owner, "delayed")
    data = ShipmentInput.model_validate(
        template.model_dump(
            include=set(ShipmentInput.model_fields), exclude={"allocations"}
        )
        | {"allocations": [a.model_dump(exclude={"sku"}) for a in template.allocations]}
    )
    # Independent tasks share relative facts, never event IDs or package IDs.
    results = []
    for incremental in [True, False]:
        data.order_reference = str(uuid4())
        for allocation in data.allocations:
            allocation.id = uuid4()
        for item in data.items:
            old = item.id
            item.id = uuid4()
            for allocation in data.allocations:
                if allocation.item_id == old:
                    allocation.item_id = item.id
        for package in data.packages:
            old = package.id
            package.id = uuid4()
            for allocation in data.allocations:
                if allocation.package_id == old:
                    allocation.package_id = package.id
        task = create_shipment(db, owner, data)
        start = get_tracking(db, owner, task.id).demo_now
        package_id = task.packages[0].id

        def event(day, code, package_id=package_id, start=start):
            return EventInput(
                id=uuid4(),
                package_id=package_id,
                event_time=start + timedelta(days=day),
                code=code,
                description=code,
            )

        dispatch = event(0, "dispatched")
        late = (
            [event(1, "in_transit")]
            if scenario == "early_scan"
            else [event(3, "clearance_blocked"), event(4, "clearance_released")]
        )
        initial = (
            [dispatch]
            if scenario == "early_scan"
            else [dispatch, event(5, "clearance_blocked")]
        )
        record_events(db, owner, task.id, initial)
        before = advance(db, owner, task.id, 144)
        rule = "no_update" if scenario == "early_scan" else "clearance_blocked"
        original = active(before, rule)[0]
        if incremental:
            for item in late:
                after = record_events(db, owner, task.id, [item])
                retained = next(a for a in after.alerts if a.id == original.id)
                assert retained.source_event_id == original.source_event_id
                assert retained.triggered_at == original.triggered_at
                if scenario == "blocked_identity" and item == late[0]:
                    assert retained.corrected_at == after.demo_now
                    assert retained.closed_at is None
                assert all(
                    a.closed_at is None or a.closed_at >= a.triggered_at
                    for a in after.alerts
                )
            if scenario == "early_scan":
                assert retained.corrected_at == after.demo_now
                assert retained.closed_at is None and retained.recovery_event_id is None
            else:
                assert retained.corrected_at is None
                assert retained.closed_at is None
        else:
            after = record_events(db, owner, task.id, list(reversed(late)))
            retained = next(a for a in after.alerts if a.id == original.id)
            assert retained.source_event_id == original.source_event_id
            assert retained.triggered_at == original.triggered_at
        real = [a for a in after.alerts if a.rule == rule and a.corrected_at is None]
        if scenario == "early_scan":
            assert len(real) == 1
            assert real[0].source_event_id == late[0].id
            assert real[0].triggered_at == start + timedelta(days=4, microseconds=1)
            assert real[0].closed_at is None
        else:
            assert len(real) == 2
            assert real[0].source_event_id == late[0].id
            assert real[0].triggered_at == start + timedelta(days=3)
            assert real[0].closed_at == late[1].event_time
            assert real[0].recovery_event_id == late[1].id
            assert real[1].id == original.id
            assert real[1].source_event_id == initial[1].id
            assert real[1].triggered_at == start + timedelta(days=5)
            assert real[1].closed_at is None
        assert record_events(db, owner, task.id, late) == after
        future = event(8, "delivered")
        future_view = record_events(db, owner, task.id, [future])
        assert future_view.alerts == after.alerts
        assert future_view.events == after.events
        assert record_events(db, owner, task.id, [future]) == future_view
        # Compare real rounds independently of IDs and explicitly corrected history.
        results.append(
            sorted(
                (
                    a.rule,
                    a.triggered_at - start,
                    a.closed_at - start if a.closed_at else None,
                )
                for a in after.alerts
                if a.corrected_at is None
            )
        )
        recovered = advance(db, owner, task.id, 48)
        assert not active(recovered)
    assert results[0] == results[1]


def test_alert_threshold_and_recovery(db, business_accounts):
    from app.domain.tracking.service import get_tracking

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "delayed")
    initial = get_tracking(db, owner, task.id)
    assert initial.delay_calculation == "no_selection"
    assert active(advance(db, owner, task.id, 72)) == []
    risk = advance(db, owner, task.id, 1)
    assert [a.kind for a in active(risk)] == ["suspected"] * 2
    assert all(a.rule == "no_update" for a in active(risk))
    assert all(e.event_time <= risk.demo_now for e in risk.events)
    recovered = advance(db, owner, task.id, 227)
    assert recovered.shipment_status == "delivered"
    assert active(recovered) == []
    assert all(a.recovery_event_id for a in recovered.alerts)


@pytest.mark.parametrize("hours", [0, -1, 721, True, 1.5, "1"])
def test_invalid_advance(db, business_accounts, hours):
    from app.domain.tracking.service import advance_demo

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "normal")
    with pytest.raises(HTTPException) as error:
        advance_demo(db, owner, task.id, hours, uuid4())
    assert error.value.status_code == 422
    db.rollback()


def test_idempotent_future_and_partial_delivery(db, business_accounts):
    from app.domain.tracking.service import advance_demo, get_tracking

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "normal")
    initial = get_tracking(db, owner, task.id)
    request_id = uuid4()
    first = advance_demo(db, owner, task.id, 120, request_id)
    replay = advance_demo(db, owner, task.id, 120, request_id)
    assert replay == first
    assert first.demo_now == initial.demo_now + timedelta(hours=120)
    assert first.shipment_status == "partially_delivered"
    assert len({e.id for e in first.events}) == len(first.events)
    assert not active(first)
    assert advance(db, owner, task.id, 24).shipment_status == "delivered"
    assert advance_demo(
        db, owner, task.id, 120, request_id
    ).demo_now == initial.demo_now + timedelta(hours=144)
    with pytest.raises(HTTPException) as error:
        advance_demo(db, owner, task.id, 1, request_id)
    assert error.value.status_code == 409
    db.rollback()


@pytest.mark.parametrize(
    "case_id,rule",
    [
        ("clearance-blocked", "clearance_blocked"),
        ("delivery-failed", "delivery_failed"),
    ],
)
def test_explicit_recovery_and_second_round(db, business_accounts, case_id, rule):
    owner = business_accounts[0][0]
    task = copy_case(db, owner, case_id)
    normal = advance(db, owner, task.id, 24)
    assert active(normal) == []  # ordinary clearance
    blocked = advance(db, owner, task.id, 24)
    first = active(blocked, rule)[0]
    assert first.kind == "reported" and first.source_event_id
    recovered = advance(db, owner, task.id, 24)
    assert not active(recovered, rule)
    assert next(a for a in recovered.alerts if a.id == first.id).recovery_event_id
    second = advance(db, owner, task.id, 24)
    assert active(second, rule)[0].id != first.id
    done = advance(db, owner, task.id, 72)
    assert done.shipment_status == "delivered" and not active(done)
    for package in task.packages:
        assert (
            len(
                [
                    a
                    for a in done.alerts
                    if a.rule == rule and a.package_id == package.id
                ]
            )
            == 2
        )


def test_event_dedup_and_history_are_immutable(db, business_accounts):
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "normal")
    initial = get_tracking(db, owner, task.id)
    event = EventInput(
        id=uuid4(),
        package_id=task.packages[0].id,
        event_time=initial.demo_now + timedelta(hours=2),
        code="in_transit",
        description="新的模拟扫描",
    )
    added = record_events(db, owner, task.id, [event, event])
    assert added.events == initial.events
    replay = record_events(db, owner, task.id, [event])
    assert replay.tracking_version == added.tracking_version
    changed = event.model_copy(update={"description": "不能篡改"})
    with pytest.raises(HTTPException) as error:
        record_events(db, owner, task.id, [changed])
    assert error.value.status_code == 409
    db.rollback()
    foreign = copy_case(db, business_accounts[1][0], "normal")
    invalid = event.model_copy(
        update={"id": uuid4(), "package_id": foreign.packages[0].id}
    )
    with pytest.raises(HTTPException) as error:
        record_events(db, owner, task.id, [invalid])
    assert error.value.status_code == 422
    db.rollback()
    visible = advance(db, owner, task.id, 2)
    assert sum(e.id == event.id for e in visible.events) == 1


def test_late_history_and_large_step_retain_incidents(db, business_accounts):
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "clearance-blocked")
    done = advance(db, owner, task.id, 168)
    assert not active(done)
    assert len([a for a in done.alerts if a.rule == "clearance_blocked"]) == 4
    initial_count = len(done.alerts)
    historical = EventInput(
        id=uuid4(),
        package_id=task.packages[0].id,
        event_time=done.demo_now - timedelta(hours=140),
        code="clearance_blocked",
        description="晚到的历史受阻事件",
    )
    after = record_events(db, owner, task.id, [historical])
    assert after.shipment_status == "delivered"
    assert not active(after)
    assert len(after.alerts) >= initial_count
    assert any(e.id == historical.id for e in after.events)
    assert get_tracking(db, owner, task.id) == after
    db.rollback()


@pytest.mark.parametrize("incremental", [False, True])
@pytest.mark.parametrize("existing_block", [False, True])
def test_late_events_replay_rounds(db, business_accounts, incremental, existing_block):
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "delayed")
    start = get_tracking(db, owner, task.id).demo_now
    package_id = task.packages[0].id

    def event(day, code):
        return EventInput(
            id=uuid4(),
            package_id=package_id,
            event_time=start + timedelta(days=day),
            code=code,
            description=code,
        )

    block = event(3, "clearance_blocked")
    release = event(4, "clearance_released")
    second = event(5, "clearance_blocked")
    future = event(7, "clearance_released")
    advance(db, owner, task.id, 144)
    first_id = None
    if existing_block:
        before = record_events(db, owner, task.id, [block])
        first_id = active(before, "clearance_blocked")[0].id
        batch = [release, second, future]
    else:
        batch = [block, release, future]
    if incremental:
        for item in batch:
            result = record_events(db, owner, task.id, [item])
    else:
        result = record_events(db, owner, task.id, list(reversed(batch)))
    rounds = [a for a in result.alerts if a.rule == "clearance_blocked"]
    assert len(rounds) == (2 if existing_block else 1)
    first = rounds[0]
    assert first.source_event_id == block.id
    assert first.triggered_at == block.event_time
    assert first.closed_at == release.event_time
    assert first.recovery_event_id == release.id
    if existing_block:
        assert first.id == first_id
        assert rounds[1].source_event_id == second.id
        assert rounds[1].closed_at is None
        assert len(active(result, "clearance_blocked")) == 1
    assert future.id not in {e.id for e in result.events}
    assert record_events(db, owner, task.id, batch + batch) == result
    later = advance(db, owner, task.id, 24)
    assert not active(later, "clearance_blocked")
    assert {a.id for a in rounds} <= {a.id for a in later.alerts}


@pytest.mark.parametrize(
    "rule,recovery",
    [
        ("clearance_blocked", "clearance_released"),
        ("clearance_blocked", "out_for_delivery"),
        ("delivery_failed", "out_for_delivery"),
        ("delivery_failed", "delivered"),
        ("no_update", "in_transit"),
    ],
)
def test_late_recovery_uses_rule_event_not_last_scan(
    db, business_accounts, rule, recovery
):
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "delayed")
    start = get_tracking(db, owner, task.id).demo_now
    package_id = task.packages[0].id
    advance(db, owner, task.id, 144)
    if rule != "no_update":
        record_events(
            db,
            owner,
            task.id,
            [
                EventInput(
                    id=uuid4(),
                    package_id=package_id,
                    event_time=start + timedelta(days=3),
                    code=rule,
                    description=rule,
                )
            ],
        )
    before = get_tracking(db, owner, task.id)
    first = next(a for a in active(before, rule) if a.package_id == package_id)
    release = EventInput(
        id=uuid4(),
        package_id=package_id,
        event_time=start + timedelta(days=4),
        code=recovery,
        description=recovery,
    )
    scan = release.model_copy(
        update={
            "id": uuid4(),
            "event_time": start + timedelta(days=5),
            "code": "in_transit",
        }
    )
    after = record_events(db, owner, task.id, [scan, release])
    closed = next(a for a in after.alerts if a.id == first.id)
    assert closed.recovery_event_id == release.id
    assert closed.closed_at == release.event_time
    assert record_events(db, owner, task.id, [release, scan]) == after


def test_late_delivery_closes_delay_and_future_input_preserves_history(
    db, business_accounts
):
    from app.domain.quotes.service import create_quote, select_quote
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "delayed")
    start = get_tracking(db, owner, task.id).demo_now
    quote = create_quote(db, owner, task.id)
    select_quote(db, owner, quote.id, 1, "standard")
    late = advance(db, owner, task.id, 240)
    first = active(late, "delay")[0]
    delivered = EventInput(
        id=uuid4(),
        package_id=first.package_id,
        event_time=start + timedelta(days=9),
        code="delivered",
        description="补录送达",
    )
    future = delivered.model_copy(
        update={
            "id": uuid4(),
            "event_time": start + timedelta(days=15),
            "code": "in_transit",
        }
    )
    scheduled = record_events(db, owner, task.id, [future])
    assert scheduled.alerts == late.alerts
    scan = delivered.model_copy(
        update={
            "id": uuid4(),
            "event_time": start + timedelta(days=10),
            "code": "in_transit",
        }
    )
    after = record_events(db, owner, task.id, [scan, delivered])
    closed = next(a for a in after.alerts if a.id == first.id)
    assert closed.closed_at == delivered.event_time
    assert closed.recovery_event_id == delivered.id
    assert record_events(db, owner, task.id, [delivered, scan]) == after


def test_advance_and_edit_serialize_without_losing_events(db, business_accounts):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.domain.tracking.models import TrackingEvent
    from app.domain.tracking.service import advance_demo, get_tracking
    from app.models import User

    owner_id = business_accounts[0][0].id
    task = copy_case(db, business_accounts[0][0], "clearance-blocked")
    before = {
        e.id
        for e in db.exec(
            select(TrackingEvent).where(TrackingEvent.shipment_id == task.id)
        ).all()
    }
    data = ShipmentInput.model_validate(
        task.model_dump(
            include=set(ShipmentInput.model_fields), exclude={"allocations"}
        )
        | {"allocations": [a.model_dump(exclude={"sku"}) for a in task.allocations]}
    )
    data.recipient = "并发编辑收件人"
    db.rollback()
    barrier = Barrier(2)

    def run(edit):
        with Session(engine) as session:
            actor = session.get(User, owner_id)
            barrier.wait(timeout=10)
            if edit:
                return update_shipment(session, actor, task.id, 1, data)
            return advance_demo(session, actor, task.id, 48, uuid4())

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, [True, False]))
    with Session(engine) as fresh:
        actor = fresh.get(User, owner_id)
        assert get_shipment(fresh, actor, task.id).recipient == data.recipient
        assert (
            len(active(get_tracking(fresh, actor, task.id), "clearance_blocked")) == 2
        )
        assert {
            e.id
            for e in fresh.exec(
                select(TrackingEvent).where(TrackingEvent.shipment_id == task.id)
            ).all()
        } == before


def test_advance_failure_rolls_back_all_state(db, business_accounts):
    from sqlalchemy import event

    from app.domain.tracking.service import advance_demo, get_tracking

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "clearance-blocked")
    before = get_tracking(db, owner, task.id)
    db.rollback()
    request_id = uuid4()

    def reject_commit(_session):
        raise RuntimeError("injected boundary failure")

    event.listen(db, "before_commit", reject_commit)
    try:
        with pytest.raises(RuntimeError, match="injected boundary failure"):
            advance_demo(db, owner, task.id, 48, request_id)
    finally:
        event.remove(db, "before_commit", reject_commit)
        db.rollback()
    assert get_tracking(db, owner, task.id) == before
    db.rollback()
    after = advance_demo(db, owner, task.id, 48, request_id)
    assert after.demo_now == before.demo_now + timedelta(hours=48)
    assert after.tracking_version == before.tracking_version + 1


def test_tracking_read_holds_aggregate_consistent(db, business_accounts):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import text

    from app.domain.tracking.service import advance_demo, get_tracking
    from app.models import User

    owner_id = business_accounts[0][0].id
    task = copy_case(db, business_accounts[0][0], "normal")
    db.rollback()
    ready, completed = Event(), Event()

    def advance_in_another_session():
        with Session(engine) as session:
            session.exec(text("SET LOCAL statement_timeout = '8s'"))
            actor = session.get(User, owner_id)
            pid = session.exec(text("SELECT pg_backend_pid()")).scalar_one()
            writer_pid.append(pid)
            ready.set()
            result = advance_demo(session, actor, task.id, 24, uuid4())
            completed.set()
            return result

    writer_pid = []
    with ThreadPoolExecutor(1) as pool:
        first = get_tracking(db, business_accounts[0][0], task.id)
        future = pool.submit(advance_in_another_session)
        assert ready.wait(5)
        from time import monotonic

        deadline = monotonic() + 5
        with engine.connect() as observer:
            while True:
                if observer.execute(
                    text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                    {"pid": writer_pid[0]},
                ).scalar_one():
                    break
                assert monotonic() < deadline
        assert not completed.is_set()
        assert get_tracking(db, business_accounts[0][0], task.id) == first
        db.rollback()
        assert future.result(timeout=10).demo_now == first.demo_now + timedelta(
            hours=24
        )


def test_owner_and_api_boundaries(client, db, business_accounts):
    owner, headers = business_accounts[0]
    task = copy_case(db, owner, "normal")
    url = f"/api/v1/shipments/{task.id}/tracking"
    body = {"hours": 24, "request_id": str(uuid4())}
    assert client.get(url).status_code == 401
    for _, foreign in business_accounts[1:]:
        assert client.get(url, headers=foreign).status_code == 404
        assert (
            client.post(url + "/advance", headers=foreign, json=body).status_code == 404
        )
    for hours in [0, -1, 721, True, 1.5, "1"]:
        assert (
            client.post(
                url + "/advance", headers=headers, json={**body, "hours": hours}
            ).status_code
            == 422
        )
    response = client.post(url + "/advance", headers=headers, json=body)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["simulated"] is True
    assert all(
        datetime.fromisoformat(e["event_time"])
        <= datetime.fromisoformat(data["demo_now"])
        for e in data["events"]
    )
    assert "planned" not in response.text and "schedule" not in response.text
    assert client.post(url + "/advance", headers=headers, json=body).json() == data


def test_selection_threshold_stale_keeps_history(db, business_accounts):
    from app.domain.quotes.service import create_quote, get_quotes, select_quote
    from app.domain.tracking.schemas import EventInput
    from app.domain.tracking.service import get_tracking, record_events

    owner = business_accounts[0][0]
    task = copy_case(db, owner, "delayed")
    quote = create_quote(db, owner, task.id)
    select_quote(db, owner, quote.id, 1, "standard")
    boundary = advance(db, owner, task.id, 192)
    assert not active(boundary, "delay")
    late = advance(db, owner, task.id, 1)
    assert len(active(late, "delay")) == 2
    ids = {a.id for a in late.alerts}
    data = ShipmentInput.model_validate(
        task.model_dump(
            include=set(ShipmentInput.model_fields), exclude={"allocations"}
        )
        | {"allocations": [a.model_dump(exclude={"sku"}) for a in task.allocations]}
    )
    data.packages[0].actual_weight_kg *= 2
    update_shipment(db, owner, task.id, 1, data)
    stale = get_tracking(db, owner, task.id)
    assert stale.delay_calculation == "stale_selection"
    assert {a.id for a in stale.alerts} == ids
    assert all(a.closed_at is None for a in stale.alerts)
    assert get_quotes(db, owner, task.id)[0].selection.stale
    scan = EventInput(
        id=uuid4(),
        package_id=task.packages[0].id,
        event_time=stale.demo_now - timedelta(hours=1),
        code="in_transit",
        description="报价失效后补录扫描",
    )
    rescanned = record_events(db, owner, task.id, [scan])
    assert {a.id for a in active(rescanned, "delay")} == {
        a.id for a in active(stale, "delay")
    }
    delivered = scan.model_copy(
        update={
            "id": uuid4(),
            "event_time": stale.demo_now,
            "code": "delivered",
        }
    )
    recovered = record_events(db, owner, task.id, [delivered])
    delay = next(
        a
        for a in recovered.alerts
        if a.rule == "delay" and a.package_id == delivered.package_id
    )
    assert delay.closed_at == delivered.event_time
    assert delay.recovery_event_id == delivered.id
    db.rollback()


def test_copy_clock_uuid_source_and_edit_safety(db, business_accounts):
    from hashlib import sha256
    from pathlib import Path

    from app.domain.tracking.models import TrackingEvent
    from app.domain.tracking.service import get_tracking

    owner, other = business_accounts[0][0], business_accounts[1][0]
    for case_id in ["normal", "delayed", "clearance-blocked", "delivery-failed"]:
        source = Path(f"/app/samples/cases/{case_id}.json")
        before = sha256(source.read_bytes()).hexdigest()
        a, b = copy_case(db, owner, case_id), copy_case(db, other, case_id)
        a_events = db.exec(
            select(TrackingEvent).where(TrackingEvent.shipment_id == a.id)
        ).all()
        b_events = db.exec(
            select(TrackingEvent).where(TrackingEvent.shipment_id == b.id)
        ).all()
        assert a_events and {e.id for e in a_events}.isdisjoint(e.id for e in b_events)
        assert {e.package_id for e in a_events} == {p.id for p in a.packages}
        original = get_tracking(db, other, b.id)
        advance(db, owner, a.id, 24)
        assert get_tracking(db, other, b.id) == original
        assert sha256(source.read_bytes()).hexdigest() == before
        db.rollback()
    data = ShipmentInput.model_validate(
        a.model_dump(include=set(ShipmentInput.model_fields), exclude={"allocations"})
        | {"allocations": [r.model_dump(exclude={"sku"}) for r in a.allocations]}
    )
    data.recipient = "安全修改"
    updated = update_shipment(db, owner, a.id, 1, data)
    assert {p.id for p in updated.packages} == {p.id for p in a.packages}
    assert len(
        db.exec(select(TrackingEvent).where(TrackingEvent.shipment_id == a.id)).all()
    ) == len(a_events)
    old_id = data.packages[0].id
    data.packages[0].id = uuid4()
    for row in data.allocations:
        if row.package_id == old_id:
            row.package_id = data.packages[0].id
    with pytest.raises(HTTPException) as error:
        update_shipment(db, owner, a.id, 2, data)
    assert error.value.status_code == 409
    db.rollback()
    assert get_shipment(db, owner, a.id).version == 2
    db.rollback()


@pytest.mark.parametrize("same_request", [True, False])
def test_concurrent_advance(db, business_accounts, same_request):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.domain.tracking.service import advance_demo, get_tracking
    from app.models import User

    owner = business_accounts[0][0]
    owner_id = owner.id
    task = copy_case(db, owner, "normal")
    initial = get_tracking(db, owner, task.id)
    db.rollback()
    barrier = Barrier(2)
    request_id = uuid4()

    def run(_):
        with Session(engine) as session:
            actor = session.get(User, owner_id)
            barrier.wait(timeout=10)
            return advance_demo(
                session, actor, task.id, 24, request_id if same_request else uuid4()
            )

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, range(2)))
    final = get_tracking(db, owner, task.id)
    assert final.demo_now == initial.demo_now + timedelta(
        hours=24 if same_request else 48
    )
    assert final.tracking_version == initial.tracking_version + (
        1 if same_request else 2
    )
    db.rollback()
