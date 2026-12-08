
import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_bootstrap_without_default_password():
    client = TestClient(app)
    signup = client.post("/api/v1/users/signup", json={"email": "new@example.com", "password": "password123"})
    recovery = client.post("/api/v1/password-recovery/new@example.com")
    health = client.get("/api/v1/utils/health-check/")
    assert signup.status_code in (404, 405)
    assert recovery.status_code in (404, 405)
    assert health.status_code == 200


def test_compose_keeps_database_private_and_frontend_local():
    from pathlib import Path

    import yaml

    config = yaml.safe_load((Path(__file__).resolve().parents[3] / "compose.yml").read_text())
    db_public_ports = config["services"]["db"].get("ports", [])
    frontend_ports = config["services"]["frontend"]["ports"]
    assert db_public_ports == []
    assert frontend_ports == ["127.0.0.1:8000:80"]


@pytest.mark.parametrize(
    ("email", "password", "error"),
    [
        (None, "test-only-password", "Both first administrator"),
        ("bootstrap@example.com", None, "Both first administrator"),
        (None, None, "Set FIRST_SUPERUSER"),
        ("bootstrap@example.com", "changethis", "changethis"),
    ],
    ids=["missing-email", "missing-password", "missing-both", "default-password"],
)
def test_admin_init_requires_explicit_credentials(email, password, error):
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    for key, value in [("FIRST_SUPERUSER", email), ("FIRST_SUPERUSER_PASSWORD", password)]:
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    result = subprocess.run(
        [sys.executable, "-m", "app.initial_data"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert error in result.stderr


def test_admin_init_is_idempotent(db):
    from sqlmodel import select

    from app import initial_data
    from app.core.config import settings
    from app.models import User

    initial_data.init()
    initial_data.init()
    admins = db.exec(select(User).where(User.email == settings.FIRST_SUPERUSER)).all()
    assert len(admins) == 1
    assert admins[0].is_superuser
