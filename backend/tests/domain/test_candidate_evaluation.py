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
