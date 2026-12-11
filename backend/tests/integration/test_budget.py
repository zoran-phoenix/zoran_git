from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlmodel import Session, delete

from app.core.config import settings
from app.core.db import engine
from tests.domain.test_shipments import actor as actor_fixture

actor = actor_fixture


@pytest.mark.parametrize("workspace", [
    "https://evil.test", "ws-a.evil.test", "ws-a/path", "ws-a?x", "ws-a@evil",
    "ws-A", "ws-a\n", "ws-", "ws-" + "a" * 61, " ",
])
def test_malformed_workspace_rejected_before_reservation(db, actor, budget, monkeypatch, workspace):
    from sqlmodel import select

    from app.domain.budget.models import UsageReservation

    monkeypatch.setattr(settings, "MODEL_PROVIDER", "qwen")
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace, raising=False)
    with pytest.raises(HTTPException) as error:
        budget.model_configuration()
    assert error.value.status_code == 503
    with pytest.raises(HTTPException):
        budget.reserve_usage(db, actor, uuid4(), 1, 1)
    assert not db.exec(select(UsageReservation)).all()


@pytest.mark.parametrize("provider,workspace,endpoint", [
    ("qwen", "ws-vojr9kcccllpqein", "https://ws-vojr9kcccllpqein.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"),
    ("qwen", None, "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    ("qwen", "", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    ("deepseek", "ws-vojr9kcccllpqein", "https://api.deepseek.com"),
])
def test_endpoint_price_snapshot(db, actor, budget, monkeypatch, provider, workspace, endpoint):
    from app.domain.budget.models import UsageReservation

    monkeypatch.setattr(settings, "MODEL_PROVIDER", provider)
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace, raising=False)
    result = budget.reserve_usage(db, actor, uuid4(), 1, 1)
    row = db.get(UsageReservation, result.id)
    assert row.endpoint == endpoint
    assert row.input_price == settings.MODEL_INPUT_CNY_PER_MILLION
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", "ws-other", raising=False)
    budget.settle_usage(db, result.id, 1, 1)
    db.refresh(row)
    assert row.endpoint == endpoint


@pytest.fixture
def budget(db, monkeypatch):
    from app.domain.budget import service
    from app.domain.budget.models import BudgetMonth, UsageReservation

    db.rollback()
    db.exec(delete(UsageReservation))
    db.exec(delete(BudgetMonth))
    db.commit()
    for key, value in {
        "MODEL_PROVIDER": "deepseek",
        "MODEL_NAME": "test-model",
        "MODEL_INPUT_CNY_PER_MILLION": Decimal("1000000"),
        "MODEL_OUTPUT_CNY_PER_MILLION": Decimal("1000000"),
        "MODEL_MAX_OUTPUT_TOKENS": 100,
        "MODEL_TIMEOUT_SECONDS": 30,
    }.items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(
        service, "utc_now", lambda: datetime(2026, 12, 31, 15, 59, 59, tzinfo=UTC)
    )
    yield service
    db.rollback()
    db.exec(delete(UsageReservation))
    db.exec(delete(BudgetMonth))
    db.commit()


def compete(fn):
    barrier = Barrier(2)

    def run(n):
        with Session(engine) as session:
            barrier.wait(timeout=10)
            return fn(session, n)

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(run, range(2)))


def test_atomic_budget_and_cross_month_unknown_usage(db, actor, budget, monkeypatch):
    from app.domain.budget.models import BudgetMonth
    from app.models import User

    other = User(
        email=f"{uuid4()}@example.com",
        hashed_password="unused",
        must_change_password=False,
    )
    db.add(other)
    db.commit()
    owners = [actor.id, other.id]
    results = compete(
        lambda s, n: budget.reserve_usage(s, s.get(User, owners[n]), uuid4(), 10, 10)
    )
    assert (
        sum(r.is_approved for r in results) == 2
    )  # concurrent creation of the month row
    summary = budget.get_usage(db, actor)
    assert summary.spent_estimate + summary.reserved == Decimal("40")
    assert not budget.reserve_usage(db, actor, uuid4(), 1, 1).is_approved
    approved = results[0]
    unknown = budget.settle_usage(db, approved.id, None, None)
    assert unknown.reserved == approved.reserved
    assert unknown.status == "uncertain"
    monkeypatch.setattr(
        budget, "utc_now", lambda: datetime(2026, 12, 31, 16, tzinfo=UTC)
    )
    assert budget.settle_usage(db, approved.id, 1, 1).status == "uncertain"
    settled = budget.reconcile_usage(
        db, approved.id, 1, 1, evidence="provider receipt abc"
    )
    assert settled.month == "2026-12"
    assert settled.spent_estimate == Decimal("2")
    new = budget.reserve_usage(db, actor, uuid4(), 1, 1)
    assert new.month == "2027-01"
    row = db.get(BudgetMonth, "2027-01")
    row.spent_estimate = Decimal("36")
    db.add(row)
    db.commit()
    last = compete(
        lambda s, n: budget.reserve_usage(s, s.get(User, owners[n]), uuid4(), 1, 1)
    )
    assert sum(r.is_approved for r in last) == 1
    assert budget.get_usage(db, actor).reserved == Decimal("4")
    assert not budget.reserve_usage(db, actor, uuid4(), 1, 1).is_approved


def test_idempotency_owner_scope_and_concurrent_settlement(db, actor, budget):
    from app.models import User

    owner_id = actor.id
    request_id = uuid4()
    results = compete(
        lambda s, _: budget.reserve_usage(s, s.get(User, owner_id), request_id, 10, 10)
    )
    assert results[0].id == results[1].id
    assert budget.get_usage(db, actor).reserved == Decimal("20")
    with pytest.raises(HTTPException) as conflict:
        budget.reserve_usage(db, actor, request_id, 11, 10)
    assert conflict.value.status_code == 409
    db.rollback()
    other = User(
        email=f"{uuid4()}@example.com",
        hashed_password="unused",
        must_change_password=False,
        is_superuser=True,
    )
    db.add(other)
    db.commit()
    own = budget.reserve_usage(db, other, request_id, 1, 1)
    assert own.id != results[0].id
    assert len(budget.get_usage(db, other).calls) == 1
    with pytest.raises(HTTPException) as hidden:
        budget.get_reservation(db, other, results[0].id)
    assert hidden.value.status_code == 404
    db.rollback()
    settled = compete(lambda s, _: budget.settle_usage(s, results[0].id, 3, 4))
    assert all(r.spent_estimate == Decimal("7") for r in settled)
    summary = budget.get_usage(db, actor)
    assert summary.spent_estimate == Decimal("7")
    assert summary.reserved == Decimal("2")
    with pytest.raises(HTTPException):
        budget.settle_usage(db, results[0].id, 4, 4)


def test_price_snapshot_overrun_pause_and_demo_independence(
    db, actor, budget, monkeypatch
):
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment
    from app.domain.tracking.service import advance_demo
    from tests.domain.test_shipments import shipment_input

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    advance_demo(db, actor, shipment.id, 720, uuid4())
    reservation = budget.reserve_usage(db, actor, uuid4(), 1, 1)
    assert reservation.month == "2026-12"
    monkeypatch.setattr(settings, "MODEL_INPUT_CNY_PER_MILLION", Decimal("1"))
    monkeypatch.setattr(settings, "MODEL_NAME", "changed")
    result = budget.settle_usage(db, reservation.id, 50, 1)
    assert result.spent_estimate == Decimal("51")
    summary = budget.get_usage(db, actor)
    assert summary.pause_reason == "actual_exceeded_reserve"
    assert summary.remaining == Decimal("-11")
    assert not budget.reserve_usage(db, actor, uuid4(), 1, 1).is_approved


@pytest.mark.parametrize(
    "name,value",
    [
        ("MODEL_INPUT_CNY_PER_MILLION", None),
        ("MODEL_OUTPUT_CNY_PER_MILLION", None),
        ("MODEL_INPUT_CNY_PER_MILLION", Decimal("0")),
        ("MODEL_OUTPUT_CNY_PER_MILLION", Decimal("-1")),
        ("MODEL_PROVIDER", None),
        ("MODEL_PROVIDER", "https://evil.example"),
        ("MODEL_NAME", None),
        ("MODEL_MAX_OUTPUT_TOKENS", 0),
        ("MODEL_TIMEOUT_SECONDS", -1),
    ],
)
def test_missing_or_invalid_configuration(db, actor, budget, monkeypatch, name, value):
    monkeypatch.setattr(settings, name, value)
    with pytest.raises(HTTPException) as denied:
        budget.reserve_usage(db, actor, uuid4(), 1, 1)
    assert denied.value.status_code == 503
    db.rollback()
    assert budget.get_usage(db, actor).reserved == 0


@pytest.mark.parametrize(
    "inputs,outputs", [(0, 1), (-1, 1), (1, 0), (1, -1), (True, 1), (1, 101), (1.5, 1)]
)
def test_positive_limits(db, actor, budget, inputs, outputs):
    with pytest.raises(HTTPException) as denied:
        budget.reserve_usage(db, actor, uuid4(), inputs, outputs)
    assert denied.value.status_code == 422


@pytest.mark.parametrize(
    "field,expected", [("is_active", 401), ("must_change_password", 403)]
)
def test_actor_rechecked(db, actor, budget, field, expected):
    setattr(actor, field, field == "must_change_password")
    db.add(actor)
    db.commit()
    for call in [
        lambda: budget.reserve_usage(db, actor, uuid4(), 1, 1),
        lambda: budget.get_usage(db, actor),
    ]:
        with pytest.raises(HTTPException) as denied:
            call()
        assert denied.value.status_code == expected
        db.rollback()


def test_unknown_invalid_tokens_and_explicit_reconciliation(db, actor, budget):
    r = budget.reserve_usage(db, actor, uuid4(), 3, 3)
    for tokens in [(-1, 1), (True, 1), (1.2, 1)]:
        with pytest.raises(HTTPException):
            budget.settle_usage(db, r.id, *tokens)
        db.rollback()
    assert budget.settle_usage(db, r.id, 1, None).reserved == Decimal("6")
    with pytest.raises(HTTPException):
        budget.reconcile_usage(db, r.id, 1, 1, evidence=" ")
    db.rollback()
    result = budget.reconcile_usage(
        db, r.id, 0, 0, evidence="provider confirms zero charged tokens"
    )
    assert result.spent_estimate == 0
    assert result.reserved == 0


def test_conservative_estimator():
    from app.domain.budget.service import estimate_input_tokens

    assert estimate_input_tokens("中文abc") >= len("中文abc".encode())
    with pytest.raises(ValueError):
        estimate_input_tokens("")


def test_usage_http_permissions_and_redaction(db, actor, budget, client, caplog):
    from datetime import timedelta

    from app.core.security import create_access_token
    from app.models import User

    token = create_access_token(
        actor.id, timedelta(minutes=5), actor.credential_version
    )
    headers = {"Authorization": f"Bearer {token}"}
    with caplog.at_level("INFO", logger="app.domain.budget.service"):
        own = budget.reserve_usage(db, actor, uuid4(), 2, 2)
        budget.settle_usage(db, own.id, None, None)
    other = User(
        email=f"{uuid4()}@example.com",
        hashed_password="secret-password-marker",
        must_change_password=False,
    )
    db.add(other)
    db.commit()
    foreign = budget.reserve_usage(db, other, uuid4(), 3, 3)
    response = client.get("/api/v1/usage/", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["reserved"] == "10.000000000000000000"
    assert len(payload["calls"]) == 1
    assert payload["calls"][0]["status"] == "uncertain"
    assert str(foreign.id) not in response.text
    assert client.get(f"/api/v1/usage/{foreign.id}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/usage/{uuid4()}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/usage/{own.id}", headers=headers).status_code == 200
    assert client.get("/api/v1/usage/").status_code == 401
    for forbidden in [
        "endpoint",
        "timeout_seconds",
        "reconciliation_evidence",
        "hashed_password",
        "api_key",
        "secret-password-marker",
        other.email,
    ]:
        assert forbidden not in response.text
        assert forbidden not in caplog.text
    assert "budget_settlement" in caplog.text
    actor.must_change_password = True
    db.add(actor)
    db.commit()
    assert client.get("/api/v1/usage/", headers=headers).status_code == 403
    actor.must_change_password, actor.is_active = False, False
    db.add(actor)
    db.commit()
    assert client.get("/api/v1/usage/", headers=headers).status_code == 401


def test_fractional_decimal_cost_and_price_snapshot(db, actor, budget, monkeypatch):
    monkeypatch.setattr(
        settings, "MODEL_INPUT_CNY_PER_MILLION", Decimal("1.123456789012")
    )
    monkeypatch.setattr(
        settings, "MODEL_OUTPUT_CNY_PER_MILLION", Decimal("2.987654321098")
    )
    r = budget.reserve_usage(db, actor, uuid4(), 3, 4)
    assert r.reserved == Decimal("0.000015320987651428")
    monkeypatch.setattr(settings, "MODEL_INPUT_CNY_PER_MILLION", None)
    result = budget.settle_usage(db, r.id, 1, 2)
    assert result.spent_estimate == Decimal("0.000007098765431208")
    assert result.input_price == Decimal("1.123456789012")
    assert budget.get_usage(db, actor).pause_reason == "model_unconfigured"


def test_replay_keeps_original_month_and_does_not_reapprove_settled(
    db, actor, budget, monkeypatch
):
    request_id = uuid4()
    r = budget.reserve_usage(db, actor, request_id, 2, 3)
    monkeypatch.setattr(
        budget, "utc_now", lambda: datetime(2026, 12, 31, 16, tzinfo=UTC)
    )
    repeated = budget.reserve_usage(db, actor, request_id, 2, 3)
    assert repeated.id == r.id
    assert repeated.month == "2026-12"
    budget.settle_usage(db, r.id, 1, 1)
    repeated = budget.reserve_usage(db, actor, request_id, 2, 3)
    assert not repeated.is_approved
    assert budget.get_usage(db, actor).reserved == 0


def test_overrun_below_limit_still_pauses(db, actor, budget):
    r = budget.reserve_usage(db, actor, uuid4(), 1, 1)
    budget.settle_usage(db, r.id, 2, 1)
    assert budget.get_usage(db, actor).remaining == Decimal("37")
    assert not budget.reserve_usage(db, actor, uuid4(), 1, 1).is_approved


def test_new_month_creation_race_for_entire_budget(db, actor, budget):
    from app.models import User

    other = User(
        email=f"{uuid4()}@example.com",
        hashed_password="unused",
        must_change_password=False,
    )
    db.add(other)
    db.commit()
    owners = [actor.id, other.id]
    results = compete(
        lambda s, n: budget.reserve_usage(s, s.get(User, owners[n]), uuid4(), 20, 20)
    )
    assert sum(r.is_approved for r in results) == 1
    assert budget.get_usage(db, actor).reserved == Decimal("40")


def test_extreme_actual_preserves_all_decimal_digits(db, actor, budget, monkeypatch):
    from decimal import localcontext

    monkeypatch.setattr(
        settings, "MODEL_INPUT_CNY_PER_MILLION", Decimal("39000000.123456789012")
    )
    monkeypatch.setattr(
        settings, "MODEL_OUTPUT_CNY_PER_MILLION", Decimal("0.000000000001")
    )
    r = budget.reserve_usage(db, actor, uuid4(), 1, 1)
    result = budget.settle_usage(db, r.id, 2147483647, 1)
    with localcontext() as ctx:
        ctx.prec = 60
        expected = (
            Decimal(2147483647) * Decimal("39000000.123456789012")
            + Decimal("0.000000000001")
        ) / Decimal("1000000")
    assert result.spent_estimate == expected
    assert budget.get_usage(db, actor).spent_estimate == expected
    with localcontext() as ctx:
        ctx.prec = 60
        expected_remaining = Decimal("40") - expected
    assert budget.get_usage(db, actor).remaining == expected_remaining
