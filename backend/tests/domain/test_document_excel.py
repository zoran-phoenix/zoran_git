import re
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from tests.api.test_ownership import business_accounts as _accounts
from tests.domain.test_shipments import shipment_input

business_accounts = _accounts


@pytest.fixture(autouse=True)
def no_evaluation_manifests(monkeypatch):
    from app.domain.documents import files

    # Public uploads and evidence must not consult a frozen evaluation dataset.
    monkeypatch.delattr(files, "FROZEN_ROOT")


def workbook(kind="invoice", changes=None):
    from app.domain.documents.excel import template_bytes

    book = load_workbook(BytesIO(template_bytes(kind)))
    sheet = book["单证"]
    values = {"B2": "00001", "B3": "2026-12-11", "B4": "Sender", "B5": "Buyer",
              "A10": "A", "B10": "商品A", "C10": "pcs", "D10": "10"}
    if kind == "invoice":
        values.update(B6="USD", B7="DAP", B8="10.05", E10="1.005", F10="10.05")
    else:
        values.update(B6="1", B7="1.2", B8="1", E10="1", F10="10")
    sheet_values = values | (changes or {})
    for cell, value in sheet_values.items():
        sheet[cell] = value
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize("kind", ["invoice", "packing_list"])
def test_excel_evidence_without_model_or_ocr(tmp_path, monkeypatch, kind):
    from app.domain.budget import gateway
    from app.domain.documents.excel import parse_document_workbook

    def forbidden(*_args, **_kwargs):
        pytest.fail("Excel must not invoke a model")

    monkeypatch.setattr(gateway, "configured_key", forbidden)
    path = tmp_path / "document.xlsx"
    path.write_bytes(workbook(kind))
    parsed = parse_document_workbook(path, kind)
    quantity = parsed.details[0].fields["quantity"]
    assert quantity.evidence.cell == "D10"
    assert quantity.evidence.sheet == "单证"
    assert quantity.raw_value == quantity.normalized_value == "10"
    assert parsed.fields["document_number"].raw_value == "00001"
    if kind == "invoice":
        assert parsed.fields["total_amount"].raw_value == "10.05"
        assert parsed.details[0].fields["unit_price"].raw_value == "1.005"
        assert parsed.details[0].fields["line_amount"].raw_value == "10.05"
    assert parsed.origin == "automatic"
    assert not parsed.missing_required()


@pytest.mark.parametrize("mutation", ["formula", "marker", "marker_extra", "header", "extra", "numeric", "type"])
def test_reject_unsafe_or_unknown_layout(tmp_path, mutation):
    from app.domain.documents.excel import parse_document_workbook

    book = load_workbook(BytesIO(workbook()))
    if mutation == "marker":
        book["_template"]["A1"] = "unknown-v2"
    elif mutation == "marker_extra":
        book["_template"]["B1"] = "unexpected"
    else:
        cell, value = {"formula": ("E10", "=1+1"), "header": ("D9", "unknown"),
                       "extra": ("Z10", "unknown"), "numeric": ("D10", "NaN"),
                       "type": ("A1", "packing-list-v1")}[mutation]
        book["单证"][cell] = value
    path = tmp_path / "bad.xlsx"
    book.save(path)
    with pytest.raises(HTTPException) as error:
        parse_document_workbook(path, "invoice")
    assert error.value.status_code == 422


def test_missing_values_stay_missing(tmp_path):
    from app.domain.documents.excel import parse_document_workbook

    path = tmp_path / "missing.xlsx"
    path.write_bytes(workbook(changes={"D10": None}))
    parsed = parse_document_workbook(path, "invoice")
    assert "quantity" not in parsed.details[0].fields
    assert "details/row-10/quantity" in parsed.missing_required()


@pytest.mark.parametrize("part,payload,status", [
    ("xl/vbaProject.bin", b"macro", 422),
    ("extra.rels", b'<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>', 422),
    ("../escape.xml", b"<a/>", 422),
    ("extra.xml", b'<!DOCTYPE a [<!ENTITY x "bomb">]><a>&x;</a>', 422),
    ("xl/worksheets/sheet1.xml", b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1000000000"/></sheetData></worksheet>', 413),
    ("xl/worksheets/sheet1.xml", b'<worksheet><dimension ref="A1:A1"/><sheetData><row r="100001"><c r="A100001"/></row></sheetData></worksheet>', 413),
    ("xl/worksheets/sheet1.xml", b'<worksheet><dimension ref="A1:A1"/><sheetData><row r="10"><c r="AMK10"/></row></sheetData></worksheet>', 413),
    ("xl/worksheets/sheet1.xml", b'<worksheet><dimension ref="A1:A1"/><sheetData><row r="100000"><c r="ALL100000"/></row></sheetData></worksheet>', 413),
])
def test_excel_parser_uses_shared_security_before_reader(tmp_path, monkeypatch, part, payload, status):
    from app.domain.documents import excel
    from tests.api.test_files import replace_zip

    path = tmp_path / "unsafe.xlsx"
    path.write_bytes(replace_zip(workbook(), part, payload))
    monkeypatch.setattr(excel, "load_workbook", lambda *_a, **_k: pytest.fail("unsafe reader reached"))
    with pytest.raises(HTTPException) as error:
        excel.parse_document_workbook(path, "invoice")
    assert error.value.status_code == status


@pytest.mark.parametrize("shrunk_dimensions", [False, True])
def test_fixed_excel_upload_audit_revision_history(client, business_accounts, monkeypatch, tmp_path, shrunk_dimensions):
    from app.core.config import settings
    from app.domain.budget import gateway

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(gateway, "configured_key", lambda *a, **k: pytest.fail("model call"))
    headers = business_accounts[0][1]
    shipment = client.post("/api/v1/shipments/", headers=headers, json=shipment_input()).json()
    content = workbook(changes={"F10": "10.06"})
    if shrunk_dimensions:
        from tests.api.test_files import replace_zip

        with ZipFile(BytesIO(content)) as archive:
            sheets = {name: archive.read(name) for name in archive.namelist()
                      if name.startswith("xl/worksheets/") and name.endswith(".xml")}
        for name, xml in sheets.items():
            content = replace_zip(content, name, re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:A1"', xml))
    response = client.post(f"/api/v1/documents/excel/shipments/{shipment['id']}", headers=headers,
        data={"document_type": "invoice", "profile": "small_parcel"},
        files={"upload": ("invoice.xlsx", content)})
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["job"]["status"] == "succeeded"
    assert "ocr" not in doc["job"]["completed_stages"]
    url = f"/api/v1/audits/documents/{doc['id']}"
    history = client.get(url + "/revisions", headers=headers).json()
    assert len(history) == 1 and history[0]["origin"] == "automatic"
    assert history[0]["details"][0]["fields"]["quantity"]["evidence"]["cell"] == "D10"
    assert history[0]["details"][0]["fields"]["line_amount"]["evidence"]["cell"] == "F10"
    evidence = client.get(url + "/evidence", headers=headers)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["cells"]["单证!D10"] == "10"
    assert evidence.json()["cells"]["单证!F10"] == "10.06"
    assert evidence.json()["cells"]["_template!A1"] == "wm-document-invoice-v1"
    for _, other_headers in business_accounts[1:]:
        assert client.get(url + "/revisions", headers=other_headers).status_code == 404
        assert client.get(url + "/evidence", headers=other_headers).status_code == 404
    audit_url = f"/api/v1/audits/shipments/{shipment['id']}"
    audit = client.post(audit_url, headers=headers, json={"profile": "small_parcel"})
    assert audit.status_code == 200, audit.text
    findings = audit.json()["findings"]
    amount = [f for f in findings if f["status"] == "difference" and f["rule"] == "invoice.arithmetic"]
    assert amount, findings
    assert "F10" in str(amount)
    patch = {"fields": history[0]["fields"], "details": history[0]["details"]}
    patch["details"][0]["fields"]["line_amount"]["raw_value"] = "10.05"
    saved = client.post(url + "/revisions", headers=headers, json={"expected_version": 1, "patch": patch})
    assert saved.status_code == 200, saved.text
    assert saved.json()["document_version"] == 2
    assert saved.json()["details"][0]["fields"]["line_amount"]["evidence"] == {"kind": "cell", "sheet": "单证", "cell": "F10"}
    reports = client.get(audit_url, headers=headers).json()
    assert not reports[0]["is_current"]
    history = client.get(url + "/revisions", headers=headers).json()
    assert len(history) == 2
    assert history[0]["details"][0]["fields"]["line_amount"]["raw_value"] == "10.06"
    evidence = client.get(url + "/evidence", headers=headers)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["cells"]["单证!F10"] == "10.06"
