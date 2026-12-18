"""Explicit one-off initialization, run after migrations with the API image."""
import os
from pathlib import Path

import psycopg
from psycopg import sql


def main():
    password = os.environ['WORKER_DB_PASSWORD']
    if len(password) < 24:
        raise ValueError('Use a random worker DB password of at least 24 characters')
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='ocr_worker'").fetchone():
            conn.execute('CREATE ROLE ocr_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT')
        conn.execute(sql.SQL('ALTER ROLE ocr_worker PASSWORD {}').format(sql.Literal(password)))
        conn.execute('GRANT CONNECT ON DATABASE app TO ocr_worker')
        conn.execute('GRANT USAGE ON SCHEMA public TO ocr_worker')
        # PostgreSQL row locking requires UPDATE on at least one column.
        conn.execute('GRANT SELECT (id,is_active,must_change_password), UPDATE (id) ON "user" TO ocr_worker')
        conn.execute('GRANT SELECT (id,owner_id,version), UPDATE (id) ON shipment TO ocr_worker')
        conn.execute('GRANT SELECT ON document,job TO ocr_worker')
        conn.execute('GRANT UPDATE (status,stage,stage_results,worker_id,attempt,error_category,heartbeat) ON job TO ocr_worker')
    model_root = Path('/models')
    model_root.mkdir(exist_ok=True)
    os.chown(model_root, 10001, 10001)
    print('Worker role grants and model volume initialized; no migration or administrator created')


if __name__ == '__main__':
    main()
