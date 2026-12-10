import httpx


def test_audit_bridge_uses_only_lease_not_model(monkeypatch):
    from app import extraction
    monkeypatch.setenv("WORKER_API_TOKEN", "offline-internal-token")
    original = httpx.Client
    def transport(request):
        assert str(request.url) == "http://api:8000/api/v1/jobs/test-job/audit"
        assert request.headers["X-Worker-Token"] == "offline-internal-token"
        assert b'"attempt":2' in request.content
        assert b"owner_id" not in request.content
        return httpx.Response(200, json={"status": "succeeded"})
    monkeypatch.setattr(extraction, "internal_client", lambda **kw: original(transport=httpx.MockTransport(transport), **kw))
    assert extraction.audit_fields({"id": "test-job", "worker_id": "worker", "attempt": 2})["status"] == "succeeded"
