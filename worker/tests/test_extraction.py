"""HTTP doubles test only the Python 3.11 bridge, not provider quality."""
import httpx
import pytest
from test_jobs import queued


def test_extract_fields_requires_local_job_and_uses_internal_http(monkeypatch):
    from app import extraction
    monkeypatch.setenv('WORKER_API_TOKEN', 'offline-worker-token')
    ocr = {'schema_version': 1, 'pages': []}
    def context(request_id):
        assert request_id == 'job-uuid'
        return {'ocr': ocr, 'document_type': 'invoice', 'worker_id': 'worker', 'attempt': 3}
    monkeypatch.setattr(extraction, 'job_context', context)
    original = httpx.Client
    def transport(request):
        assert str(request.url) == 'http://api:8000/api/v1/jobs/job-uuid/extract'
        assert request.headers['X-Worker-Token'] == 'offline-worker-token'
        assert b'owner_id' not in request.content and b'reservation_id' not in request.content
        return httpx.Response(200, json={'status': 'pending', 'stage_results': {'structure': {'fields': {}, 'details': [], 'is_confirmed': False}}})
    monkeypatch.setattr(extraction, 'internal_client', lambda **kw: original(transport=httpx.MockTransport(transport), **kw))
    assert extraction.extract_fields(ocr, 'invoice', 'job-uuid')['is_confirmed'] is False
    with pytest.raises(ValueError):
        extraction.extract_fields({'pages': ['forged']}, 'invoice', 'job-uuid')


def test_unconfigured_bridge_fails_before_context_access(monkeypatch):
    from app import extraction
    monkeypatch.delenv('WORKER_API_TOKEN', raising=False)
    with pytest.raises(extraction.ExtractionFailure, match='model_unavailable'):
        extraction.extract_fields({}, 'invoice', 'unused')


def test_context_rejects_another_workers_lease(queued, monkeypatch):
    from app import extraction, jobs
    from test_jobs import change
    from psycopg.types.json import Json

    change("UPDATE job SET stage='structure',stage_results=%s WHERE id=%s",
           (Json({'ocr': {'schema_version': 1, 'pages': []}}), queued['job']))
    assert jobs.claim('another-process') is not None
    with pytest.raises(jobs.LeaseLost):
        extraction.job_context(str(queued['job']))


def test_context_rejects_superseded_attempt_in_same_process(queued):
    from app import extraction, jobs
    from test_jobs import change
    from psycopg.types.json import Json

    change("UPDATE job SET stage='structure',stage_results=%s WHERE id=%s",
           (Json({'ocr': {'schema_version': 1, 'pages': []}}), queued['job']))
    first = jobs.claim()
    change("UPDATE job SET status='pending' WHERE id=%s", (queued['job'],))
    assert jobs.claim()['attempt'] == first['attempt'] + 1
    with pytest.raises(jobs.LeaseLost):
        extraction.job_context(str(queued['job']), expected_lease=first)


@pytest.mark.parametrize('category', [None, 'usage_unknown', 'model_credentials'])
def test_run_one_reaches_bridge_and_keeps_gateway_result(queued, monkeypatch, category):
    from app import extraction, jobs
    from test_jobs import change, row
    from psycopg.types.json import Json

    ocr = {'schema_version': 1, 'pages': []}
    change("UPDATE job SET stage='structure',stage_results=%s WHERE id=%s",
           (Json({'ocr': ocr}), queued['job']))
    monkeypatch.setenv('WORKER_API_TOKEN', 'offline-worker-token')
    original = httpx.Client
    calls = []

    def transport(request):
        import json
        calls.append(request)
        saved = row(queued)
        assert json.loads(request.content) == {'worker_id': jobs.WORKER_ID, 'attempt': saved['attempt']}
        assert request.url.path.endswith(f"/{queued['job']}/extract")
        results = {'ocr': ocr, 'structure': {'is_confirmed': False}}
        change('UPDATE job SET status=%s,stage=%s,error_category=%s,stage_results=%s WHERE id=%s',
               ('failed' if category else 'pending', 'structure' if category else 'audit', category,
                Json({'ocr': ocr} if category else results), queued['job']))
        return httpx.Response(200, json={'status': 'failed' if category else 'pending',
            'error_category': category, 'stage_results': results})

    monkeypatch.setattr(extraction, 'internal_client', lambda **kw: original(transport=httpx.MockTransport(transport), **kw))
    assert jobs.run_one()
    assert len(calls) == 1
    saved = row(queued)
    assert saved['stage_results']['ocr'] == ocr
    assert saved['error_category'] == category
    assert saved['stage'] == ('structure' if category else 'audit')

@pytest.mark.parametrize('status', ['failed', 'running'])
def test_bridge_accepts_history_only_result(monkeypatch, status):
    from app import extraction
    monkeypatch.setenv('WORKER_API_TOKEN', 'offline-token')
    monkeypatch.setattr(extraction, 'job_context', lambda request_id: {
        'ocr': {}, 'document_type': 'invoice', 'worker_id': 'worker', 'attempt': 1})
    original = httpx.Client
    saved = {'status': status, 'stage_results': {'ocr': {}}, 'attempt': 2}
    monkeypatch.setattr(extraction, 'internal_client', lambda **kw: original(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=saved)), **kw))
    assert extraction.extract_fields({}, 'invoice', 'job') == saved
