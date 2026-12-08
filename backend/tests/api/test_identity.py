import uuid

import jwt
import pytest

from app import crud
from app.core.config import settings
from app.core.db import init_db
from app.core.security import ALGORITHM
from app.models import UserCreate
from tests.utils.utils import random_email, random_lower_string

PREFIX = "/api/v1"


def login(client, email, password):
    response = client.post(f"{PREFIX}/login/access-token", data={"username": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def account(client, db):
    password = random_lower_string()
    user = crud.create_user(session=db, user_create=UserCreate(email=random_email(), password=password))
    return user, password, login(client, user.email, password)


def test_first_login_is_restricted(client, account):
    user, password, headers = account
    me = client.get(f"{PREFIX}/users/me", headers=headers)
    assert me.json()["must_change_password"] is True
    assert "hashed_password" not in me.json()
    assert client.patch(f"{PREFIX}/users/me", headers=headers, json={"full_name": "禁止"}).status_code == 403
    assert client.get(f"{PREFIX}/users/{user.id}", headers=headers).status_code == 403
    assert user.hashed_password != password


def test_first_admin_cannot_bypass_password_change(client, db):
    password = random_lower_string()
    user = crud.create_user(session=db, user_create=UserCreate(email=random_email(), password=password, is_superuser=True))
    headers = login(client, user.email, password)
    assert client.get(f"{PREFIX}/users/", headers=headers).status_code == 403
    assert client.patch(f"{PREFIX}/users/me", headers=headers, json={"full_name": "禁止"}).status_code == 403


def test_create_cannot_accept_owner(client, superuser_token_headers):
    response = client.post(f"{PREFIX}/users/", headers=superuser_token_headers, json={"email": random_email(), "password": random_lower_string(), "owner_id": str(uuid.uuid4())})
    assert response.status_code == 422


def test_password_change_revokes_token(client, db, account):
    user, password, headers = account
    changed = random_lower_string()
    assert client.patch(f"{PREFIX}/users/me/password", headers=headers, json={"current_password": password, "new_password": changed}).status_code == 200
    assert client.get(f"{PREFIX}/users/me", headers=headers).status_code == 401
    fresh = login(client, user.email, changed)
    assert client.get(f"{PREFIX}/users/me", headers=fresh).json()["must_change_password"] is False
    assert client.patch(f"{PREFIX}/users/me", headers=fresh, json={"full_name": "已改密"}).status_code == 200
    db.refresh(user)
    assert user.credential_version == 1


def test_password_reset_revokes_old_token(client, db, account, superuser_token_headers):
    user, _, headers = account
    password = random_lower_string()
    reset = client.patch(f"{PREFIX}/users/{user.id}", headers=superuser_token_headers, json={"password": password})
    assert reset.status_code == 200
    assert "password" not in reset.json() and "hashed_password" not in reset.json()
    assert client.get(f"{PREFIX}/users/me", headers=headers).status_code == 401
    fresh = login(client, user.email, password)
    assert client.patch(f"{PREFIX}/users/me", headers=fresh, json={"full_name": "禁止"}).status_code == 403
    db.refresh(user)
    assert user.credential_version == 1
    assert user.hashed_password != password


def test_disable_is_immediate_even_after_reactivation(client, account, superuser_token_headers):
    user, password, headers = account
    for active in (False, True):
        assert client.patch(f"{PREFIX}/users/{user.id}", headers=superuser_token_headers, json={"is_active": active}).status_code == 200
        assert client.get(f"{PREFIX}/users/me", headers=headers).status_code == 401
        if not active:
            assert client.post(f"{PREFIX}/login/access-token", data={"username": user.email, "password": password}).status_code == 401


@pytest.mark.parametrize("method,path,body", [
    ("get", "/users/", None),
    ("post", "/users/", {"email": "forbidden@example.com", "password": "test-only-secret"}),
    ("patch", "/users/{id}", {"is_active": False}),
])
def test_ordinary_user_cannot_administer(client, account, method, path, body):
    user, password, headers = account
    changed = random_lower_string()
    assert client.patch(f"{PREFIX}/users/me/password", headers=headers, json={"current_password": password, "new_password": changed}).status_code == 200
    headers = login(client, user.email, changed)
    response = client.request(method, PREFIX + path.format(id=user.id), headers=headers, json=body)
    assert response.status_code == 403


@pytest.mark.parametrize("body", [{"is_superuser": True}, {"is_superuser": False}, {"owner_id": str(uuid.uuid4())}])
def test_admin_cannot_assign_roles_or_owner(client, account, superuser_token_headers, body):
    user, _, _ = account
    assert client.patch(f"{PREFIX}/users/{user.id}", headers=superuser_token_headers, json=body).status_code == 422


def test_admin_cannot_create_admin_or_edit_admin(client, superuser_token_headers):
    assert client.post(f"{PREFIX}/users/", headers=superuser_token_headers, json={"email": random_email(), "password": random_lower_string(), "is_superuser": True}).status_code == 422
    me = client.get(f"{PREFIX}/users/me", headers=superuser_token_headers).json()
    assert client.patch(f"{PREFIX}/users/{me['id']}", headers=superuser_token_headers, json={"is_active": False}).status_code == 403


@pytest.mark.parametrize("claims", [{}, {"credential_version": -1}, {"credential_version": "0"}, {"sub": "invalid", "credential_version": 0}])
def test_invalid_credentials_are_401(client, account, claims):
    user, _, _ = account
    token = jwt.encode({"sub": str(user.id), **claims}, settings.SECRET_KEY, algorithm=ALGORITHM)
    assert client.get(f"{PREFIX}/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_explicit_init_preserves_password_and_first_change(db):
    # Separate explicit administrator, never alter the shared test administrator.
    original_email = settings.FIRST_SUPERUSER
    original_password = settings.FIRST_SUPERUSER_PASSWORD
    try:
        settings.FIRST_SUPERUSER = random_email()
        settings.FIRST_SUPERUSER_PASSWORD = random_lower_string()
        init_db(db)
        user = crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
        assert user is not None and user.must_change_password is True
        original_hash = user.hashed_password
        settings.FIRST_SUPERUSER_PASSWORD = random_lower_string()
        init_db(db)
        db.refresh(user)
        assert user.hashed_password == original_hash
        assert user.must_change_password is True and user.credential_version == 0
    finally:
        settings.FIRST_SUPERUSER = original_email
        settings.FIRST_SUPERUSER_PASSWORD = original_password
