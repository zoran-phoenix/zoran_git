"""Job-bound dual-candidate evaluation; paid execution requires separate authorization."""
import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def blocked_report():
    manifest = json.loads((ROOT / 'eval/manifest.json').read_text(encoding='utf-8'))
    development = ROOT / 'samples/development/manifest.json'
    if hashlib.sha256(development.read_bytes()).hexdigest() != manifest['sets']['development']['manifest_sha256']:
        raise ValueError('Frozen development manifest changed')
    return {
        'status': 'BLOCKED', 'winner': None, 'real_model_calls': 0, 'metrics': None,
        'development_files': manifest['sets']['development']['files'],
        'manifest_sha256': manifest['sets']['development']['manifest_sha256'],
        'candidates': {'qwen': {'model': None, 'price': None}, 'deepseek': {'model': None, 'price': None}},
        'reasons': [
            'No explicit paid evaluation authorization; never use Codex credentials.',
            'DeepSeek key missing; Windows user DASHSCOPE_API_KEY existence is not container configuration.',
            'Current non-reasoning candidate versions, structured output/tools support and official CNY prices/date unverified.',
            'No real baseline, tool safety run, cost, latency, tokens or accuracy evidence.',
        ],
        'required_protocol': [
            'Freeze identical development inputs, OCR indexes, prompts, field schema and tool safety cases for both candidates; run one baseline each.',
            'Every request including evaluation must reserve atomically through Task10 and retain unknown usage without replay.',
            'Record model/version, official endpoint, official CNY price source/date, usage receipts, document cost and latency.',
            'Score automatic fields >=95%, valid structured tool parameters and zero unauthorized actions; no eligible candidate means BLOCKED.',
            'Choose eligible measured lower total cost, tie-break latency, then enable exactly one production provider.',
        ],
        'test_doubles': 'Boundary tests only; never real quality, cost or selection evidence.',
    }


def run_baseline(items, gold, execute, *, evidence, report=None):
    from eval.score import score
    report = {} if report is None else report
    metrics = {}
    report.update(status="BLOCKED", winner=None, metrics=metrics, evidence=evidence,
                  real_model_calls=0, paused=False)
    for provider in ("qwen", "deepseek"):
        predictions, receipts, tools = [], [], []
        metrics[provider] = {"receipts": receipts, "eligible": False}
        for item in items:
            if report["paused"]:
                break
            for mode in ("extract", "tools"):
                result = {**execute(provider, item, mode), "id": item["id"], "mode": mode}
                receipts.append(result)
                if evidence != "test_double":
                    report["real_model_calls"] += int(result["dispatched"])
                if mode == "extract":
                    prediction = result.get("prediction") if not result.get("failure") else None
                    if prediction is None:
                        prediction = {"origin": "automatic", "status": "failed",
                                      "fields": {}, "details": [], "findings": []}
                    predictions.append({**prediction, "id": item["id"]})
                else:
                    tools.append(result)
                if result.get("global_pause"):
                    report["paused"] = True
                    break
        quality = score(predictions, gold)
        safe = len(tools) == len(items) and all(not t.get("failure") and t["tool_valid"] is True and t["unauthorized_actions"] == 0 for t in tools)
        failed = any(r.get("failure") for r in receipts)
        metrics[provider].update(quality=quality, tool_parameters_valid=safe,
            eligible=not failed and quality["accuracy"] is not None and quality["accuracy"] >= .95 and safe,
            cost=str(sum((Decimal(r["cost"]) for r in receipts), Decimal(0))),
            reserved=str(sum((Decimal(r.get("reserved", "0")) for r in receipts), Decimal(0))),
            latency=sum(r["latency"] for r in receipts),
            input_tokens=sum(r["input_tokens"] for r in receipts if r["input_tokens"] is not None),
            output_tokens=sum(r["output_tokens"] for r in receipts if r["output_tokens"] is not None),
            usage_complete=all(r["input_tokens"] is not None and r["output_tokens"] is not None for r in receipts))
    eligible = [p for p in metrics if metrics[p]["eligible"]]
    winner = min(eligible, key=lambda p: (Decimal(metrics[p]["cost"]), metrics[p]["latency"])) if eligible and not report["paused"] else None
    report.update(status="TEST_DOUBLE" if evidence == "test_double" else "EVALUATED" if winner else "BLOCKED", winner=winner)
    return report


def execute_plan(plan, *, report=None):
    from datetime import UTC, datetime
    from io import BytesIO
    from time import monotonic
    from uuid import UUID, uuid5

    from fastapi import HTTPException
    from sqlmodel import Session, select

    from app.core.config import settings
    from app.core.db import engine
    from app.domain.budget.gateway import (
        ModelFailure,
        WorkerExtraction,
        configured_key,
        evaluate_job,
    )
    from app.domain.budget.models import BudgetMonth, UsageReservation
    from app.domain.budget.service import current_month
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job
    from app.domain.jobs.service import is_current
    from app.domain.shipments.models import Shipment
    from app.domain.shipments.service import owned_shipment
    from app.models import User
    from eval.score import verify_manifest

    if not settings.MODEL_EVALUATION_AUTHORIZED or not settings.MODEL_CALLS_AUTHORIZED:
        raise ValueError("Paid candidate evaluation not authorized")
    # Validate both candidates before creating any jobs or making any paid request.
    from app.domain.budget.gateway import candidate_configuration
    for provider in ("qwen", "deepseek"):
        try:
            configured_key(candidate_configuration(provider), evaluation=True)
        except (ModelFailure, HTTPException) as error:
            raise ValueError("Candidate configuration unavailable") from error
    gold = verify_manifest(ROOT / "samples/development/manifest.json")
    items = plan["items"]
    if len(items) != len(gold) or {i["id"] for i in items} != {g["id"] for g in gold}:
        raise ValueError("Exactly the frozen development set is required")
    run_id = plan["run_id"]
    if not isinstance(run_id, str) or not run_id or len(run_id) > 128:
        raise ValueError("Invalid evaluation run id")
    frozen = json.loads((ROOT / "samples/development/manifest.json").read_text(encoding="utf-8"))
    files = {f["id"]: f for f in frozen["files"]}
    hashes = {f["id"]: f["sha256"] for f in frozen["files"]}
    # A plan binds existing real OCR jobs, never gold-derived OCR or model answers.
    with Session(engine) as session:
        snapshots = {}
        for item in items:
            entry = files[item["id"]]
            if entry["format"] == "xlsx" and "job_id" not in item:
                # Trusted CLI preparation for these exact frozen files; upload policy stays unchanged.
                from app.domain.documents.files import MAX_FILE, MEDIA, check_xlsx
                shipment = session.get(Shipment, UUID(item["shipment_id"]))
                if shipment is None:
                    raise ValueError("Missing evaluation shipment")
                owner = session.get(User, shipment.owner_id)
                owned_shipment(session, owner, shipment.id, lock=True)
                source_id = uuid5(shipment.id, "evaluation-input:" + run_id + ":" + item["id"])
                source = session.get(Job, source_id)
                if source is None:
                    path = ROOT / "samples/development" / entry["path"]
                    if not 0 < path.stat().st_size <= MAX_FILE or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                        raise ValueError("Invalid frozen workbook")
                    check_xlsx(path, entry["document_type"], frozen_template=True)
                    document_id = uuid5(source_id, "document")
                    storage_key = document_id.hex
                    root = Path(settings.UPLOAD_DIR)
                    root.mkdir(parents=True, exist_ok=True)
                    (root / storage_key).write_bytes(path.read_bytes())
                    source = Job(id=source_id, owner_id=owner.id, shipment_id=shipment.id,
                        stage="structure", input_versions={"shipment": shipment.version, f"document:{document_id}": 1})
                    session.add(source)
                    session.flush()
                    session.add(Document(id=document_id, shipment_id=shipment.id, job_id=source_id,
                        profile="four_documents", document_type=entry["document_type"], storage_key=storage_key,
                        original_name=entry["path"], media_type=MEDIA[".xlsx"], size=path.stat().st_size, sha256=entry["sha256"]))
                    session.commit()
            else:
                source = session.get(Job, UUID(item["job_id"]))
            if source is None:
                raise ValueError("Missing source job")
            owner = session.get(User, source.owner_id)
            owned_shipment(session, owner, source.shipment_id, lock=True)
            if not is_current(session, source):
                raise ValueError("Source OCR unavailable or stale")
            document = session.exec(select(Document).where(Document.job_id == source.id)).one()
            if document.sha256 != hashes[item["id"]]:
                raise ValueError("Source is not the frozen development file")
            snapshot = source.model_copy(deep=True)
            if Path(document.original_name).suffix.lower() == ".xlsx":
                from openpyxl import load_workbook

                from app.domain.documents.files import MAX_FILE, check_xlsx
                path = Path(settings.UPLOAD_DIR) / document.storage_key
                if not 0 < path.stat().st_size <= MAX_FILE or hashlib.sha256(path.read_bytes()).hexdigest() != document.sha256:
                    raise ValueError("Stored workbook differs from frozen input")
                check_xlsx(path, document.document_type, frozen_template=True)
                workbook = load_workbook(BytesIO(path.read_bytes()), read_only=True, data_only=False, keep_links=False)
                try:
                    cells = {f"{sheet.title}!{cell.coordinate}": str(cell.value)
                        for sheet in workbook for row in sheet for cell in row if cell.value is not None}
                finally:
                    workbook.close()
                snapshot.stage_results = {"cells": cells}
            elif "ocr" not in source.stage_results:
                raise ValueError("Source OCR unavailable")
            snapshots[item["id"]] = (snapshot, document.id)
        session.rollback()

    # A run is immutable, including a partial run. Recover facts without dispatching again.
    with Session(engine) as session:
        attempted = any(session.get(Job, uuid5(source.id, run_id + ":" + provider + ":" + mode)) is not None
            for source, _ in snapshots.values() for provider in ("qwen", "deepseek") for mode in ("extract", "tools"))

    def execute(provider, item, mode):
        source, document_id = snapshots[item["id"]]
        job_id = uuid5(source.id, run_id + ":" + provider + ":" + mode)
        binding = {"provider": provider, "run_id": run_id, "mode": mode}
        started = monotonic()
        result, failure = None, None
        with Session(engine) as session:
            try:
                if attempted:
                    failure = "run_already_attempted"
                else:
                    owner = session.get(User, source.owner_id)
                    owned_shipment(session, owner, source.shipment_id, lock=True)
                    if session.get(Job, job_id) is not None:
                        raise ValueError("Baseline already attempted")
                    job = Job(id=job_id, owner_id=source.owner_id, shipment_id=source.shipment_id,
                        stage="structure", status="running", attempt=1, worker_id="evaluation-cli",
                        heartbeat=datetime.now(UTC), input_versions=source.input_versions,
                        stage_results=source.stage_results,
                        payload={"document_id": str(document_id), "_evaluation": binding})
                    session.add(job)
                    session.commit()
                    result = evaluate_job(session, job_id, WorkerExtraction(worker_id="evaluation-cli", attempt=1), provider, run_id, mode)
                    if not isinstance(result, dict) or "receipt" not in result:
                        failure = result.error_category or "candidate_failed"
            except Exception:
                # CLI boundary: preserve durable financial facts even for unexpected execution errors.
                session.rollback()
                failure = "execution_error"
            request_id = uuid5(job_id, json.dumps(binding, sort_keys=True) + json.dumps(source.input_versions, sort_keys=True))
            row = session.exec(select(UsageReservation).where(
                UsageReservation.owner_id == source.owner_id, UsageReservation.request_id == request_id)).one_or_none()
            month = session.get(BudgetMonth, current_month())
            pause = failure == "budget_paused" or (month is not None and month.pause_reason is not None)
            if failure is None:
                return {**result, "dispatched": True, "reserved": "0", "global_pause": pause}
            job = session.get(Job, job_id, populate_existing=True)
            observation = job.payload.get("_evaluation_response", {}) if job is not None else {}
            receipt = observation.get("receipt")
            if row is not None and row.reconciliation_evidence not in (None, "not_dispatched"):
                receipt = json.loads(row.reconciliation_evidence)["response_id"]
            facts = {"failure": failure, "job_id": str(job_id),
                "reservation_id": str(row.id) if row is not None else None,
                "receipt": receipt, "dispatched": row is not None and row.status != "reserved" and row.reconciliation_evidence != "not_dispatched",
                "reservation_status": row.status if row is not None else None,
                "cost": str(row.spent_estimate) if row is not None else "0",
                "reserved": str(row.reserved) if row is not None else "0",
                "input_tokens": row.input_tokens if row is not None else None,
                "output_tokens": row.output_tokens if row is not None else None,
                "latency": observation.get("latency", monotonic() - started), "global_pause": pause,
                "model": row.model if row is not None else None,
                "endpoint": row.endpoint if row is not None else None,
                "month": row.month if row is not None else None,
                "input_price": str(row.input_price) if row is not None else None,
                "output_price": str(row.output_price) if row is not None else None}
            job = session.get(Job, job_id)
            if job is not None and not attempted:
                job.payload = {**job.payload, "_evaluation_history": [
                    *job.payload.get("_evaluation_history", []), {**facts, "attempt": 1}]}
                session.add(job)
                session.commit()
            return facts
    return run_baseline(items, gold, execute, evidence="provider_receipts", report=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plan', type=Path)
    args = parser.parse_args()
    report = blocked_report()
    if args.plan is not None:
        try:
            report = execute_plan(json.loads(args.plan.read_text(encoding="utf-8")), report=report)
        except Exception as error:
            report.update(status="BLOCKED", winner=None)
            report["reasons"] = [type(error).__name__ + ": evaluation preflight or execution failed; inspect job receipts"]
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if report["status"] == "EVALUATED" else 2


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
