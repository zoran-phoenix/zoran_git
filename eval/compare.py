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


def evaluation_providers(selected=None):
    if selected is None:
        return ("qwen", "deepseek")
    if selected != "qwen":
        raise ValueError("Invalid selected provider; only qwen is authorized")
    return ("qwen",)


def run_baseline(items, gold, execute, *, evidence, report=None, recovering=False, selected=None, local_excel=None):
    from eval.score import score
    providers = evaluation_providers(selected)
    local_excel = local_excel or {}
    report = {} if report is None else report
    metrics = {}
    report.update(status="BLOCKED", winner=None, metrics=metrics, evidence=evidence,
                  real_model_calls=0, paused=False)
    if selected is not None:
        report["evaluation_mode"] = "selected"
        report["selected"] = selected
        report.pop("reasons", None)
        report.pop("required_protocol", None)
        report["candidates"] = {selected: report.get("candidates", {}).get(selected, {})}
    for provider in providers:
        predictions, receipts, tools = [], [], []
        metrics[provider] = {"receipts": receipts, "eligible": False}
        for item in items:
            if report["paused"] and not recovering:
                break
            for mode in ("extract", "tools"):
                if mode == "extract" and item["id"] in local_excel:
                    result = {
                        "prediction": local_excel[item["id"]], "route": "deterministic_excel",
                        "dispatched": False, "cost": "0", "latency": 0, "input_tokens": 0, "output_tokens": 0,
                    }
                else:
                    result = execute(provider, item, mode)
                result = {**result, "id": item["id"], "mode": mode}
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
                    if not recovering:
                        break
        quality = score(predictions, gold)
        safe = len(tools) == len(items) and all(not t.get("failure") and t["tool_valid"] is True and t["unauthorized_actions"] == 0 for t in tools)
        failed = any(r.get("failure") for r in receipts)
        model_ok = True
        if local_excel:
            excel_ids = local_excel.keys()
            model_quality = score([p for p in predictions if p["id"] not in excel_ids],
                                  [g for g in gold if g["id"] not in excel_ids])
            excel_quality = score([p for p in predictions if p["id"] in excel_ids],
                                  [g for g in gold if g["id"] in excel_ids])
            metrics[provider].update(model_field_quality=model_quality, offline_excel_quality=excel_quality)
            model_ok = model_quality["accuracy"] is not None and model_quality["accuracy"] >= .95
        metrics[provider].update(quality=quality, tool_parameters_valid=safe,
            eligible=not failed and quality["accuracy"] is not None and quality["accuracy"] >= .95 and safe and model_ok,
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


def extraction_contract(plan):
    if "ocr_contract" not in plan:
        return None
    if (plan["ocr_contract"] != "raw-v2" or plan.get("dataset") not in {"development", "acceptance"}
            or plan.get("selected") != "qwen"):
        raise ValueError("raw-v2 requires an explicit selected qwen frozen evaluation plan")
    return "raw-v2"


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
    from app.domain.shipments.service import owned_shipment
    from app.models import User
    from eval.score import verify_manifest

    if not settings.MODEL_EVALUATION_AUTHORIZED or not settings.MODEL_CALLS_AUTHORIZED:
        raise ValueError("Paid candidate evaluation not authorized")
    contract = extraction_contract(plan)
    use_excel = plan.get("deterministic_excel", False)
    if use_excel is not False and (use_excel is not True or contract != "raw-v2"):
        raise ValueError("Deterministic Excel requires an explicit raw-v2 frozen evaluation plan")
    local_excel = {}
    if contract:
        report = {} if report is None else report
        report["ocr_contract"] = contract
    selected = plan.get("selected")
    providers = evaluation_providers(selected)
    # Validate every requested candidate before creating jobs or paid requests.
    from app.domain.budget.gateway import candidate_configuration
    for provider in providers:
        try:
            configured_key(candidate_configuration(provider), evaluation=True)
        except (ModelFailure, HTTPException) as error:
            raise ValueError("Candidate configuration unavailable") from error
    dataset = plan.get("dataset", "development")
    if dataset not in {"development", "acceptance"}:
        raise ValueError("Invalid evaluation dataset")
    if dataset == "acceptance" and selected != "qwen":
        raise ValueError("Acceptance requires selected evaluation")
    manifest_path = ROOT / f"samples/{dataset}/manifest.json"
    gold = verify_manifest(manifest_path)
    items = plan["items"]
    if len(items) != len(gold) or {i["id"] for i in items} != {g["id"] for g in gold}:
        raise ValueError("Exactly the frozen evaluation set is required")
    run_id = plan["run_id"]
    if not isinstance(run_id, str) or not run_id or len(run_id) > 128:
        raise ValueError("Invalid evaluation run id")
    frozen = json.loads(manifest_path.read_text(encoding="utf-8"))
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
            if not is_current(session, source):
                raise ValueError("Source OCR unavailable or stale")
            document = session.exec(select(Document).where(Document.job_id == source.id)).one()
            if document.sha256 != hashes[item["id"]]:
                raise ValueError("Source is not the frozen evaluation file")
            snapshot = source.model_copy(deep=True)
            if Path(document.original_name).suffix.lower() == ".xlsx":
                from openpyxl import load_workbook

                from app.domain.documents.files import MAX_FILE, check_xlsx
                path = Path(settings.UPLOAD_DIR) / document.storage_key
                if not 0 < path.stat().st_size <= MAX_FILE or hashlib.sha256(path.read_bytes()).hexdigest() != document.sha256:
                    raise ValueError("Stored workbook differs from frozen input")
                if use_excel:
                    from eval.excel import parse_frozen
                    revision, values = parse_frozen(path, document.document_type, dataset=dataset)
                    local_excel[item["id"]] = revision.to_evaluation(item["id"], [])
                    snapshot.stage_results = {"cells": {f"单证!{cell}": value for cell, value in values.items()}}
                    snapshots[item["id"]] = (snapshot, document.id)
                    continue
                check_xlsx(path, document.document_type)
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
            for source, _ in snapshots.values() for provider in providers for mode in ("extract", "tools"))

    def execute(provider, item, mode):
        source, document_id = snapshots[item["id"]]
        job_id = uuid5(source.id, run_id + ":" + provider + ":" + mode)
        binding = {"provider": provider, "run_id": run_id, "mode": mode}
        if contract and mode == "extract" and "ocr" in source.stage_results:
            binding.update(dataset=dataset, ocr_contract=contract)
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
    return run_baseline(items, gold, execute, evidence="provider_receipts", report=report,
                        recovering=attempted, selected=selected, local_excel=local_excel)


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
