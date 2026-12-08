import pytest

from app import crud
from app.models import UserCreate
from tests.api.test_identity import login
from tests.domain.test_shipments import shipment_input
from tests.utils.utils import random_email, random_lower_string


@pytest.fixture
def business_accounts(client, db):
    result = []
    for admin in (False, False, True):
        password = random_lower_string()
        user = crud.create_user(
            session=db,
            user_create=UserCreate(
                email=random_email(), password=password, is_superuser=admin
            ),
        )
        user.must_change_password = False
        db.add(user)
        db.commit()
        result.append((user, login(client, user.email, password)))
    return result


def test_owner_all_entries_including_admin(client, business_accounts):
    (owner, headers), *others = business_accounts
    data = shipment_input()
    response = client.post("/api/v1/shipments/", headers=headers, json=data)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["owner_id"] == str(owner.id)
    path = f"/api/v1/shipments/{saved['id']}"
    assert client.get(path, headers=headers).status_code == 200
    assert client.get(path + "/revisions", headers=headers).json() == []
    for _, other in others:
        assert client.get(path, headers=other).status_code == 404
        assert client.get(path + "/revisions", headers=other).status_code == 404
        assert (
            client.put(
                path, headers=other, json={**data, "expected_version": 1}
            ).status_code
            == 404
        )
        assert saved["id"] not in [
            s["id"] for s in client.get("/api/v1/shipments/", headers=other).json()
        ]
        fresh = shipment_input()
        fresh["order_reference"] = data["order_reference"]
        assert (
            client.post("/api/v1/shipments/", headers=other, json=fresh).status_code
            == 201
        )
    assert (
        client.put(
            path, headers=headers, json={**data, "expected_version": 1}
        ).status_code
        == 200
    )
    assert (
        client.put(
            path, headers=headers, json={**data, "expected_version": 1}
        ).status_code
        == 409
    )
    assert client.get(path).status_code == 401


def test_field_errors_and_owner_injection(client, business_accounts):
    _, headers = business_accounts[0]
    for mutate in ("missing", "balance", "owner"):
        data = shipment_input()
        if mutate == "missing":
            del data["packages"][0]["actual_weight_kg"]
        if mutate == "balance":
            data["allocations"][0]["quantity"] = "1"
        if mutate == "owner":
            data["owner_id"] = str(business_accounts[1][0].id)
        response = client.post("/api/v1/shipments/", headers=headers, json=data)
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"]


def test_business_identity_rechecked(client, db, business_accounts):
    user, headers = business_accounts[0]
    user.must_change_password = True
    db.add(user)
    db.commit()
    assert client.get("/api/v1/shipments/", headers=headers).status_code == 403
    user.must_change_password = False
    user.credential_version += 1
    db.add(user)
    db.commit()
    assert client.get("/api/v1/shipments/", headers=headers).status_code == 401


@pytest.mark.parametrize("value,total", [
    ("9999999999999999", "199999999999999960000000000000002.00"),
    ("9999999999999999.99999999", "199999999999999999999999600000000.00"),
    ("0.00000001", "0.00"),
])
def test_decimal_extremes_create_update_list_detail(client, business_accounts, value, total):
    _, headers = business_accounts[0]
    data = shipment_input()
    for row in data["items"]:
        row.update(quantity=value, unit_price=value)
    for row in data["allocations"]:
        row["quantity"] = value
    created = client.post("/api/v1/shipments/", headers=headers, json=data)
    assert created.status_code == 201, created.text
    saved = created.json()
    assert saved["total_amount"] == total
    path = f"/api/v1/shipments/{saved['id']}"
    changed = client.put(path, headers=headers, json={**data, "expected_version": 1})
    assert changed.status_code == 200, changed.text
    assert changed.json()["total_amount"] == total
    assert client.get(path, headers=headers).json() == changed.json()
    listed = client.get("/api/v1/shipments/", headers=headers)
    assert listed.status_code == 200
    assert next(s for s in listed.json() if s["id"] == saved["id"]) == changed.json()
    history = client.get(path + "/revisions", headers=headers).json()
    assert history[0]["new_value"]["total_amount"] == total
