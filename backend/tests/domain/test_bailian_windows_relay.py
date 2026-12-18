import httpx
import pytest

from app.core.config import settings
from app.domain.budget import gateway


@pytest.mark.parametrize("workspace", ["ws-fixture", "invalid/host", None])
def test_windows_relay_mount_is_scoped_to_the_configured_workspace(monkeypatch, workspace):
    monkeypatch.setattr(settings, "BAILIAN_WINDOWS_RELAY", True)
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace)
    monkeypatch.setattr(settings, "BAILIAN_IPV4_ONLY", False)
    if workspace != "ws-fixture":
        with pytest.raises(ValueError, match="valid Bailian workspace"):
            gateway.provider_client(timeout=60, follow_redirects=False, trust_env=False)
        return

    captured = []

    def transport_factory(**kwargs):
        captured.append(kwargs)
        return httpx.MockTransport(lambda request: httpx.Response(401))

    monkeypatch.setattr(gateway.httpx, "HTTPTransport", transport_factory)
    with gateway.provider_client(timeout=60, follow_redirects=False, trust_env=False) as client:
        target = httpx.URL("https://ws-fixture.cn-beijing.maas.aliyuncs.com/compatible-mode/v1")
        unrelated = httpx.URL("https://ws-other.cn-beijing.maas.aliyuncs.com/compatible-mode/v1")
        assert isinstance(client._transport_for_url(target), httpx.MockTransport)
        assert not isinstance(client._transport_for_url(unrelated), httpx.MockTransport)
    assert captured == [
        {"proxy": "http://host.docker.internal:47897", "retries": 0, "verify": True, "trust_env": False}
    ]
