"""Python 3.11 bridge. Provider credentials and all paid I/O stay in the API gateway."""
import os
from uuid import UUID

import httpx

internal_client = httpx.Client


class ExtractionFailure(Exception):
    pass


def draft_notification(lease):
    token = os.environ.get('WORKER_API_TOKEN')
    if not token:
        raise ExtractionFailure('model_unavailable')
    with internal_client(timeout=180, follow_redirects=False, trust_env=False) as client:
        response = client.post(f'http://api:8000/api/v1/jobs/{lease["id"]}/draft',
            headers={'X-Worker-Token': token},
            json={'worker_id': lease['worker_id'], 'attempt': lease['attempt']})
    response.raise_for_status()
    return response.json()


def audit_fields(lease):
    token = os.environ.get('WORKER_API_TOKEN')
    if not token:
        raise ExtractionFailure('model_unavailable')
    with internal_client(timeout=180, follow_redirects=False, trust_env=False) as client:
        response = client.post(f'http://api:8000/api/v1/jobs/{lease["id"]}/audit',
            headers={'X-Worker-Token': token},
            json={'worker_id': lease['worker_id'], 'attempt': lease['attempt']})
    response.raise_for_status()
    return response.json()


def job_context(request_id, *, expected_lease=None):
    from app.jobs import WORKER_ID, LeaseLost, connection, current, identity_valid, locked_execution

    with connection() as conn:
        lease = conn.execute('SELECT * FROM job WHERE id=%s', (UUID(request_id),)).fetchone()
        if lease is None or lease['stage'] != 'structure' or lease['schema_version'] != 1:
            raise ValueError('Invalid extraction job')
        if lease['worker_id'] != WORKER_ID:
            raise LeaseLost('Extraction belongs to another worker')
        job, owner, source = locked_execution(conn, lease if expected_lease is None else expected_lease)
        if not identity_valid(owner, source) or not current(conn, job, source):
            raise ValueError('Invalid extraction source')
        doc = conn.execute('SELECT document_type FROM document WHERE job_id=%s', (job['id'],)).fetchone()
        if doc is None:
            raise ValueError('Missing extraction document')
        return {'ocr': job['stage_results']['ocr'], 'document_type': doc['document_type'],
                'worker_id': job['worker_id'], 'attempt': job['attempt']}


def extract_fields(ocr: dict, document_type: str, request_id: str, *, lease=None) -> dict:
    token = os.environ.get('WORKER_API_TOKEN')
    if not token:
        raise ExtractionFailure('model_unavailable')
    context = job_context(request_id) if lease is None else job_context(request_id, expected_lease=lease)
    if context['ocr'] != ocr or context['document_type'] != document_type:
        raise ValueError('Extraction input does not match job')
    # Fixed internal destination; no environment/user supplied arbitrary network endpoint.
    with internal_client(timeout=180, follow_redirects=False, trust_env=False) as client:
        response = client.post(f'http://api:8000/api/v1/jobs/{request_id}/extract',
            headers={'X-Worker-Token': token},
            json={'worker_id': context['worker_id'], 'attempt': context['attempt']})
    response.raise_for_status()
    saved = response.json()
    if saved['status'] == 'failed' or 'structure' not in saved['stage_results']:
        # The gateway already persisted this failure; the worker must not overwrite it.
        return saved
    return saved['stage_results']['structure']
