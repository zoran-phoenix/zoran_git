from pathlib import Path


def test_frozen_excel_real_offline_score():
    from eval.excel import evaluate_excel

    report = evaluate_excel(Path("/app/samples/development/manifest.json"))
    assert report["files"] == 4
    assert report["real_model_calls"] == report["ocr_calls"] == 0
    assert report["metrics"]["correct"] == report["metrics"]["denominator"]
    assert report["metrics"]["required_coverage"]["coverage"] == 1
    assert report["metrics"]["differences"]["hits"] == report["metrics"]["differences"]["denominator"]
    assert report["metrics"]["differences"]["false_positives"] == 0
    assert all(entry["cells"] for entry in report["evidence"])
