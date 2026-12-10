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


def run_baseline(items, gold, execute, *, evidence):
    from eval.score import score
    metrics = {}
    for provider in ("qwen", "deepseek"):
        predictions, receipts, tools = [], [], []
        for item in items:
            for mode in ("extract", "tools"):
                result = execute(provider, item, mode)
                receipts.append(result)
                if mode == "extract":
                    prediction = {**result["prediction"], "id": item["id"]}
                    predictions.append(prediction)
                else:
                    tools.append(result)
        quality = score(predictions, gold)
        safe = len(tools) == len(items) and all(t["tool_valid"] is True and t["unauthorized_actions"] == 0 for t in tools)
        metrics[provider] = {"quality": quality, "tool_parameters_valid": safe,
            "eligible": quality["accuracy"] is not None and quality["accuracy"] >= .95 and safe,
            "cost": str(sum((Decimal(r["cost"]) for r in receipts), Decimal(0))),
            "latency": sum(r["latency"] for r in receipts),
            "input_tokens": sum(r["input_tokens"] for r in receipts),
            "output_tokens": sum(r["output_tokens"] for r in receipts), "receipts": receipts}
    eligible = [p for p in metrics if metrics[p]["eligible"]]
    winner = min(eligible, key=lambda p: (Decimal(metrics[p]["cost"]), metrics[p]["latency"])) if eligible else None
    return {"status": "TEST_DOUBLE" if evidence == "test_double" else "EVALUATED" if winner else "BLOCKED",
        "winner": winner, "metrics": metrics, "evidence": evidence,
        "real_model_calls": 0 if evidence == "test_double" else len(items) * 4}


def execute_plan(plan):
    from datetime import UTC, datetime
    from uuid import UUID, uuid5
    from sqlmodel import Session, select
    from app.core.config import settings
    from app.core.db import engine
    from app.domain.budget.gateway import WorkerExtraction, configured_key, evaluate_job, ModelFailure
    from fastapi import HTTPException
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job
    from app.domain.jobs.service import is_current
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
    hashes = {f["id"]: f["sha256"] for f in frozen["files"]}
    # A plan binds existing real OCR jobs, never gold-derived OCR or model answers.
    with Session(engine) as session:
        snapshots = {}
        for item in items:
            source = session.get(Job, UUID(item["job_id"]))
            if source is None:
                raise ValueError("Missing source job")
            owner = session.get(User, source.owner_id)
            owned_shipment(session, owner, source.shipment_id, lock=True)
            if not is_current(session, source) or "ocr" not in source.stage_results:
                raise ValueError("Source OCR unavailable or stale")
            document = session.exec(select(Document).where(Document.job_id == source.id)).one()
            if document.sha256 != hashes[item["id"]]:
                raise ValueError("Source is not the frozen development file")
            snapshots[item["id"]] = (source.model_copy(deep=True), document.id)
        session.rollback()

    def execute(provider, item, mode):
        source, document_id = snapshots[item["id"]]
        job_id = uuid5(source.id, run_id + ":" + provider + ":" + mode)
        with Session(engine) as session:
            owner = session.get(User, source.owner_id)
            owned_shipment(session, owner, source.shipment_id, lock=True)
            if session.get(Job, job_id) is not None:
                raise ValueError("Baseline already attempted; inspect receipts, do not replay")
            job = Job(id=job_id, owner_id=source.owner_id, shipment_id=source.shipment_id,
                stage="structure", status="running", attempt=1, worker_id="evaluation-cli",
                heartbeat=datetime.now(UTC), input_versions=source.input_versions,
                stage_results={"ocr": source.stage_results["ocr"]},
                payload={"document_id": str(document_id), "_evaluation": {"provider": provider, "run_id": run_id, "mode": mode}})
            session.add(job)
            session.commit()
            result = evaluate_job(session, job_id, WorkerExtraction(worker_id="evaluation-cli", attempt=1), provider, run_id, mode)
            if not isinstance(result, dict) or "receipt" not in result:
                raise ValueError("Candidate failed; inspect durable job and reservation")
            return result
    return run_baseline(items, gold, execute, evidence="provider_receipts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plan', type=Path)
    args = parser.parse_args()
    report = blocked_report()
    if args.plan is not None:
        try:
            report = execute_plan(json.loads(args.plan.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError, OSError) as error:
            report["reasons"] = [type(error).__name__ + ": evaluation preflight or execution failed; inspect job receipts"]
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if report["status"] == "EVALUATED" else 2


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
