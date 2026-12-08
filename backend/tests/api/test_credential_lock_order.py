from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

import pytest
from fastapi import Header
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session

from app import crud
from app.api.deps import get_db
from app.core.db import engine
from app.main import app
from app.models import UserCreate
from tests.api.test_identity import PREFIX, login
from tests.utils.utils import random_email, random_lower_string


@pytest.fixture
def accounts(client, db):
    admins = []
    for _ in range(2):
        password, changed = random_lower_string(), random_lower_string()
        admin = crud.create_user(
            session=db,
            user_create=UserCreate(
                email=random_email(), password=password, is_superuser=True,
            ),
        )
        headers = login(client, admin.email, password)
        assert client.patch(
            f"{PREFIX}/users/me/password", headers=headers,
            json={"current_password": password, "new_password": changed},
        ).status_code == 200
        admins.append((admin.id, login(client, admin.email, changed)))
    return sorted(admins, key=lambda account: account[0])


def patch_request(method, url, **kwargs):
    with TestClient(app, raise_server_exceptions=False) as client:
        return client.request(method, url, **kwargs)


def wait_for_block(observer, waiter, holder):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if observer.execute(
            text("SELECT :holder = ANY(pg_blocking_pids(:waiter))"),
            {"holder": holder, "waiter": waiter},
        ).scalar_one():
            return
    pytest.fail("PostgreSQL did not report the expected lock wait")


@pytest.fixture
def request_sessions():
    """Real request sessions, with bounded PostgreSQL waits and SQL observation."""
    sessions, pids, connections = {}, {}, {}
    ready = {name: Event() for name in ("first", "second")}

    def database(x_lock_test: str = Header()):
        with Session(engine) as session:
            connection = session.connection()
            connection.execute(text("SET LOCAL statement_timeout = '8s'"))
            connection.execute(text("SET LOCAL lock_timeout = '6s'"))
            pids[x_lock_test] = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
            connections[x_lock_test] = connection
            sessions[x_lock_test] = session
            ready[x_lock_test].set()
            yield session

    app.dependency_overrides[get_db] = database
    try:
        yield sessions, pids, connections, ready
    finally:
        app.dependency_overrides.pop(get_db)


@pytest.mark.parametrize("reverse", [False, True])
def test_cross_admin_patch_uses_one_lock_order(accounts, request_sessions, reverse):
    _sessions, pids, connections, ready = request_sessions
    locked = {name: Event() for name in ("first", "second")}
    release = Event()
    deadlocks = []

    def observe_lock(connection, _cursor, statement, _parameters, _context, _many):
        if "FOR UPDATE" not in statement:
            return
        for name, request_connection in list(connections.items()):
            if request_connection is connection and not locked[name].is_set():
                locked[name].set()
                assert release.wait(5), "lock holder was not released"

    def observe_error(context):
        if getattr(context.original_exception, "sqlstate", None) == "40P01":
            deadlocks.append("40P01")

    event.listen(engine, "after_cursor_execute", observe_lock)
    event.listen(engine, "handle_error", observe_error)
    first, second = patch_request, patch_request
    (a, a_headers), (b, b_headers) = accounts[::-1] if reverse else accounts
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            one = executor.submit(
                first, "PATCH", f"{PREFIX}/users/{b}",
                headers={**a_headers, "X-Lock-Test": "first"}, json={"is_active": False},
            )
            try:
                assert locked["first"].wait(5)
                two = executor.submit(
                    second, "PATCH", f"{PREFIX}/users/{a}",
                    headers={**b_headers, "X-Lock-Test": "second"}, json={"is_active": False},
                )
                assert ready["second"].wait(5)
                with engine.connect() as observer:
                    deadline = monotonic() + 5
                    while not locked["second"].is_set():
                        blockers = observer.execute(
                            text("SELECT pg_blocking_pids(:pid)"), {"pid": pids["second"]},
                        ).scalar_one()
                        if pids["first"] in blockers:
                            print("cross PATCH: second blocked by first in PostgreSQL")  # noqa: T201
                            break
                        assert monotonic() < deadline, "neither lock acquisition nor wait observed"
            finally:
                release.set()
            statuses = [one.result(timeout=10).status_code, two.result(timeout=10).status_code]
            print(f"cross PATCH: statuses={statuses}, deadlocks={deadlocks}")  # noqa: T201
            assert statuses == [403, 403]
            assert not deadlocks
    finally:
        event.remove(engine, "after_cursor_execute", observe_lock)
        event.remove(engine, "handle_error", observe_error)


def test_patch_holds_row_locks_until_commit(accounts, request_sessions, db):
    sessions, pids, _connections, ready = request_sessions
    target = crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=random_lower_string()),
    )
    target_id = target.id
    before_commit, release = Event(), Event()
    first, second = patch_request, patch_request

    def pause_commit(session):
        if session is sessions.get("first"):
            before_commit.set()
            assert release.wait(5), "commit was not released"

    event.listen(Session, "before_commit", pause_commit)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            one = executor.submit(
                first, "PATCH", f"{PREFIX}/users/{target_id}",
                headers={**accounts[0][1], "X-Lock-Test": "first"},
                json={"password": random_lower_string()},
            )
            try:
                assert before_commit.wait(5)
                two = executor.submit(
                    second, "PATCH", f"{PREFIX}/users/{target_id}",
                    headers={**accounts[1][1], "X-Lock-Test": "second"},
                    json={"password": random_lower_string()},
                )
                assert ready["second"].wait(5)
                with engine.connect() as observer:
                    wait_for_block(observer, pids["second"], pids["first"])
                    assert not two.done()
                    assert observer.execute(
                        text('SELECT credential_version FROM "user" WHERE id = :id'),
                        {"id": target_id},
                    ).scalar_one() == 0
                    for user_id in (accounts[0][0], target_id):
                        with pytest.raises(DBAPIError) as error, engine.begin() as probe:
                            probe.execute(
                                text('SELECT id FROM "user" WHERE id = :id FOR UPDATE NOWAIT'),
                                {"id": user_id},
                            )
                        assert error.value.orig.sqlstate == "55P03"
                    print("commit: actor+target NOWAIT=55P03; second blocked; uncommitted version=0")  # noqa: T201
            finally:
                release.set()
            assert one.result(timeout=10).status_code == 200
            assert two.result(timeout=10).status_code == 200
        db.refresh(target)
        assert target.credential_version == 2
        print("commit: both PATCH=200; committed version=2")  # noqa: T201
    finally:
        event.remove(Session, "before_commit", pause_commit)
