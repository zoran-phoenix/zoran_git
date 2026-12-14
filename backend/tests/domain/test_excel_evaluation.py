from pathlib import Path


def test_frozen_excel_real_offline_score(monkeypatch, tmp_path):
    from app.domain.documents import files

    # The development runner only mounts its own manifest and the common hash anchor.
    for relative in ("eval/manifest.json", "samples/development/manifest.json"):
        dest = tmp_path / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((Path("/app") / relative).read_bytes())
    monkeypatch.setattr(files, "FROZEN_ROOT", tmp_path)
    from eval.excel import evaluate_excel

    report = evaluate_excel(Path("/app/samples/development/manifest.json"))
    assert report["files"] == 4
    assert report["real_model_calls"] == report["ocr_calls"] == 0
    assert report["metrics"]["correct"] == report["metrics"]["denominator"]
    assert report["metrics"]["required_coverage"]["coverage"] == 1
    assert report["metrics"]["differences"]["hits"] == report["metrics"]["differences"]["denominator"]
    assert report["metrics"]["differences"]["false_positives"] == 0
    assert all(entry["cells"] for entry in report["evidence"])
