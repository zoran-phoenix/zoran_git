from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app.core.db import engine
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import get_shipment, update_shipment

pytest_plugins = ["tests.api.test_ownership"]


def test_copies_do_not_share_mutable_state(db, business_accounts):
    from app.domain.shipments.cases import copy_case

    source = Path('/app/samples/cases/small-parcel.json')
    before = sha256(source.read_bytes()).hexdigest()
    (owner, _), (other, _), _ = business_accounts
    a = copy_case(db, owner, 'small-parcel')
    b = copy_case(db, other, 'small-parcel')
    again = copy_case(db, owner, 'small-parcel')
    assert len({a.id, b.id, again.id}) == 3
    assert len({a.order_reference, b.order_reference, again.order_reference}) == 3
    for rows in ('items', 'packages', 'allocations'):
        assert {r.id for r in getattr(a, rows)}.isdisjoint(r.id for r in getattr(b, rows))
        assert {r.id for r in getattr(a, rows)}.isdisjoint(r.id for r in getattr(again, rows))
    for saved in (a, b, again):
        assert saved.version == 1
        assert {r.item_id for r in saved.allocations} == {r.id for r in saved.items}
        assert {r.package_id for r in saved.allocations} == {r.id for r in saved.packages}
        assert saved.total_amount == Decimal('20.10')
    data = a.model_dump(exclude={'id', 'owner_id', 'version', 'quote_version', 'total_amount'})
    for allocation in data['allocations']:
        allocation.pop('sku')
    changed = ShipmentInput(**data)
    changed.packages[0].actual_weight_kg = Decimal('2.5')
    assert update_shipment(db, owner, a.id, 1, changed).version == 2
    assert get_shipment(db, other, b.id) == b
    db.rollback()
    with Session(engine) as fresh:
        assert get_shipment(fresh, other, b.id) == b
    assert sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('case_id', ['missing', '..', 'small-parcel.json', '%2e%2e'])
def test_unknown_case_is_not_a_file_path(db, business_accounts, case_id):
    from app.domain.shipments.cases import copy_case

    with pytest.raises(HTTPException) as error:
        copy_case(db, business_accounts[0][0], case_id)
    assert error.value.status_code == 404


def test_copy_api_permissions_and_ownership(client, db, business_accounts):
    (owner, headers), (_, other), (_, admin) = business_accounts
    path = '/api/v1/shipments/cases/small-parcel/copy'
    assert client.post(path).status_code == 401
    response = client.post(path, headers=headers)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved['owner_id'] == str(owner.id)
    for foreign in (other, admin):
        assert client.get(f"/api/v1/shipments/{saved['id']}", headers=foreign).status_code == 404
        own = client.post(path, headers=foreign)
        assert own.status_code == 201
        assert own.json()['owner_id'] != saved['owner_id']
    assert client.post('/api/v1/shipments/cases/unknown/copy', headers=headers).status_code == 404
    owner.must_change_password = True
    db.add(owner)
    db.commit()
    assert client.post(path, headers=headers).status_code == 403
    owner.must_change_password = False
    owner.is_active = False
    db.add(owner)
    db.commit()
    assert client.post(path, headers=headers).status_code == 401
