"""Real PostgreSQL lease tests; no API application imports."""
import hashlib
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Json


def test_worker_database_interface():
    from app.jobs import claim, finish, heartbeat, interrupt_stale, run_one

    assert all(callable(f) for f in (claim, finish, heartbeat, interrupt_stale, run_one))


@pytest.fixture
def queued():
    ids = {name: uuid4() for name in ('owner', 'shipment', 'job', 'document')}
    key = uuid4().hex
    path = Path('/app/uploads') / key
    data = Path('/app/samples/development/ocr-smoke/invoice.png').read_bytes()
    path.write_bytes(data)
    with psycopg.connect(os.environ['TEST_ADMIN_DATABASE_URL'], row_factory=dict_row) as c:
        c.execute('INSERT INTO "user" (id,email,hashed_password,is_active,is_superuser,must_change_password,credential_version) VALUES (%s,%s,%s,true,false,false,0)',
                  (ids['owner'], f'{uuid4().hex}@example.test', 'not-a-login-hash'))
        c.execute('''INSERT INTO shipment (id,owner_id,version,quote_version,order_reference,origin_address,origin_country,destination_address,destination_country,destination_postcode,sender,recipient,expected_days,cargo_category,currency,trade_terms)
                     VALUES (%s,%s,1,1,%s,'synthetic','CN','synthetic','US','00123','synthetic','synthetic',10,'普通货','USD','DAP')''',
                  (ids['shipment'], ids['owner'], uuid4().hex))
        versions = {'shipment': 1, f"document:{ids['document']}": 1}
        c.execute('''INSERT INTO job (id,owner_id,shipment_id,schema_version,status,stage,input_versions,payload,stage_results,attempt,created_at)
                     VALUES (%s,%s,%s,1,'pending','ocr',%s,%s,%s,0,now())''',
                  (ids['job'], ids['owner'], ids['shipment'], Json(versions),
                   Json({'document_id': str(ids['document'])}), Json({})))
        c.execute('''INSERT INTO document (id,shipment_id,job_id,version,profile,document_type,storage_key,original_name,media_type,size,sha256,created_at)
                     VALUES (%s,%s,%s,1,'small_parcel','invoice',%s,'synthetic.png','image/png',%s,%s,now())''',
                  (ids['document'], ids['shipment'], ids['job'], key, len(data), hashlib.sha256(data).hexdigest()))
    yield ids
    with psycopg.connect(os.environ['TEST_ADMIN_DATABASE_URL']) as c:
        c.execute('DELETE FROM "user" WHERE id=%s', (ids['owner'],))
    path.unlink()


def row(ids):
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as c:
        return c.execute('SELECT * FROM job WHERE id=%s', (ids['job'],)).fetchone()


def change(sql, args):
    with psycopg.connect(os.environ['TEST_ADMIN_DATABASE_URL']) as c:
        c.execute(sql, args)


def test_claim_once_and_skip_locked_owner(queued):
    from app.jobs import claim

    with psycopg.connect(os.environ['DATABASE_URL']) as locked:
        locked.execute('SELECT id FROM "user" WHERE id=%s FOR UPDATE', (queued['owner'],))
        assert claim('blocked-owner') is None
    barrier = Barrier(2)

    def race(n):
        barrier.wait()
        return claim(f'worker-{n}')

    with ThreadPoolExecutor(2) as pool:
        leases = list(pool.map(race, range(2)))
    assert sum(lease is not None for lease in leases) == 1
    assert row(queued)['attempt'] == 1


def test_real_run_preserves_ocr_and_blocks_structure(queued):
    from app.jobs import run_one

    assert run_one()
    saved = row(queued)
    assert saved['status'] == 'pending' and saved['stage'] == 'structure'
    assert '商业发票' in ''.join(t['text'] for t in saved['stage_results']['ocr']['pages'][0]['tokens'])
    assert run_one()
    blocked = row(queued)
    assert blocked['status'] == 'failed' and blocked['error_category'] == 'model_unavailable'
    assert blocked['stage_results'] == saved['stage_results']
    assert not run_one(), 'no automatic retry after failure'


@pytest.mark.parametrize('mutation,category', [
    ('UPDATE "user" SET is_active=false WHERE id=%s', 'owner_inactive'),
    ('UPDATE "user" SET must_change_password=true WHERE id=%s', 'owner_inactive'),
    ('UPDATE shipment SET version=2 WHERE owner_id=%s', 'source_changed'),
    ('UPDATE document SET version=2 WHERE shipment_id=(SELECT id FROM shipment WHERE owner_id=%s)', 'source_changed'),
])
def test_recheck_before_claim(queued, mutation, category):
    from app.jobs import claim

    change(mutation, (queued['owner'],))
    assert claim('guarded') is None
    assert row(queued)['error_category'] == category


@pytest.mark.parametrize('target', ['owner', 'shipment', 'document'])
def test_history_retained_if_source_changes_during_execution(queued, target):
    from app.jobs import claim, finish
    from app.ocr import recognize

    lease = claim('history')
    result = recognize('/app/samples/development/ocr-smoke/invoice.png')
    if target == 'owner':
        change('UPDATE "user" SET is_active=false WHERE id=%s', (queued[target],))
    else:
        change(f'UPDATE {target} SET version=2 WHERE id=%s', (queued[target],))
    finish(lease, result)
    saved = row(queued)
    assert saved['status'] == 'failed'
    assert saved['error_category'] == ('owner_inactive' if target == 'owner' else 'source_changed')
    assert saved['stage_results']['ocr'] == result


def test_heartbeat_expiry_retry_rejects_old_attempt(queued):
    from app.jobs import LeaseLost, claim, finish, heartbeat, interrupt_stale
    from app.ocr import recognize

    first = claim('same-worker')
    assert heartbeat(first)
    change("UPDATE job SET heartbeat=now()-interval '3 minutes' WHERE id=%s", (queued['job'],))
    interrupt_stale()
    assert row(queued)['status'] == 'interrupted'
    assert claim('automatic') is None
    # Same state transition as the API's explicit retry, using only the DB contract.
    change("UPDATE job SET status='pending',worker_id=NULL,error_category=NULL WHERE id=%s", (queued['job'],))
    second = claim('same-worker')
    assert second['attempt'] == first['attempt'] + 1
    result = recognize('/app/samples/development/ocr-smoke/invoice.png')
    with pytest.raises(LeaseLost):
        finish(first, result)
    with pytest.raises(LeaseLost):
        heartbeat(first)
    assert row(queued)['stage_results'] == {}
    finish(second, result)
    assert row(queued)['stage_results']['ocr'] == result


def test_corrupt_original_fails_without_fake_result(queued):
    from app.jobs import run_one

    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        key = c.execute('SELECT storage_key FROM document WHERE id=%s', (queued['document'],)).fetchone()[0]
    (Path('/app/uploads') / key).write_bytes(b'corrupt')
    assert run_one()
    assert row(queued)['status'] == 'failed'
    assert row(queued)['error_category'] == 'parse_failed'
    assert row(queued)['stage_results'] == {}


def test_untrusted_path_is_not_resolved(queued):
    from app.jobs import run_one

    change('UPDATE document SET storage_key=%s WHERE id=%s', ('../private', queued['document']))
    assert run_one()
    assert row(queued)['error_category'] == 'parse_failed'


def test_worker_role_cannot_read_credentials_or_edit_source(queued):
    with psycopg.connect(os.environ['DATABASE_URL']) as c:
        assert c.execute('SELECT current_user').fetchone()[0] == 'ocr_worker'
        for statement in ('SELECT hashed_password FROM "user"',
                          'UPDATE shipment SET version=99', 'DELETE FROM job',
                          'UPDATE document SET version=99'):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(statement)
            c.rollback()


def test_heartbeat_rejects_disabled_account(queued):
    from app.jobs import claim, heartbeat

    lease = claim('disabled-during-run')
    change('UPDATE "user" SET is_active=false WHERE id=%s', (queued['owner'],))
    assert heartbeat(lease) is False
    assert row(queued)['error_category'] == 'owner_inactive'


def test_ocr_then_structure_failure_never_erases_evidence(queued):
    from app.jobs import run_one

    change("UPDATE job SET stage='structure',stage_results=%s WHERE id=%s",
           (Json({'ocr': {'history_fixture': 'not recognition evidence'}}), queued['job']))
    assert run_one()
    saved = row(queued)
    assert saved['error_category'] == 'model_unavailable'
    assert saved['stage_results'] == {'ocr': {'history_fixture': 'not recognition evidence'}}


def test_hard_kill_requires_explicit_retry_and_real_ocr_survives(queued):
    from app.jobs import interrupt_stale, run_one

    child = subprocess.Popen([sys.executable, '-c', 'from app.jobs import run_one; run_one()'])
    try:
        deadline = time.monotonic() + 20
        while row(queued)['status'] != 'running':
            assert child.poll() is None, 'worker exited before claim'
            assert time.monotonic() < deadline, 'worker did not claim'
            time.sleep(0.05)
        os.kill(child.pid, signal.SIGKILL)
        assert child.wait(timeout=10) == -signal.SIGKILL
        assert row(queued)['stage_results'] == {}
        change("UPDATE job SET heartbeat=now()-interval '3 minutes' WHERE id=%s", (queued['job'],))
        interrupt_stale()
        assert row(queued)['status'] == 'interrupted'
        assert not run_one(), 'crash must not cause automatic retry'
        change("UPDATE job SET status='pending',worker_id=NULL,error_category=NULL WHERE id=%s", (queued['job'],))
        assert run_one()
        saved = row(queued)
        assert saved['attempt'] == 2 and saved['stage'] == 'structure'
        assert saved['stage_results']['ocr']['pages'][0]['tokens']
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)


def test_database_disconnect_cannot_publish_result(queued):
    from app.jobs import claim, connection, interrupt_stale, locked_execution

    lease = claim('disconnect')
    with pytest.raises(psycopg.OperationalError):
        with connection() as worker_connection:
            pid = worker_connection.info.backend_pid
            change('SELECT pg_terminate_backend(%s)', (pid,))
            locked_execution(worker_connection, lease)
    saved = row(queued)
    assert saved['status'] == 'running' and saved['stage_results'] == {}
    change("UPDATE job SET heartbeat=now()-interval '3 minutes' WHERE id=%s", (queued['job'],))
    interrupt_stale()
    assert row(queued)['status'] == 'interrupted'


@pytest.mark.parametrize('after_pulse', ['disabled', 'reactivated', 'retry', 'expired'])
def test_real_pulse_disabled_owner_retains_only_same_valid_attempt(queued, monkeypatch, after_pulse):
    from app import jobs, ocr

    pulsed = Event()
    real_heartbeat, real_recognize = jobs.heartbeat, ocr.recognize
    results = []

    def heartbeat(lease):
        alive = real_heartbeat(lease)
        if not alive:
            pulsed.set()
        return alive

    def recognize(path):
        change('UPDATE "user" SET is_active=false WHERE id=%s', (queued['owner'],))
        assert pulsed.wait(25), 'real pulse did not detect disabled owner'
        saved = row(queued)
        assert saved['status'] == 'failed' and saved['error_category'] == 'owner_inactive'
        if after_pulse in ('reactivated', 'retry'):
            change('UPDATE "user" SET is_active=true WHERE id=%s', (queued['owner'],))
        if after_pulse == 'retry':
            change("UPDATE job SET status='pending',worker_id=NULL,error_category=NULL WHERE id=%s", (queued['job'],))
            assert jobs.claim('replacement')['attempt'] == 2
        if after_pulse == 'expired':
            change("UPDATE job SET heartbeat=now()-interval '3 minutes' WHERE id=%s", (queued['job'],))
        result = real_recognize(path)
        results.append(result)
        return result

    monkeypatch.setattr(jobs, 'heartbeat', heartbeat)
    monkeypatch.setattr(ocr, 'recognize', recognize)
    assert jobs.run_one()
    saved = row(queued)
    if after_pulse in ('retry', 'expired'):
        assert saved['stage_results'] == {}
    else:
        assert saved['stage_results']['ocr'] == results[0]
        assert saved['status'] == 'failed' and saved['stage'] == 'ocr'
        assert saved['error_category'] == 'owner_inactive'


def test_resident_process_recovers_after_real_database_disconnect(queued):
    name = 'task8-disconnect-' + uuid4().hex
    child = subprocess.Popen([sys.executable, '-m', 'app.main'],
                             env={**os.environ, 'PGAPPNAME': name})

    def wait_for(check):
        deadline = time.monotonic() + 35
        while not check():
            assert child.poll() is None, 'resident worker exited after DB disconnect'
            assert time.monotonic() < deadline, 'resident worker did not recover'
            time.sleep(0.05)

    try:
        wait_for(lambda: row(queued)['status'] == 'running')
        with psycopg.connect(os.environ['TEST_ADMIN_DATABASE_URL']) as admin:
            admin.execute('SELECT id FROM "user" WHERE id=%s FOR UPDATE', (queued['owner'],))

            def terminate_waiting_connection():
                admin.execute('SELECT pg_stat_clear_snapshot()')
                pid = admin.execute("SELECT pid FROM pg_stat_activity WHERE application_name=%s AND wait_event_type='Lock'", (name,)).fetchone()
                if pid:
                    assert admin.execute('SELECT pg_terminate_backend(%s)', pid).fetchone()[0]
                    return True
                return False

            wait_for(terminate_waiting_connection)
        time.sleep(3)
        assert child.poll() is None, 'resident worker exited after DB disconnect'
        saved = row(queued)
        assert saved['attempt'] == 1 and saved['stage_results'] == {}
        change("UPDATE job SET heartbeat=now()-interval '3 minutes' WHERE id=%s", (queued['job'],))
        wait_for(lambda: row(queued)['status'] == 'interrupted')
        assert row(queued)['attempt'] == 1, 'uncertain job must not replay'
        change("UPDATE job SET status='pending',worker_id=NULL,error_category=NULL WHERE id=%s", (queued['job'],))
        wait_for(lambda: 'ocr' in row(queued)['stage_results'])
        saved = row(queued)
        assert saved['attempt'] >= 2
        assert saved['stage_results']['ocr']['pages'][0]['tokens']
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=30)
