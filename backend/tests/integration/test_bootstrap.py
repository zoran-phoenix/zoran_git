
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


def test_admin_init_requires_explicit_credentials(monkeypatch):
    from app import initial_data
    monkeypatch.delenv("FIRST_SUPERUSER")
    monkeypatch.delenv("FIRST_SUPERUSER_PASSWORD")
    with pytest.raises(ValueError, match="FIRST_SUPERUSER"):
        initial_data.init()
