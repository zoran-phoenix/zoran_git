"""PostgreSQL job-v1 consumer. No API imports or business HTTP endpoints."""
import hashlib
import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from app.contract import validate_envelope, validate_ocr

log = logging.getLogger(__name__)
WORKER_ID = uuid4().hex


class LeaseLost(Exception):
    pass


@contextmanager
def connection():
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as conn:
        yield conn


def current(conn, job, source):
    if source['owner_id'] != job['owner_id'] or source['version'] != job['input_versions']['shipment']:
        return False
    for key, version in job['input_versions'].items():
        if key.startswith('document:'):
            doc = conn.execute('SELECT shipment_id,version FROM document WHERE id=%s',
                               (UUID(key.removeprefix('document:')),)).fetchone()
            if doc is None or doc['shipment_id'] != source['id'] or doc['version'] != version:
                return False
    return True


def identity_valid(owner, source):
    return owner['is_active'] and not owner['must_change_password'] and source['owner_id'] == owner['id']


def interrupt_stale():
    with connection() as conn:
        conn.execute("""UPDATE job SET status='interrupted',error_category='heartbeat_lost'
            WHERE id IN (SELECT id FROM job WHERE status='running'
              AND (heartbeat IS NULL OR heartbeat < now()-interval '2 minutes')
              FOR UPDATE SKIP LOCKED)""")


def claim(worker_id=WORKER_ID):
    with connection() as conn:
        candidates = conn.execute("SELECT id,owner_id,shipment_id FROM job WHERE status='pending' ORDER BY created_at,id").fetchall()
        for candidate in candidates:
            owner = conn.execute('SELECT id,is_active,must_change_password FROM "user" WHERE id=%s FOR UPDATE SKIP LOCKED',
                                 (candidate['owner_id'],)).fetchone()
            source = None if owner is None else conn.execute('SELECT id,owner_id,version FROM shipment WHERE id=%s FOR UPDATE SKIP LOCKED',
                                                             (candidate['shipment_id'],)).fetchone()
            job = None if source is None else conn.execute("SELECT * FROM job WHERE id=%s AND status='pending' FOR UPDATE SKIP LOCKED",
                                                          (candidate['id'],)).fetchone()
            if job is None:
                conn.rollback()
                continue
            if not identity_valid(owner, source):
                category = 'owner_inactive'
            elif not current(conn, job, source):
                category = 'source_changed'
            else:
                lease = conn.execute("""UPDATE job SET status='running',worker_id=%s,attempt=attempt+1,heartbeat=now(),error_category=NULL
                    WHERE id=%s RETURNING *""", (worker_id, job['id'])).fetchone()
                conn.commit()
                return lease
            conn.execute("UPDATE job SET status='failed',error_category=%s WHERE id=%s", (category, job['id']))
            conn.commit()
    return None


def locked_execution(conn, lease, *, retain_history=False):
    owner = conn.execute('SELECT id,is_active,must_change_password FROM "user" WHERE id=%s FOR UPDATE', (lease['owner_id'],)).fetchone()
    source = conn.execute('SELECT id,owner_id,version FROM shipment WHERE id=%s FOR UPDATE', (lease['shipment_id'],)).fetchone()
    job = conn.execute('SELECT * FROM job WHERE id=%s FOR UPDATE', (lease['id'],)).fetchone()
    history_only = (retain_history and job is not None and job['status'] == 'failed'
                    and job['error_category'] == 'owner_inactive' and job['stage'] == 'ocr')
    if (job is None or (job['status'] != 'running' and not history_only) or job['worker_id'] != lease['worker_id']
            or job['attempt'] != lease['attempt'] or job['stage'] != lease['stage']):
        raise LeaseLost('Execution superseded')
    fresh = conn.execute("SELECT heartbeat IS NOT NULL AND heartbeat >= now()-interval '2 minutes' AS fresh FROM job WHERE id=%s", (job['id'],)).fetchone()['fresh']
    if not fresh:
        conn.execute("UPDATE job SET status='interrupted',error_category='heartbeat_lost' WHERE id=%s", (job['id'],))
        conn.commit()
        raise LeaseLost('Execution expired')
    return job, owner, source


def heartbeat(lease):
    with connection() as conn:
        job, owner, source = locked_execution(conn, lease)
        if not identity_valid(owner, source):
            conn.execute("UPDATE job SET status='failed',error_category='owner_inactive' WHERE id=%s", (job['id'],))
            return False
        conn.execute('UPDATE job SET heartbeat=now() WHERE id=%s', (job['id'],))
    return True


def finish(lease, result):
    validate_ocr(result)
    with connection() as conn:
        job, owner, source = locked_execution(conn, lease, retain_history=True)
        results = {**job['stage_results'], 'ocr': result}
        if job['status'] == 'failed' or not identity_valid(owner, source):
            status, stage, category = 'failed', 'ocr', 'owner_inactive'
        elif not current(conn, job, source):
            status, stage, category = 'failed', 'ocr', 'source_changed'
        else:
            status, stage, category = 'pending', 'structure', None
        conn.execute('UPDATE job SET stage_results=%s,status=%s,stage=%s,error_category=%s,heartbeat=now() WHERE id=%s',
                     (Json(results), status, stage, category, job['id']))


def fail(lease, category):
    with connection() as conn:
        job, owner, source = locked_execution(conn, lease)
        if not identity_valid(owner, source):
            category = 'owner_inactive'
        elif not current(conn, job, source):
            category = 'source_changed'
        conn.execute("UPDATE job SET status='failed',error_category=%s WHERE id=%s", (category, job['id']))


def original(lease):
    document_id = UUID(lease['payload']['document_id'])
    if f'document:{document_id}' not in lease['input_versions']:
        raise ValueError('Missing document version')
    with connection() as conn:
        doc = conn.execute('SELECT * FROM document WHERE id=%s AND job_id=%s AND shipment_id=%s',
                           (document_id, lease['id'], lease['shipment_id'])).fetchone()
    if doc is None or not re.fullmatch('[0-9a-f]{32}', doc['storage_key']):
        raise ValueError('Invalid stored original')
    root = Path('/app/uploads').resolve()
    path = root / doc['storage_key']
    if path.is_symlink() or path.resolve().parent != root:
        raise ValueError('Invalid stored path')
    if path.stat().st_size != doc['size'] or hashlib.sha256(path.read_bytes()).hexdigest() != doc['sha256']:
        raise ValueError('Original integrity mismatch')
    return path


def run_one():
    interrupt_stale()
    lease = claim()
    if lease is None:
        return False
    stop = Event()
    lost = Event()

    def pulse():
        while not stop.wait(15):
            try:
                if not heartbeat(lease):
                    # Revocation blocks advancement; finish may retain this attempt's history.
                    return
            except (LeaseLost, psycopg.Error):
                lost.set()
                return

    thread = Thread(target=pulse, daemon=True)
    thread.start()
    category = 'parse_failed'
    try:
        validate_envelope({
            'schema_version': lease['schema_version'], 'job_id': str(lease['id']),
            'owner_id': str(lease['owner_id']), 'shipment_id': str(lease['shipment_id']),
            'input_versions': lease['input_versions'], 'stage': lease['stage'], 'payload': lease['payload'],
        })
        if lease['stage'] == 'draft':
            from app.extraction import draft_notification
            category = 'model_unavailable'
            draft_notification(lease)
        elif lease['stage'] == 'structure':
            from app.extraction import extract_fields, job_context

            context = job_context(str(lease['id']), expected_lease=lease) if os.environ.get('WORKER_API_TOKEN') else None
            if context is None:
                fail(lease, 'model_unavailable')
            else:
                category = 'model_unavailable'
                extract_fields(context['ocr'], context['document_type'], str(lease['id']), lease=lease)
        elif lease['stage'] == 'audit':
            from app.extraction import audit_fields
            audit_fields(lease)
        else:
            from app.ocr import recognize

            result = recognize(str(original(lease)))
            category = 'invalid_output'
            if lost.is_set():
                raise LeaseLost('Heartbeat stopped')
            finish(lease, result)
    except LeaseLost:
        log.warning('job=%s attempt=%s lease_lost', lease['id'], lease['attempt'])
    except psycopg.Error:
        # Leave the running lease to expire; no automatic retry of uncertain writes.
        raise
    except Exception as error:
        log.error('job=%s attempt=%s category=%s exception=%s', lease['id'], lease['attempt'], category, type(error).__name__)
        try:
            fail(lease, category)
        except LeaseLost:
            log.warning('job=%s failure_write_superseded', lease['id'])
    finally:
        stop.set()
        thread.join()
    return True
