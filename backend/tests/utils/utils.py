import random
import string

from fastapi.testclient import TestClient

from app.core.config import settings


def random_lower_string() -> str:
    return "".join(random.choices(string.ascii_lowercase, k=32))


def random_email() -> str:
    return f"{random_lower_string()}@{random_lower_string()}.com"


def get_superuser_token_headers(client: TestClient) -> dict[str, str]:
    login_data = {
        "username": settings.FIRST_SUPERUSER,
        "password": settings.FIRST_SUPERUSER_PASSWORD,
    }
    r = client.post(f"{settings.API_V1_STR}/login/access-token", data=login_data)
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client.get(f"{settings.API_V1_STR}/users/me", headers=headers)
    if me.json()["must_change_password"]:
        temporary = random_lower_string()
        for old, new in [(settings.FIRST_SUPERUSER_PASSWORD, temporary), (temporary, settings.FIRST_SUPERUSER_PASSWORD)]:
            changed = client.patch(f"{settings.API_V1_STR}/users/me/password", headers=headers, json={"current_password": old, "new_password": new})
            assert changed.status_code == 200
            r = client.post(f"{settings.API_V1_STR}/login/access-token", data={"username": settings.FIRST_SUPERUSER, "password": new})
            headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    tokens = r.json()
    a_token = tokens["access_token"]
    headers = {"Authorization": f"Bearer {a_token}"}
    return headers
