from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.domain.shipments.schemas import ShipmentInput
from tests.domain.test_shipments import actor as quote_actor  # noqa: F401
from tests.domain.test_shipments import shipment_input


@pytest.fixture
def actor(quote_actor):  # noqa: F811
    return quote_actor


def quote_input(days=12):
    data = shipment_input()
    data["expected_days"] = days
    for p, dimensions, weight in zip(
        data["packages"], [(10, 10, 10), (30, 20, 20)], ["0.5", "1"], strict=True
    ):
        p.update(
            dict(
                zip(
                    ["length_cm", "width_cm", "height_cm"],
                    map(str, dimensions),
                    strict=True,
                )
            )
        )
        p["actual_weight_kg"] = weight
    return ShipmentInput(**data)


def test_per_package_rounding_and_selection():
    from app.domain.quotes.rules import calculate_quotes, recommend

    quotes = calculate_quotes(quote_input())
    economy = next(q for q in quotes if q.channel_id == "economy")
    assert economy.package_fees == [Decimal("60.00"), Decimal("126.00")]
    assert economy.total == Decimal("186.00")
    assert recommend(calculate_quotes(quote_input(8))).channel_name == "演示标准专线"
    assert recommend(calculate_quotes(quote_input(2))) is None


@pytest.mark.parametrize(
    "weight,expected",
    [("0.5", "0.5"), ("0.5001", "1"), ("20", "20"), ("20.0001", "20.5")],
)
def test_rounding_and_weight_limit(weight, expected):
    from app.domain.quotes.rules import calculate_quotes

    data = quote_input()
    data.packages[0].actual_weight_kg = Decimal(weight)
    q = next(q for q in calculate_quotes(data) if q.channel_id == "economy")
    assert q.packages[0].chargeable_weight_kg == Decimal(expected)
    assert q.eligible == (Decimal(expected) <= 20)


@pytest.mark.parametrize(
    "channel_id,weight,rounded,eligible,first_fee,second_fee",
    [
        ("economy", "0.00000001", "0.5", True, "60", "126"),
        ("standard", "0.00000001", "0.5", True, "83", "167"),
        ("priority", "0.00000001", "0.5", True, "120", "272"),
        ("economy", "0.5", "0.5", True, "60", "126"),
        ("economy", "0.50000001", "1", True, "82", "126"),
        ("economy", "20", "20", True, "918", "126"),
        ("economy", "20.00000001", "20.5", False, "940", "126"),
        ("standard", "30", "30", True, "1735", "167"),
        ("standard", "30.00000001", "30.5", False, "1763", "167"),
        ("priority", "30", "30", True, "2362", "272"),
        ("priority", "30.00000001", "30.5", False, "2400", "272"),
    ],
)
def test_valid_dto_minimum_and_weight_boundaries(
    channel_id, weight, rounded, eligible, first_fee, second_fee
):
    from app.domain.quotes.rules import calculate_quotes

    payload = quote_input().model_dump()
    payload["packages"][0].update(
        actual_weight_kg=weight,
        length_cm="0.00000001",
        width_cm="0.00000001",
        height_cm="0.00000001",
    )
    data = ShipmentInput.model_validate(payload)
    q = next(q for q in calculate_quotes(data) if q.channel_id == channel_id)
    assert q.packages[0].chargeable_weight_kg == Decimal(rounded)
    assert q.packages[0].basis == "实重"
    assert q.eligible == eligible
    assert bool(q.packages[0].reasons) == (not eligible)
    assert not q.packages[1].reasons
    assert q.package_fees == [Decimal(first_fee), Decimal(second_fee)]
    assert q.total == sum(q.package_fees)


@pytest.mark.parametrize(
    "channel_id,rounded,first_fee,second_fee",
    [
        (
            "economy",
            "166666666666666666666666166666666666666666667",
            "7333333333333333333333311333333333333333333386",
            "126",
        ),
        (
            "standard",
            "166666666666666666666666166666666666666666667",
            "9333333333333333333333305333333333333333333407",
            "167",
        ),
        (
            "priority",
            "199999999999999999999999400000000000000000000.5",
            "15199999999999999999999954400000000000000000120",
            "272",
        ),
    ],
)
def test_valid_dto_maximum_dimension_product(
    channel_id, rounded, first_fee, second_fee
):
    from decimal import localcontext

    from app.domain.quotes.rules import calculate_quotes, recommend

    # Positive permits 24 digits with 8 decimal places: 16 integer digits.
    payload = quote_input().model_dump()
    payload["packages"][0].update(
        actual_weight_kg="0.00000001",
        length_cm="9999999999999999.99999999",
        width_cm="9999999999999999.99999999",
        height_cm="9999999999999999.99999999",
    )
    data = ShipmentInput.model_validate(payload)
    quotes = calculate_quotes(data)
    q = next(q for q in quotes if q.channel_id == channel_id)
    assert q.packages[0].chargeable_weight_kg == Decimal(rounded)
    assert q.packages[0].basis == "体积重"
    assert len(q.packages[0].reasons) == 3
    assert not q.packages[1].reasons
    assert not q.eligible
    assert recommend(quotes) is None
    assert q.package_fees == [Decimal(first_fee), Decimal(second_fee)]
    with localcontext() as context:
        context.prec = 100
        assert q.total == Decimal(first_fee) + Decimal(second_fee)
        assert q.total == sum(q.package_fees)
    assert q.total.is_finite()
    assert all(p.volumetric_weight_kg.is_finite() for p in q.packages)


@pytest.mark.parametrize(
    "field,value",
    [("cargo_category", v) for v in ["带电", "液体", "粉末", "危险品", "unknown"]]
    + [("origin_country", "US"), ("destination_country", "CN")],
)
def test_unsupported(field, value):
    from app.domain.quotes.rules import calculate_quotes

    data = quote_input()
    setattr(data, field, value)
    with pytest.raises(HTTPException) as error:
        calculate_quotes(data)
    assert error.value.status_code == 422


def test_snapshot_stale_and_unrelated_edit(db, actor):
    from app.domain.quotes.service import create_quote, get_quotes, select_quote
    from app.domain.shipments.service import create_shipment, update_shipment

    data = quote_input()
    shipment = create_shipment(db, actor, data)
    snapshot = create_quote(db, actor, shipment.id)
    assert snapshot.input_version == 1
    assert snapshot.currency == "CNY"
    selected = select_quote(db, actor, snapshot.id, 1, "economy")
    assert selected.channel_id == "economy"
    data.recipient = "另一个收件人"
    shipment = update_shipment(db, actor, shipment.id, 1, data)
    assert not get_quotes(db, actor, shipment.id)[0].stale
    select_quote(db, actor, snapshot.id, 1, "economy")
    data.packages[0].actual_weight_kg = Decimal("2")
    update_shipment(db, actor, shipment.id, shipment.version, data)
    assert get_quotes(db, actor, shipment.id)[0].stale
    with pytest.raises(HTTPException) as error:
        select_quote(db, actor, snapshot.id, 1, "economy")
    assert error.value.status_code == 409
    fresh = create_quote(db, actor, shipment.id)
    select_quote(db, actor, fresh.id, 2, "standard")
    historical = next(
        q for q in get_quotes(db, actor, shipment.id) if q.id == snapshot.id
    )
    assert historical.selection.channel_id == "economy"
    assert historical.selection.stale


@pytest.mark.parametrize(
    "channel_id,dimensions,eligible",
    [
        ("economy", ("100", "50", "50"), False),  # volume exceeds weight limit
        ("economy", ("100", "1", "1"), True),
        ("economy", ("100.0001", "1", "1"), False),
        ("economy", ("80", "60", "60"), False),
        ("standard", ("120", "1", "1"), True),
        ("standard", ("120.0001", "1", "1"), False),
        ("priority", ("120", "1", "1"), True),
        ("economy", ("100", "99", "1"), True),
        ("economy", ("100", "99.0001", "1"), False),
        ("standard", ("120", "119", "1"), True),
        ("standard", ("120", "119.0001", "1"), False),
    ],
)
def test_dimensions(channel_id, dimensions, eligible):
    from app.domain.quotes.rules import calculate_quotes

    data = quote_input()
    (
        data.packages[0].length_cm,
        data.packages[0].width_cm,
        data.packages[0].height_cm,
    ) = map(Decimal, dimensions)
    q = next(q for q in calculate_quotes(data) if q.channel_id == channel_id)
    assert q.eligible == eligible
    if not eligible:
        assert any("包裹 1" in reason for reason in q.reasons)
        assert len(q.packages) == 2


def test_tie_breaks_and_signature():
    from app.domain.quotes.rules import calculate_quotes, input_signature, recommend

    quotes = calculate_quotes(quote_input())
    tied = [q.model_copy(update={"total": Decimal("100")}) for q in quotes]
    assert recommend(tied).channel_id == "priority"
    tied = [q.model_copy(update={"days_max": 5}) for q in tied]
    assert recommend(list(reversed(tied))).channel_id == "economy"
    data = quote_input()
    signature = input_signature(data)
    data.packages.reverse()
    data.packages[0].actual_weight_kg = Decimal("1.0000")
    data.recipient = "无关修改"
    data.packages[0].reference = "新的显示编号"
    assert input_signature(data) == signature
    data.destination_postcode = "99999"
    assert input_signature(data) != signature


@pytest.mark.parametrize(
    "field,value",
    [("origin_address", ""), ("destination_postcode", ""), ("currency", "CNY")],
)
def test_missing_required_and_usd_only(field, value):
    from pydantic import ValidationError

    from app.domain.quotes.rules import calculate_quotes

    data = quote_input()
    setattr(data, field, value)
    with pytest.raises(ValidationError):
        calculate_quotes(data)


def test_quote_api_owner_and_stale(client, db, actor):
    from datetime import timedelta

    from app import crud
    from app.core.security import create_access_token
    from app.domain.shipments.service import create_shipment, update_shipment
    from app.models import UserCreate
    from tests.utils.utils import random_email

    shipment = create_shipment(db, actor, quote_input(8))

    def headers(user):
        return {
            "Authorization": "Bearer "
            + create_access_token(
                user.id, timedelta(minutes=5), user.credential_version
            )
        }

    url = f"/api/v1/shipments/{shipment.id}/quotes"
    assert client.post(url).status_code == 401
    response = client.post(url, headers=headers(actor))
    assert response.status_code == 201
    snapshot = response.json()
    assert snapshot["recommended_channel_id"] == "standard"
    selection_url = f"/api/v1/quotes/{snapshot['id']}/selection"
    body = {"expected_version": 1, "channel_id": "standard"}
    assert (
        client.post(selection_url, headers=headers(actor), json=body).status_code == 200
    )
    assert (
        client.post(
            selection_url,
            headers=headers(actor),
            json={**body, "channel_id": "economy"},
        ).status_code
        == 422
    )
    for admin in [False, True]:
        other = crud.create_user(
            session=db,
            user_create=UserCreate(
                email=random_email(), password="quote-test-password", is_superuser=admin
            ),
        )
        other.must_change_password = False
        db.add(other)
        db.commit()
        assert client.get(url, headers=headers(other)).status_code == 404
        assert client.post(url, headers=headers(other)).status_code == 404
        assert (
            client.post(selection_url, headers=headers(other), json=body).status_code
            == 404
        )
    changed = quote_input()
    # Preserve all stable child IDs and references from the original task.
    from app.domain.shipments.service import get_shipment

    original = get_shipment(db, actor, shipment.id)
    changed = ShipmentInput(
        **original.model_dump(
            include=set(ShipmentInput.model_fields), exclude={"allocations"}
        ),
        allocations=[a.model_dump(exclude={"sku"}) for a in original.allocations],
    )
    changed.packages[0].actual_weight_kg = Decimal("3")
    update_shipment(db, actor, shipment.id, 1, changed)
    assert (
        client.post(selection_url, headers=headers(actor), json=body).status_code == 409
    )
    history = client.get(url, headers=headers(actor)).json()
    assert history[0]["stale"] and history[0]["selection"]["stale"]


def test_concurrent_selection_is_one_row(db, actor):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlmodel import Session, select

    from app.core.db import engine
    from app.domain.quotes.models import QuoteSelection
    from app.domain.quotes.service import create_quote, select_quote
    from app.domain.shipments.service import create_shipment
    from app.models import User

    shipment = create_shipment(db, actor, quote_input())
    quote = create_quote(db, actor, shipment.id)
    actor_id = actor.id
    barrier = Barrier(2)

    def choose(channel):
        with Session(engine) as session:
            user = session.get(User, actor_id)
            barrier.wait(timeout=10)
            return select_quote(session, user, quote.id, 1, channel)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(choose, ["economy", "standard"]))
    assert {r.channel_id for r in results} == {"economy", "standard"}
    with Session(engine) as session:
        rows = session.exec(
            select(QuoteSelection).where(QuoteSelection.shipment_id == shipment.id)
        ).all()
        assert len(rows) == 1
        assert rows[0].channel_id in {"economy", "standard"}


def test_obsolete_rule_remains_stale(db, actor):
    from app.domain.quotes.models import QuoteSnapshot
    from app.domain.quotes.service import create_quote, get_quotes, select_quote
    from app.domain.shipments.service import create_shipment

    data = quote_input()
    shipment = create_shipment(db, actor, data)
    quote = create_quote(db, actor, shipment.id)
    row = db.get(QuoteSnapshot, quote.id)
    assert row.input_data["currency"] == "USD"
    assert row.input_data["packages"]
    row.rule_version = "obsolete-v0"
    db.add(row)
    db.commit()
    assert get_quotes(db, actor, shipment.id)[0].stale
    with pytest.raises(HTTPException) as error:
        select_quote(db, actor, quote.id, 1, "economy")
    assert error.value.status_code == 409
    db.rollback()


def test_weight_change_and_revert_never_revive_snapshot(db, actor):
    from app.domain.quotes.rules import RULE_VERSION, input_signature
    from app.domain.quotes.service import create_quote, get_quotes, select_quote
    from app.domain.shipments.service import create_shipment, update_shipment

    data = quote_input()
    shipment = create_shipment(db, actor, data)
    quote = create_quote(db, actor, shipment.id)
    assert quote.rule_version == RULE_VERSION
    assert not quote.stale
    select_quote(db, actor, quote.id, 1, "economy")
    original = data.model_copy(deep=True)
    data.packages[0].actual_weight_kg = Decimal("2")
    for version, payload in [(2, data), (3, original)]:
        updated = update_shipment(db, actor, shipment.id, version - 1, payload)
        assert updated.quote_version == version
        historical = get_quotes(db, actor, shipment.id)[0]
        assert historical.rule_version == RULE_VERSION
        assert historical.stale
        assert historical.selection.stale
        # Use the current version so only snapshot invalidation can reject selection.
        with pytest.raises(HTTPException) as error:
            select_quote(db, actor, quote.id, version, "economy")
        assert error.value.status_code == 409
        db.rollback()
    assert input_signature(original) == quote.input_signature


def test_concurrent_weight_change_and_selection(db, actor):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlmodel import Session

    from app.core.db import engine
    from app.domain.quotes.service import create_quote, get_quotes, select_quote
    from app.domain.shipments.service import create_shipment, update_shipment
    from app.models import User

    data = quote_input()
    shipment = create_shipment(db, actor, data)
    quote = create_quote(db, actor, shipment.id)
    actor_id = actor.id
    barrier = Barrier(2)

    def run(change):
        with Session(engine) as session:
            user = session.get(User, actor_id)
            barrier.wait(timeout=10)
            if change:
                data.packages[0].actual_weight_kg = Decimal("3")
                return update_shipment(
                    session, user, shipment.id, 1, data
                ).quote_version
            try:
                return select_quote(session, user, quote.id, 1, "economy").channel_id
            except HTTPException as error:
                assert error.status_code == 409
                return 409

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, [True, False]))
    assert results[0] == 2
    assert results[1] in {"economy", 409}
    historical = get_quotes(db, actor, shipment.id)[0]
    assert historical.stale
    assert historical.selection is None or historical.selection.stale
