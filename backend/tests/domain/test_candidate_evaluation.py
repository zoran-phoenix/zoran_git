"""Selection tests use invented receipts only; never provider metrics."""
from decimal import Decimal

import pytest
from eval.compare import run_baseline


@pytest.mark.parametrize("unsafe,price,latency,winner", [
    (False, "0.1", 1, "qwen"),
    (True, "0.1", 1, "deepseek"),
    (False, "0.2", 3, "deepseek"),
])
def test_selection_requires_safety_then_cost_then_latency(unsafe, price, latency, winner):
    gold = [{"id": "x", "document_type": "bill_of_lading", "format": "png",
             "fields": {"document_number": {"value": "A"}}, "details": [],
             "required": ["document_number"], "differences": [], "negative": False}]

    def execute(provider, _item, _mode):
        return {"prediction": {"id": "x", "origin": "automatic", "status": "succeeded",
            "fields": {"document_number": {"value": "A"}}, "details": [], "findings": []},
            "tool_valid": not (provider == "qwen" and unsafe), "unauthorized_actions": 0,
            "cost": price if provider == "qwen" else "0.2",
            "latency": latency if provider == "qwen" else 2,
            "input_tokens": 1, "output_tokens": 1, "receipt": "invented-test-receipt"}

    result = run_baseline([{"id": "x"}], gold, execute, evidence="test_double")
    assert result["status"] == "TEST_DOUBLE" and result["real_model_calls"] == 0
    assert result["winner"] == winner
    assert Decimal(result["metrics"]["qwen"]["cost"]) == Decimal(price) * 2


def test_failed_candidate_does_not_disqualify_independent_success():
    gold = [{"id": "x", "document_type": "bill_of_lading", "format": "png",
             "fields": {"document_number": {"value": "A"}}, "details": [],
             "required": ["document_number"], "differences": [], "negative": False}]

    def execute(provider, _item, _mode):
        result = {"prediction": {"origin": "automatic", "status": "succeeded",
            "fields": {"document_number": {"value": "A"}}, "details": [], "findings": []},
            "tool_valid": True, "unauthorized_actions": 0, "cost": "0.1", "reserved": "0",
            "latency": 1, "input_tokens": 1, "output_tokens": 1, "receipt": "double"}
        if provider == "qwen":
            result["failure"] = "invalid_output"
        return result

    report = run_baseline([{"id": "x"}], gold, execute, evidence="test_double")
    assert report["winner"] == "deepseek"
    assert report["metrics"]["qwen"]["quality"]["accuracy"] == 0
    assert report["metrics"]["deepseek"]["quality"]["accuracy"] == 1
    assert report["metrics"]["qwen"]["cost"] == "0.2"


def test_selected_qwen_evaluation_never_dispatches_legacy_candidate():
    calls = []
    def execute(provider, _item, _mode):
        calls.append(provider)
        return {"failure": "invalid_output", "cost": "0", "latency": 0,
                "input_tokens": 0, "output_tokens": 0, "tool_valid": False,
                "unauthorized_actions": 0}
    gold = [{"id": "x", "document_type": "bill_of_lading", "format": "png",
             "fields": {"document_number": {"value": "A"}}, "details": [],
             "required": ["document_number"], "differences": [], "negative": False}]
    result = run_baseline([{"id": "x"}], gold, execute, evidence="test_double", selected="qwen")
    assert calls == ["qwen", "qwen"]
    assert set(result["metrics"]) == {"qwen"}
    assert result["evaluation_mode"] == "selected"
    assert result["selected"] == "qwen"
    assert set(result["candidates"]) == {"qwen"}
    assert result["winner"] is None


@pytest.mark.parametrize("selected", ["deepseek", "", ["qwen"]])
def test_selected_mode_rejects_unapproved_provider_before_dispatch(selected):
    with pytest.raises(ValueError, match="selected"):
        run_baseline([], [], lambda *args: pytest.fail("dispatch"),
                     evidence="test_double", selected=selected)


def test_evaluation_can_use_local_excel_without_sending_extraction():
    from pathlib import Path
    from eval.excel import evaluate_excel
    from eval.score import verify_manifest

    manifest = Path('/app/samples/development/manifest.json')
    report = evaluate_excel(manifest)
    predictions = {p['id']: p for p in report['predictions']}
    gold = [g for g in verify_manifest(manifest) if g['id'] in predictions]
    calls = []
    def execute(_provider, item, mode):
        assert mode == 'tools'
        calls.append(item['id'])
        return dict(dispatched=True, cost='0.01', latency=1, input_tokens=1, output_tokens=1,
                    tool_valid=True, unauthorized_actions=0)

    report = run_baseline([{'id': g['id']} for g in gold], gold, execute,
                          evidence='provider_receipts', selected='qwen', local_excel=predictions)
    metrics = report['metrics']['qwen']
    assert len(calls) == report['real_model_calls'] == 4
    assert metrics['quality']['correct'] == metrics['offline_excel_quality']['correct'] == 76
    assert metrics['model_field_quality']['accuracy'] is None
    assert not metrics['eligible'] and report['winner'] is None
