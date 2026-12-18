"""Offline maintenance commands, deliberately absent from HTTP/assistant tools."""
import hashlib
import json
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, select


def checked_file(root: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or "\\" in relative:
        raise ValueError("Unsafe original path")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("Unsafe original path")
    return resolved


def verify_file(root: Path, relative: str, expected: str) -> str:
    path = checked_file(root, relative)
    if not path.is_file():
        raise ValueError("Missing original")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError("Original hash mismatch")
    return actual


def interrupt_restored_jobs(session: Session):
    # All restored running leases belong to the old installation, even if fresh.
    session.exec(text("UPDATE job SET status='interrupted', error_category='restore_interrupted' WHERE status='running'"))
    session.commit()


def snapshot(session: Session) -> dict:
    from app.domain.documents.models import Document
    from app.domain.imports.models import ImportPreflight
    from app.models import SQLModel

    files = {}
    root = Path("/app/uploads")
    for doc in session.exec(select(Document)).all():
        files[str(doc.id)] = verify_file(root, doc.storage_key, doc.sha256)
    for preflight in session.exec(select(ImportPreflight)).all():
        path = Path(preflight.storage_path)
        relative = str(path.relative_to(root)) if path.is_absolute() else str(path)
        files[str(preflight.id)] = verify_file(root, relative, preflight.file_hash)
    tables = {}
    # Hash all rows; normalize only the intentional fencing of old running leases.
    for table in SQLModel.metadata.sorted_tables:
        rows = []
        for row in session.execute(table.select()).mappings():
            value = dict(row)
            if table.name == "job" and (value["status"] == "running" or value["error_category"] == "restore_interrupted"):
                value["status"] = "interrupted"
                value["error_category"] = "restore_interrupted"
            rows.append(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False))
        tables[table.name] = {"count": len(rows), "sha256": hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()}
    return {"tables": tables, "document_hashes": files}


if __name__ == "__main__":
    import sys

    from app.core.db import engine

    with Session(engine) as session:
        if sys.argv[1:] == ["interrupt"]:
            interrupt_restored_jobs(session)
        elif sys.argv[1:] == ["snapshot"]:
            sys.stdout.write(json.dumps(snapshot(session), sort_keys=True) + "\n")
        else:
            raise SystemExit("Expected snapshot or interrupt")
