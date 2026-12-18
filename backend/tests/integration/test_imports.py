from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException, UploadFile
from openpyxl import Workbook
from sqlmodel import Session, select

from app import crud
from app.core.db import engine
from app.domain.shipments.models import Shipment
from app.models import User, UserCreate


@pytest.fixture
def actor(db):
    user = crud.create_user(session=db, user_create=UserCreate(
        email=f"import-{uuid4()}@example.com", password=uuid4().hex))
    user.must_change_password = False
    db.add(user)
    db.commit()
    return user


def workbook_bytes(mutate=None):
    # Hand-authored fixed-layout data: two orders, each with one SKU in two boxes.
    workbook = Workbook()
    workbook.remove(workbook.active)
    sheets = [
        ("发货任务", ["订单号", "起运地址", "起运国家", "目的地址", "目的国家", "目的邮编", "发件人", "收件人", "期望天数", "货物类别", "币种", "贸易条款"]),
        ("包裹", ["订单号", "包裹号", "长cm", "宽cm", "高cm", "实重kg"]),
        ("商品装箱明细", ["订单号", "包裹号", "SKU", "中文品名", "英文品名", "商品总数", "单位", "单价USD", "装箱数"]),
    ]
    for name, headers in sheets:
        sheet = workbook.create_sheet(name)
        sheet.append(["wm-shipment-v1"])
        sheet.append(headers)
    for order in ["000123", "000124"]:
        workbook["发货任务"].append([order, "合成起运地址", "CN", "Synthetic destination", "US", "00123", "合成发件方", "Synthetic recipient", 10, "普通货", "USD", "DAP"])
        for box in ["01", "02"]:
            workbook["包裹"].append([order, box, "20", "15", "10", "1.25"])
            workbook["商品装箱明细"].append([order, box, "SKU-A", "合成商品", "Synthetic item", "10", "pcs", "1.005", "5"])
    if mutate:
        mutate(workbook)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def preview(session, actor, mutate=None):
    from app.domain.imports.service import preflight_import
    return preflight_import(session, actor, UploadFile(filename="orders.xlsx", file=BytesIO(workbook_bytes(mutate))))


def confirm(session, actor, preflight_id):
    from app.domain.imports.service import confirm_import
    return confirm_import(session, actor, preflight_id)


def owned(session, actor):
    return session.exec(select(Shipment).where(Shipment.owner_id == actor.id)).all()


def test_atomic_idempotent_confirmation(db, actor):
    result = preview(db, actor)
    assert result.errors == []
    assert result.order_count == 2
    assert owned(db, actor) == []
    first = confirm(db, actor, result.id)
    assert len(first.shipment_ids) == 2
    assert confirm(db, actor, result.id) == first
    shipments = owned(db, actor)
    assert {s.order_reference for s in shipments} == {"000123", "000124"}
    from app.domain.shipments.service import get_shipment
    shipment = get_shipment(db, actor, first.shipment_ids[0])
    assert len(shipment.packages) == 2
    assert str(shipment.total_amount) == "10.05"


@pytest.mark.parametrize("sheet,cell,value,field", [
    ("发货任务", "A4", "000123", "订单号"),
    ("发货任务", "A3", 123, "订单号"),
    ("发货任务", "B3", None, "起运地址"),
    ("发货任务", "I3", True, "期望天数"),
    ("发货任务", "I3", "1.5", "期望天数"),
    ("发货任务", "K3", "CNY", "币种"),
    ("包裹", "A3", "missing", "订单号"),
    ("包裹", "B4", "01", "包裹号"),
    ("包裹", "C3", "NaN", "长cm"),
    ("包裹", "D3", "Infinity", "宽cm"),
    ("包裹", "E3", "-1", "高cm"),
    ("包裹", "F3", "0", "实重kg"),
    ("包裹", "F3", "0.000000001", "实重kg"),
    ("包裹", "F3", True, "实重kg"),
    ("商品装箱明细", "B3", "missing", "包裹号"),
    ("商品装箱明细", "D4", "不同品名", "中文品名"),
    ("商品装箱明细", "E4", "Different", "英文品名"),
    ("商品装箱明细", "F4", "11", "商品总数"),
    ("商品装箱明细", "G4", "carton", "单位"),
    ("商品装箱明细", "H4", "2", "单价USD"),
    ("商品装箱明细", "I3", "4", "装箱数"),
    ("商品装箱明细", "B4", "01", "SKU"),
])
def test_invalid_row_creates_nothing(db, actor, sheet, cell, value, field):
    result = preview(db, actor, lambda w: setattr(w[sheet][cell], "value", value))
    assert any(e.sheet == sheet and e.field == field and e.row >= 3 for e in result.errors)
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 422
    assert owned(db, actor) == []


def test_concurrent_same_preflight_creates_one_batch(db, actor):
    result = preview(db, actor)
    actor_id = actor.id
    db.rollback()
    barrier = Barrier(2)
    def run():
        with Session(engine) as session:
            current = session.get(User, actor_id)
            barrier.wait(timeout=10)
            return confirm(session, current, result.id)
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(run) for _ in range(2)]
        results = [f.result(timeout=20) for f in futures]
    assert results[0] == results[1]
    assert len(owned(db, actor)) == 2


def test_concurrent_different_preflights_conflict_without_partial_batch(db, actor):
    previews = [preview(db, actor), preview(db, actor)]
    actor_id = actor.id
    db.rollback()
    barrier = Barrier(2)
    def run(preflight):
        with Session(engine) as session:
            current = session.get(User, actor_id)
            barrier.wait(timeout=10)
            try:
                return confirm(session, current, preflight.id)
            except HTTPException as error:
                return error.status_code
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(run, p) for p in previews]
        results = [f.result(timeout=20) for f in futures]
    assert sum(r == 409 for r in results) == 1
    assert len(owned(db, actor)) == 2


def test_source_and_snapshot_tampering_conflict(db, actor):
    from app.domain.imports.models import ImportPreflight
    result = preview(db, actor)
    record = db.get(ImportPreflight, result.id)
    Path(record.storage_path).write_bytes(b"replaced")
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 409
    second = preview(db, actor)
    record = db.get(ImportPreflight, second.id)
    record.snapshot = {**record.snapshot, "shipments": []}
    db.add(record)
    db.commit()
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, second.id)
    assert error.value.status_code == 409
    assert owned(db, actor) == []


def test_actor_revalidated_and_foreign_admin_has_no_bypass(db, actor):
    result = preview(db, actor)
    admin = crud.create_user(session=db, user_create=UserCreate(email=f"admin-{uuid4()}@example.com", password=uuid4().hex, is_superuser=True))
    admin.must_change_password = False
    db.add(admin)
    db.commit()
    with pytest.raises(HTTPException) as error:
        confirm(db, admin, result.id)
    assert error.value.status_code == 404
    actor.must_change_password = True
    db.add(actor)
    db.commit()
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 403
    actor.must_change_password = False
    actor.is_active = False
    db.add(actor)
    db.commit()
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 401
    assert owned(db, actor) == []


@pytest.mark.parametrize("mutate,sheet,row,field", [
    (lambda w: setattr(w["包裹"]["C3"], "value", "=10+10"), "包裹", 3, "长cm"),
    (lambda w: setattr(w["发货任务"]["A1"], "value", "wrong-version"), "发货任务", 1, "模板版本"),
    (lambda w: setattr(w["包裹"]["C2"], "value", "unsupported"), "包裹", 2, "列名"),
    (lambda w: w.create_sheet("extra"), "工作簿", 1, "工作表"),
])
def test_unsupported_layout_and_formula_are_located(db, actor, mutate, sheet, row, field):
    result = preview(db, actor, mutate)
    assert any((e.sheet, e.row, e.field) == (sheet, row, field) for e in result.errors)
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 422
    assert owned(db, actor) == []


def test_existing_order_in_later_row_does_not_create_first(db, actor):
    result = preview(db, actor)
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment
    from tests.domain.test_shipments import shipment_input
    data = shipment_input()
    data["order_reference"] = "000124"
    create_shipment(db, actor, ShipmentInput(**data))
    with pytest.raises(HTTPException) as error:
        confirm(db, actor, result.id)
    assert error.value.status_code == 409
    assert [s.order_reference for s in owned(db, actor)] == ["000124"]
    other = preview(db, actor)
    assert any(e.field == "订单号" and e.row == 4 for e in other.errors)


def test_failure_during_second_creation_rolls_back_batch(db, actor, monkeypatch):
    from app.domain.imports import service
    real_create = service.create_shipment
    result = preview(db, actor)
    def fail_second(session, user, data, **kwargs):
        if data.order_reference == "000124":
            raise RuntimeError("injected boundary failure")
        return real_create(session, user, data, **kwargs)
    monkeypatch.setattr(service, "create_shipment", fail_second)
    actor_id = actor.id
    db.rollback()
    with pytest.raises(RuntimeError), Session(engine) as session:
        confirm(session, session.get(User, actor_id), result.id)
    assert owned(db, actor) == []


def test_api_boundaries_and_server_id_only(client, db, actor):
    from datetime import timedelta

    from app.core.security import create_access_token
    token = create_access_token(actor.id, expires_delta=timedelta(minutes=5), credential_version=actor.credential_version)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/imports/template").status_code == 401
    template = client.get("/api/v1/imports/template", headers=headers)
    assert template.status_code == 200
    assert template.headers["content-disposition"].endswith('shipment-v1.xlsx"')
    response = client.post("/api/v1/imports/preflight", headers=headers, files={"file": ("orders.xlsx", workbook_bytes())})
    assert response.status_code == 200
    preflight = response.json()
    assert preflight["errors"] == []
    assert client.post("/api/v1/imports/confirm", headers=headers, json={"preflight_id": preflight["id"], "snapshot": {}}).status_code == 422
    assert client.post("/api/v1/imports/confirm", headers=headers, json={"preflight_id": str(uuid4())}).status_code == 404
    assert client.post("/api/v1/imports/confirm", headers=headers, json={"preflight_id": "invalid"}).status_code == 422
    response = client.post("/api/v1/imports/confirm", headers=headers, json={"preflight_id": preflight["id"]})
    assert response.status_code == 200
    assert len(response.json()["shipment_ids"]) == 2
    assert client.post("/api/v1/imports/confirm", headers=headers, json={"preflight_id": preflight["id"]}).json() == response.json()
    assert client.post("/api/v1/imports/preflight", headers=headers, files={"file": ("bad.xls", b"bad")}).status_code == 422
    oversized = client.post("/api/v1/imports/preflight", headers=headers, files={"file": ("big.xlsx", b"x" * (20 * 1024 * 1024 + 1))})
    assert oversized.status_code == 413
    actor.must_change_password = True
    db.add(actor)
    db.commit()
    assert client.get("/api/v1/imports/template", headers=headers).status_code == 403


def test_same_reference_allowed_for_different_owner(db, actor):
    preflight = preview(db, actor)
    first = confirm(db, actor, preflight.id)
    other = crud.create_user(session=db, user_create=UserCreate(email=f"other-{uuid4()}@example.com", password=uuid4().hex))
    other.must_change_password = False
    db.add(other)
    db.commit()
    with pytest.raises(HTTPException) as error:
        confirm(db, other, preflight.id)
    assert error.value.status_code == 404
    second = confirm(db, other, preview(db, other).id)
    assert set(first.shipment_ids).isdisjoint(second.shipment_ids)
    assert len(owned(db, other)) == 2


@pytest.mark.parametrize("payload", [
    b'<row r="1000000000"/>',
    b'<row r="3"><c r="A1000000000"/></row>',
    b'<row r="3"><c r="ZZZZ3"/></row>',
    b'<row r="100000"><c r="ALL100000"/></row>',
])
def test_sparse_far_row_rejected_before_openpyxl_iteration(db, actor, monkeypatch, payload):
    from app.domain.imports import parser
    from app.domain.imports.service import preflight_import
    from tests.api.test_files import replace_zip

    def forbidden(*_args, **_kwargs):
        pytest.fail("unsafe workbook reached openpyxl")
    monkeypatch.setattr(parser, "load_workbook", forbidden)
    content = replace_zip(workbook_bytes(), "xl/worksheets/sheet2.xml",
        b'<worksheet><sheetData>' + payload + b'</sheetData></worksheet>')
    with pytest.raises(HTTPException) as exc:
        preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(content)))
    assert exc.value.status_code == 413
    assert owned(db, actor) == []


@pytest.mark.parametrize("kind,value", [("n", "oops"), ("n", "1e999999999x"), ("b", "oops"), ("d", "oops")])
def test_malformed_cell_encoding_is_located(db, actor, kind, value):
    from zipfile import ZipFile

    from app.domain.imports.service import preflight_import
    from tests.api.test_files import replace_zip

    content = workbook_bytes()
    with ZipFile(BytesIO(content)) as archive:
        xml = archive.read("xl/worksheets/sheet2.xml")
    xml = xml.replace(b'<c r="C3" t="inlineStr"><is><t>20</t></is></c>',
        f'<c r="C3" t="{kind}"><v>{value}</v></c>'.encode())
    result = preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(
        replace_zip(content, "xl/worksheets/sheet2.xml", xml))))
    assert [(e.sheet, e.row, e.field) for e in result.errors] == [("包裹", 3, "长cm")]
    with pytest.raises(HTTPException):
        confirm(db, actor, result.id)
    assert owned(db, actor) == []


def test_unpacked_package_error_points_to_source_row(db, actor):
    result = preview(db, actor, lambda w: w["包裹"].append(["000123", "03", "20", "15", "10", "1"]))
    assert [(e.sheet, e.row, e.field) for e in result.errors] == [("包裹", 7, "包裹号")]


def moved_package_sheet(payload=None, *, relative=False, reverse=False):
    from zipfile import ZIP_DEFLATED, ZipFile

    output = BytesIO()
    with ZipFile(BytesIO(workbook_bytes())) as source, ZipFile(output, "w", ZIP_DEFLATED) as target:
        for name in sorted(source.namelist(), reverse=reverse):
            data = source.read(name)
            if name == "xl/worksheets/sheet2.xml":
                name = "xl/custom-sheet.xml"
                if payload == "far":
                    data = data.replace(b"</sheetData>", b'<row r="1000000000"/></sheetData>')
                elif payload == "numeric":
                    data = data.replace(b'<c r="C3" t="inlineStr"><is><t>20</t></is></c>',
                        b'<c r="C3" t="n"><v>oops</v></c>')
            elif name == "[Content_Types].xml":
                data = data.replace(b"/xl/worksheets/sheet2.xml", b"/xl/custom-sheet.xml")
            elif name == "xl/_rels/workbook.xml.rels":
                data = data.replace(b"/xl/worksheets/sheet2.xml",
                    b"custom-sheet.xml" if relative else b"/xl/custom-sheet.xml")
            target.writestr(name, data)
    return output.getvalue()


@pytest.mark.parametrize("payload", ["far", "numeric"])
def test_alternate_workbook_rejected_before_openpyxl(db, actor, monkeypatch, payload):
    from zipfile import ZipFile

    from openpyxl import load_workbook

    from app.domain.imports import parser
    from app.domain.imports.service import preflight_import
    from tests.api.test_files import replace_zip

    content = workbook_bytes()
    with ZipFile(BytesIO(content)) as archive:
        workbook = archive.read("xl/workbook.xml")
        rels = archive.read("xl/_rels/workbook.xml.rels").replace(
            b"/xl/worksheets/sheet2.xml", b"/xl/evil.xml")
        types = archive.read("[Content_Types].xml").replace(b"</Types>", b"")
        declaration = (b'<Override PartName="/xl/alternate.xml" ContentType="application/vnd.'
            b'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>')
        types = types.replace(b"><", b">" + declaration + b"<", 1) + b"</Types>"
        types = types.replace(b"</Types>", b'<Override PartName="/xl/evil.xml" ContentType="application/vnd.'
            b'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        evil = archive.read("xl/worksheets/sheet2.xml")
    if payload == "far":
        evil = evil.replace(b'</sheetData>', b'<row r="1000000000"/></sheetData>')
    else:
        evil = evil.replace(b'<c r="C3" t="inlineStr"><is><t>20</t></is></c>',
            b'<c r="C3" t="n"><v>oops</v></c>')
    for name, data in [("[Content_Types].xml", types), ("xl/alternate.xml", workbook),
        ("xl/_rels/alternate.xml.rels", rels), ("xl/evil.xml", evil)]:
        content = replace_zip(content, name, data)

    # Characterize the actual consumer without iterating the dangerous worksheet.
    workbook = load_workbook(BytesIO(content), read_only=True, keep_links=False)
    try:
        assert workbook.sheetnames == ["发货任务", "包裹", "商品装箱明细"]
        assert workbook["包裹"]._worksheet_path == "xl/evil.xml"
    finally:
        workbook.close()

    def forbidden(*_args, **_kwargs):
        pytest.fail("ambiguous workbook reached openpyxl")
    monkeypatch.setattr(parser, "load_workbook", forbidden)
    result = preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(content)))
    assert result.order_count == 0
    assert [(e.sheet, e.field) for e in result.errors] == [("工作簿", "文件")]
    with pytest.raises(HTTPException) as exc:
        confirm(db, actor, result.id)
    assert exc.value.status_code == 422
    assert owned(db, actor) == []


def test_moved_sheet_far_row_rejected_before_openpyxl(db, actor, monkeypatch):
    from app.domain.imports import parser
    from app.domain.imports.service import preflight_import

    def forbidden(*_args, **_kwargs):
        pytest.fail("unsafe moved worksheet reached openpyxl")
    monkeypatch.setattr(parser, "load_workbook", forbidden)
    with pytest.raises(HTTPException) as exc:
        preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(moved_package_sheet("far"))))
    assert exc.value.status_code == 413
    assert owned(db, actor) == []


def test_moved_sheet_numeric_error_is_located(db, actor):
    from app.domain.imports.service import preflight_import

    result = preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(moved_package_sheet("numeric"))))
    assert [(e.sheet, e.row, e.field) for e in result.errors] == [("包裹", 3, "长cm")]
    with pytest.raises(HTTPException):
        confirm(db, actor, result.id)
    assert owned(db, actor) == []


@pytest.mark.parametrize("relative", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_moved_sheet_valid_import(db, actor, relative, reverse):
    from app.domain.imports.service import preflight_import

    result = preflight_import(db, actor, UploadFile(filename="orders.xlsx", file=BytesIO(
        moved_package_sheet(relative=relative, reverse=reverse))))
    assert result.errors == []
    assert len(confirm(db, actor, result.id).shipment_ids) == 2


@pytest.mark.parametrize("mutation", [
    "dot", "parent", "double_slash", "backslash", "encoded", "query", "fragment", "scheme",
    "external", "duplicate_id", "duplicate_target", "wrong_relation", "missing_relation",
    "wrong_content_type", "missing_content_type", "duplicate_content_type", "missing_part", "zip_alias",
])
def test_moved_sheet_ambiguous_relationship_rejected(tmp_path, monkeypatch, mutation):
    import re
    from zipfile import ZipFile

    from app.domain.documents.files import validate_file
    from app.domain.imports import parser
    from tests.api.test_files import replace_zip

    def forbidden(*_args, **_kwargs):
        pytest.fail("invalid relationship reached openpyxl")
    monkeypatch.setattr(parser, "load_workbook", forbidden)
    content = moved_package_sheet()
    with ZipFile(BytesIO(content)) as archive:
        rels = archive.read("xl/_rels/workbook.xml.rels")
        types = archive.read("[Content_Types].xml")
    paths = {"dot": b"./custom-sheet.xml", "parent": b"../xl/custom-sheet.xml",
        "double_slash": b"/xl//custom-sheet.xml", "backslash": b"xl\\custom-sheet.xml",
        "encoded": b"/xl/%63ustom-sheet.xml", "query": b"/xl/custom-sheet.xml?a=1",
        "fragment": b"/xl/custom-sheet.xml#x", "scheme": b"file:/xl/custom-sheet.xml",
        "missing_part": b"/xl/missing.xml"}
    if mutation in paths:
        rels = rels.replace(b"/xl/custom-sheet.xml", paths[mutation])
    elif mutation == "external":
        rels = rels.replace(b'Target="/xl/custom-sheet.xml"', b'TargetMode="External" Target="/xl/custom-sheet.xml"')
    elif mutation == "duplicate_id":
        rels = rels.replace(b"</Relationships>",
            b'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
    elif mutation == "duplicate_target":
        rels = rels.replace(b"/xl/worksheets/sheet1.xml", b"/xl/custom-sheet.xml")
    elif mutation in {"wrong_relation", "missing_relation"}:
        rels = rels.replace(b'Id="rId2"', b'Id="unused"') if mutation == "missing_relation" else rels.replace(
            b'relationships/worksheet" Target="/xl/custom-sheet.xml"',
            b'relationships/styles" Target="/xl/custom-sheet.xml"')
    elif mutation == "zip_alias":
        content = replace_zip(content, "xl/./custom-sheet.xml", b"<worksheet/>")
    else:
        declaration = re.search(rb'<Override PartName="/xl/custom-sheet.xml"[^>]*/>', types)[0]
        replacement = {"wrong_content_type": declaration.replace(b"worksheet+xml", b"styles+xml"),
            "missing_content_type": b"", "duplicate_content_type": declaration * 2}[mutation]
        types = types.replace(declaration, replacement)
    content = replace_zip(content, "xl/_rels/workbook.xml.rels", rels)
    content = replace_zip(content, "[Content_Types].xml", types)
    path = tmp_path / "invalid.xlsx"
    path.write_bytes(content)
    with pytest.raises(HTTPException) as exc:
        validate_file(path, ".xlsx", "shipment")
    assert exc.value.status_code == 422


def test_moved_sheet_numeric_error_does_not_skip_later_dtd(tmp_path):
    from app.domain.documents.files import validate_file
    from tests.api.test_files import replace_zip

    path = tmp_path / "unsafe.xlsx"
    path.write_bytes(replace_zip(moved_package_sheet("numeric"), "zzz.xml",
        b'<!DOCTYPE a [<!ENTITY x "unsafe">]><a>&x;</a>'))
    with pytest.raises(HTTPException) as exc:
        validate_file(path, ".xlsx", "shipment")
    assert type(exc.value) is HTTPException
    assert exc.value.status_code == 422


def test_moved_sheet_uses_shared_expansion_budget(tmp_path, monkeypatch):
    from app.domain.documents import files

    # Each individual sheet fits; their combined declared cell area does not.
    monkeypatch.setattr(files, "MAX_EXPANDED_CELLS", 80)
    path = tmp_path / "budget.xlsx"
    path.write_bytes(moved_package_sheet())
    with pytest.raises(HTTPException) as exc:
        files.validate_file(path, ".xlsx", "shipment")
    assert exc.value.status_code == 413
    assert "展开" in exc.value.detail


def test_reasonable_blank_rows_and_template_formatting_are_allowed(db, actor):
    def mutate(w):
        w["包裹"].insert_rows(3, 6000)
        w["包裹"]["A10000"].number_format = "@"
    assert preview(db, actor, mutate).errors == []


def test_programming_error_is_not_converted_to_preview(db, actor, monkeypatch):
    from app.domain.imports import service

    def broken(_path):
        raise RuntimeError("programming error")
    monkeypatch.setattr(service, "parse_workbook", broken)
    with pytest.raises(RuntimeError, match="programming error"):
        preview(db, actor)


@pytest.mark.parametrize("group,index,key,value,sheet,row,field", [
    ("packages", 1, "actual_weight_kg", "0", "包裹", 4, "实重kg"),
    ("items", 0, "unit_price", "0", "商品装箱明细", 3, "单价USD"),
    ("allocations", 1, "quantity", "0", "商品装箱明细", 4, "装箱数"),
    ("allocations", 1, "item_id", None, "商品装箱明细", 4, "SKU"),
    ("allocations", 1, "package_id", None, "商品装箱明细", 4, "包裹号"),
])
def test_final_validation_preserves_nested_source(db, actor, monkeypatch, group, index, key, value, sheet, row, field):
    from app.domain.imports import parser

    real_validate = parser.ShipmentInput.model_validate
    def validate(order):
        # Exercise real ShipmentInput errors at the final parser boundary.
        order[group][index][key] = uuid4() if value is None else value
        return real_validate(order)
    monkeypatch.setattr(parser.ShipmentInput, "model_validate", validate)
    result = preview(db, actor)
    assert any((e.sheet, e.row, e.field) == (sheet, row, field) for e in result.errors)
    assert all(e.sheet != "发货任务" for e in result.errors)
    assert owned(db, actor) == []
