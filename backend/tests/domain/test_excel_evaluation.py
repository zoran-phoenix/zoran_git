from pathlib import Path

import pytest


@pytest.mark.parametrize("dataset", ["development", "acceptance"])
def test_frozen_excel_real_offline_score(monkeypatch, tmp_path, dataset):
    from app.domain.documents import files

    # Acceptance validates both fixture sets against the common hash anchor.
    manifests = ["eval/manifest.json", "samples/development/manifest.json"]
    if dataset == "acceptance":
        manifests.append("samples/acceptance/manifest.json")
    for relative in manifests:
        dest = tmp_path / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((Path("/app") / relative).read_bytes())
    monkeypatch.setattr(files, "FROZEN_ROOT", tmp_path)
    from eval.excel import evaluate_excel

    report = evaluate_excel(Path(f"/app/samples/{dataset}/manifest.json"), dataset=dataset)
    assert report["files"] == 4
    assert report["real_model_calls"] == report["ocr_calls"] == 0
    assert report["metrics"]["correct"] == report["metrics"]["denominator"]
    assert report["metrics"]["required_coverage"]["coverage"] == 1
    assert report["metrics"]["differences"]["hits"] == report["metrics"]["differences"]["denominator"]
    assert report["metrics"]["differences"]["false_positives"] == 0
    assert all(entry["cells"] for entry in report["evidence"])
