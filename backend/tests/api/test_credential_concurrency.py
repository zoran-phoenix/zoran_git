from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app import crud
from app.api.deps import (
    get_credential_superuser,
    get_current_user,
    get_current_user_for_update,
)
from app.api.routes.users import update_password_me, update_user
from app.core.db import engine
from app.core.security import verify_password
from app.models import UpdatePassword, User, UserCreate, UserUpdate
from tests.api.test_identity import PREFIX, login
from tests.utils.utils import random_email, random_lower_string


@pytest.fixture
def actors(client, db):
    password = random_lower_string()
    user = crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=password),
    )
    admin_password = random_lower_string()
    admin = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=admin_password, is_superuser=True
        ),
    )
    headers = login(client, admin.email, admin_password)
    changed = random_lower_string()
    assert client.patch(
        f"{PREFIX}/users/me/password", headers=headers,
        json={"current_password": admin_password, "new_password": changed},
    ).status_code == 200
    return user, password, admin, login(client, admin.email, changed)


def stale_request(actor_headers, target_id, operation, intervening):
    """Pause an authenticated DB session until another session has committed."""
    loaded, resume = Event(), Event()

    def request():
        with Session(engine) as session:
            token = actor_headers["Authorization"].removeprefix("Bearer ")
            actor = get_current_user(session=session, token=token)
            target = session.get(User, target_id)
            assert target is not None
            loaded.set()
            assert resume.wait(10), "intervening transaction did not complete"
            try:
                actor = get_current_user_for_update(session=session, token=token)
                operation(session, actor)
            except HTTPException as exc:
                return exc.status_code
            return 200

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(request)
        try:
            assert loaded.wait(10), "request did not load its initial snapshot"
            intervening()
        finally:
            resume.set()
        return future.result(timeout=10)


@pytest.mark.parametrize("via_crud", [False, True])
def test_concurrent_resets_revoke_token_from_first_commit(client, db, actors, via_crud):
    user, _, _, admin_headers = actors
    first, second = random_lower_string(), random_lower_string()
    first_headers = {}

    def intervening():
        assert client.patch(
            f"{PREFIX}/users/{user.id}", headers=admin_headers,
            json={"password": first},
        ).status_code == 200
        first_headers.update(login(client, user.email, first))

    def reset(session, actor):
        get_credential_superuser(current_user=actor)
        if via_crud:
            crud.update_user(
                session=session, db_user=session.get(User, user.id),
                user_in=UserUpdate(password=second),
            )
        else:
            update_user(session=session, user_id=user.id, user_in=UserUpdate(password=second))

    assert stale_request(admin_headers, user.id, reset, intervening) == 200
    assert client.get(f"{PREFIX}/users/me", headers=first_headers).status_code == 401
    db.refresh(user)
    assert user.credential_version == 2
    assert verify_password(second, user.hashed_password)[0]


@pytest.mark.parametrize("intervention", ["reset", "change", "disable", "disable_restore"])
def test_stale_password_change_cannot_overwrite_new_credentials(client, db, actors, intervention):
    user, password, _, admin_headers = actors
    headers = login(client, user.email, password)
    newer, stale = random_lower_string(), random_lower_string()

    def intervening():
        if intervention == "change":
            assert client.patch(
                f"{PREFIX}/users/me/password", headers=headers,
                json={"current_password": password, "new_password": newer},
            ).status_code == 200
        else:
            bodies = {
                "reset": [{"password": newer}],
                "disable": [{"is_active": False}],
                "disable_restore": [{"is_active": False}, {"is_active": True}],
            }[intervention]
            for body in bodies:
                assert client.patch(
                    f"{PREFIX}/users/{user.id}", headers=admin_headers, json=body,
                ).status_code == 200

    def change(session, actor):
        update_password_me(
            session=session, current_user=actor,
            body=UpdatePassword(current_password=password, new_password=stale),
        )

    assert stale_request(headers, user.id, change, intervening) in (400, 401)
    db.refresh(user)
    assert user.credential_version == 1
    assert verify_password(
        newer if intervention in ("reset", "change") else password, user.hashed_password
    )[0]


@pytest.mark.parametrize("active", [False, True])
def test_reset_and_activation_use_latest_version(client, db, actors, active):
    user, _, _, admin_headers = actors
    if active:
        assert client.patch(
            f"{PREFIX}/users/{user.id}", headers=admin_headers, json={"is_active": False},
        ).status_code == 200
    newer = random_lower_string()

    def intervening():
        assert client.patch(
            f"{PREFIX}/users/{user.id}", headers=admin_headers, json={"password": newer},
        ).status_code == 200

    def activate(session, actor):
        get_credential_superuser(current_user=actor)
        update_user(session=session, user_id=user.id, user_in=UserUpdate(is_active=active))

    assert stale_request(admin_headers, user.id, activate, intervening) == 200
    db.refresh(user)
    assert user.credential_version == 2
    assert user.is_active is active
    assert user.must_change_password is True
    assert verify_password(newer, user.hashed_password)[0]


@pytest.mark.parametrize("restore", [False, True])
def test_stale_reset_preserves_disable_and_restore(client, db, actors, restore):
    user, _, _, admin_headers = actors
    newer = random_lower_string()

    def intervening():
        for active in ([False, True] if restore else [False]):
            assert client.patch(
                f"{PREFIX}/users/{user.id}", headers=admin_headers, json={"is_active": active},
            ).status_code == 200

    def reset(session, actor):
        get_credential_superuser(current_user=actor)
        update_user(session=session, user_id=user.id, user_in=UserUpdate(password=newer))

    assert stale_request(admin_headers, user.id, reset, intervening) == 200
    db.refresh(user)
    assert user.credential_version == 2
    assert user.is_active is restore
    assert verify_password(newer, user.hashed_password)[0]


@pytest.mark.parametrize("revocation", ["password", "is_active", "is_superuser", "must_change_password"])
def test_admin_authorization_is_rechecked_after_snapshot(client, db, actors, revocation):
    user, _, admin, admin_headers = actors

    def intervening():
        if revocation == "password":
            assert client.patch(
                f"{PREFIX}/users/me/password", headers=admin_headers,
                json={"current_password": admin_password, "new_password": random_lower_string()},
            ).status_code == 200
        else:
            with Session(engine) as session:
                current = session.get(User, admin.id)
                setattr(current, revocation, revocation == "must_change_password")
                session.add(current)
                session.commit()

    # A separate admin password is known only to this test.
    admin_password = random_lower_string()
    crud.update_user(session=db, db_user=admin, user_in=UserUpdate(password=admin_password))
    admin.must_change_password = False
    db.add(admin)
    db.commit()
    admin_headers = login(client, admin.email, admin_password)

    def reset(session, actor):
        get_credential_superuser(current_user=actor)
        update_user(session=session, user_id=user.id, user_in=UserUpdate(password=random_lower_string()))

    assert stale_request(admin_headers, user.id, reset, intervening) in (401, 403)
    db.refresh(user)
    assert user.credential_version == 0
