from io import BytesIO

import pytest

from tests.api.test_ownership import business_accounts as _accounts
from tests.domain.test_shipments import shipment_input

business_accounts = _accounts


@pytest.mark.parametrize("mutation", ["changed", "formula", "macro", "external", "zip", "type", "manifest", "version", "unlisted"])
def test_frozen_layout_upload_does_not_bypass_safety(client, db, business_accounts, monkeypatch, tmp_path, mutation):
    import json
    from pathlib import Path

    from sqlmodel import select

    from app.core.config import settings
    from app.domain.documents import files
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job

    root = Path("/app")
    content = (root / "samples/development/files/DEV-25-invoice-A.xlsx").read_bytes()
    kind = "invoice"
    if mutation == "changed":
        content += b"changed"
    elif mutation == "formula":
        content = replace_zip(content, "extra.xml", b"<c><f>1+1</f></c>")
    elif mutation == "macro":
        content = replace_zip(content, "xl/vbaProject.bin", b"macro")
    elif mutation == "external":
        content = replace_zip(content, "extra.rels", b'<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>')
    elif mutation == "zip":
        content = replace_zip(content, "../escape.xml", b"<a/>")
    elif mutation == "type":
        kind = "packing_list"
    elif mutation == "unlisted":
        content = (root / "samples/acceptance/files/ACC-25-invoice-A.xlsx").read_bytes() + b"unlisted"
    else:
        manifest_root = tmp_path / "server"
        (manifest_root / "samples/development").mkdir(parents=True)
        (manifest_root / "eval").mkdir()
        manifest = json.loads((root / "samples/development/manifest.json").read_text())
        manifest["version"] = 999 if mutation == "version" else 2
        manifest["files"][0]["layout"] = "changed"
        data = json.dumps(manifest).encode()
        (manifest_root / "samples/development/manifest.json").write_bytes(data)
        anchor = json.loads((root / "eval/manifest.json").read_text())
        if mutation == "version":
            import hashlib
            anchor["sets"]["development"]["manifest_sha256"] = hashlib.sha256(data).hexdigest()
        (manifest_root / "eval/manifest.json").write_text(json.dumps(anchor))
        monkeypatch.setattr(files, "FROZEN_ROOT", manifest_root)
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_dir))
    before_documents = set(db.exec(select(Document.id)).all())
    before_jobs = set(db.exec(select(Job.id)).all())
    shipment = client.post("/api/v1/shipments/", headers=business_accounts[0][1], json=shipment_input()).json()
    result = client.post(f"/api/v1/documents/shipments/{shipment['id']}", headers=business_accounts[0][1],
        data={"document_type": kind, "profile": "four_documents"}, files={"upload": ("frozen.xlsx", content)})
    assert result.status_code == 422, result.text
    assert set(db.exec(select(Document.id)).all()) == before_documents
    assert set(db.exec(select(Job.id)).all()) == before_jobs
    assert list(upload_dir.iterdir()) == []


def pdf(pages=1, encrypted=False):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt("private")
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def xlsx(rows=1, formula=False, marker=True):
    from openpyxl import Workbook

    wb = Workbook()
    sheet = wb.active
    sheet.append(["SKU", "quantity"])
    for _ in range(rows):
        sheet.append(["A", "=1+1" if formula else 1])
    if marker:
        wb.create_sheet("_template")["A1"] = "wm-document-invoice-v1"
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()


def replace_zip(content, name, data):
    from zipfile import ZIP_DEFLATED, ZipFile

    stream = BytesIO()
    with (
        ZipFile(BytesIO(content)) as source,
        ZipFile(stream, "w", ZIP_DEFLATED) as target,
    ):
        for entry in source.infolist():
            target.writestr(
                entry.filename, data if entry.filename == name else source.read(entry)
            )
        if name not in source.namelist():
            target.writestr(name, data)
    return stream.getvalue()


@pytest.mark.parametrize(
    "declaration",
    [
        "<Types/>",
        '<Types xmlns="{ns}"/>',
        '<Types xmlns="{ns}"><Default Extension="xml" ContentType="{kind}"/></Types>',
        '<Types xmlns="wrong"><Override PartName="/xl/workbook.xml" ContentType="{kind}"/></Types>',
        '<Types xmlns="{ns}"><Override xmlns="" PartName="/xl/workbook.xml" ContentType="{kind}"/></Types>',
        '<Types xmlns="{ns}"><Override PartName="/xl/workbook.xml" ContentType="application/xml"/></Types>',
        '<Types xmlns="{ns}"><Override PartName="/xl/other.xml" ContentType="{kind}"/></Types>',
        '<Types xmlns="{ns}"><Override PartName="xl/workbook.xml" ContentType="{kind}"/></Types>',
        '<Types xmlns="{ns}"><Override PartName="/xl/workbook.xml" ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/></Types>',
        '<Types xmlns="{ns}"><wrapper><Override PartName="/xl/workbook.xml" ContentType="{kind}"/></wrapper></Types>',
        '<Other xmlns="{ns}"><Override PartName="/xl/workbook.xml" ContentType="{kind}"/></Other>',
    ],
)
def test_invalid_workbook_content_types_have_no_side_effects(
    client, db, business_accounts, monkeypatch, tmp_path, declaration
):
    from sqlalchemy import event
    from sqlmodel import select

    from app.core.config import settings
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job

    before_documents = set(db.exec(select(Document.id)).all())
    before_jobs = set(db.exec(select(Job.id)).all())
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))

    created = []

    def record_creation(target, _args, _kwargs):
        created.append(type(target))

    payload = declaration.format(
        ns="http://schemas.openxmlformats.org/package/2006/content-types",
        kind="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
    ).encode()
    event.listen(Document, "init", record_creation)
    event.listen(Job, "init", record_creation)
    try:
        response = upload_content(
            client,
            business_accounts[0][1],
            "invalid.xlsx",
            replace_zip(xlsx(), "[Content_Types].xml", payload),
        )
    finally:
        event.remove(Document, "init", record_creation)
        event.remove(Job, "init", record_creation)
    assert response.status_code == 422, response.text
    assert created == []
    assert set(db.exec(select(Document.id)).all()) == before_documents
    assert set(db.exec(select(Job.id)).all()) == before_jobs
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", [
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml",
    "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    "application/vnd.ms-excel.template.macroEnabled.main+xml",
])
@pytest.mark.parametrize("mapping", [
    "extra_override", "duplicate_standard", "replacement", "default", "default_xml", "foreign_override"
])
def test_ambiguous_main_workbook_content_types_rejected(tmp_path, kind, mapping):
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    from fastapi import HTTPException

    from app.domain.documents.files import check_xlsx_archive

    content = xlsx()
    ns = "{http://schemas.openxmlformats.org/package/2006/content-types}"
    with ZipFile(BytesIO(content)) as archive:
        types = ET.fromstring(archive.read("[Content_Types].xml"))
    if mapping == "replacement":
        for declaration in types:
            if declaration.get("PartName") == "/xl/workbook.xml":
                declaration.set("ContentType", kind)
                declaration.set("PartName", "/xl/alternate.xml")
    elif mapping in {"extra_override", "duplicate_standard", "foreign_override"}:
        # Keep the valid standard declaration: any second main part is forbidden.
        tag = "{urn:foreign}Override" if mapping == "foreign_override" else ns + "Override"
        part = "/xl/workbook.xml" if mapping == "duplicate_standard" else "/xl/alternate.xml"
        ET.SubElement(types, tag, PartName=part, ContentType=kind)
    else:
        extension = "xml" if mapping == "default_xml" else "alternate"
        ET.SubElement(types, ns + "Default", Extension=extension, ContentType=kind)
    path = tmp_path / "ambiguous.xlsx"
    path.write_bytes(replace_zip(content, "[Content_Types].xml", ET.tostring(types)))
    with pytest.raises(HTTPException) as exc:
        check_xlsx_archive(path, "invoice")
    assert exc.value.status_code == 422


def upload_content(client, headers, name, content):
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    return client.post(
        f"/api/v1/documents/shipments/{shipment['id']}",
        headers=headers,
        data={"document_type": "invoice", "profile": "small_parcel"},
        files={"upload": (name, content)},
    )


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("document_type", ["invoice", "packing_list"])
def test_workbook_content_types_with_namespace_prefix_and_zip_order(
    client, business_accounts, reverse, document_type
):
    from zipfile import ZIP_DEFLATED, ZipFile

    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["header"])
    wb.active.append(["data"])
    wb.create_sheet("_template")["A1"] = f"wm-document-{document_type}-v1"
    base = BytesIO()
    wb.save(base)
    with ZipFile(BytesIO(base.getvalue())) as archive:
        declaration = archive.read("[Content_Types].xml")
    declaration = declaration.replace(b"xmlns=", b"xmlns:ct=")
    for tag in (b"Types", b"Override", b"Default"):
        declaration = declaration.replace(b"<" + tag, b"<ct:" + tag)
        declaration = declaration.replace(b"</" + tag, b"</ct:" + tag)
    content = replace_zip(base.getvalue(), "[Content_Types].xml", declaration)
    stream = BytesIO()
    with (
        ZipFile(BytesIO(content)) as source,
        ZipFile(stream, "w", ZIP_DEFLATED) as target,
    ):
        for name in sorted(source.namelist(), reverse=reverse):
            target.writestr(name, source.read(name))
    headers = business_accounts[0][1]
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    response = client.post(
        f"/api/v1/documents/shipments/{shipment['id']}",
        headers=headers,
        data={"document_type": document_type, "profile": "small_parcel"},
        files={"upload": ("valid.xlsx", stream.getvalue())},
    )
    assert response.status_code == 202, response.text


def png():
    from PIL import Image

    stream = BytesIO()
    Image.new("RGB", (4, 4)).save(stream, format="PNG")
    return stream.getvalue()


def test_protected_upload_download(client, db, business_accounts):
    _, headers = business_accounts[0]
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    path = f"/api/v1/documents/shipments/{shipment['id']}"
    content = png()
    response = client.post(
        path,
        headers=headers,
        data={"document_type": "invoice", "profile": "small_parcel"},
        files={"upload": ("../../原件.png", content, "image/png")},
    )
    assert response.status_code == 202, response.text
    doc = response.json()
    assert doc["original_name"] == "../../原件.png"
    assert "storage_key" not in doc
    from uuid import UUID

    from app.domain.documents.models import Document

    stored = db.get(Document, UUID(doc["id"]))
    assert stored.storage_key != UUID(doc["id"]).hex
    assert doc["job"]["status"] == "pending"
    assert doc["job"]["completed_stages"] == []
    url = f"/api/v1/documents/{doc['id']}/original"
    assert client.get(url, headers=headers).content == content
    assert client.get(url).status_code == 401
    for _, other in business_accounts[1:]:
        assert client.get(url, headers=other).status_code == 404
        assert (
            client.get(f"/api/v1/jobs/{doc['job']['id']}", headers=other).status_code
            == 404
        )
        assert client.get(path, headers=other).status_code == 404


@pytest.mark.parametrize(
    "name,content",
    [
        ("fake.pdf", b"not pdf"),
        ("fake.png", b"PK\x03\x04bad"),
        ("fake.xlsx", b"%PDF-1.7"),
        ("bad.svg", b"<svg/>"),
    ],
)
def test_bad_formats(client, business_accounts, name, content):
    _, headers = business_accounts[0]
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    response = client.post(
        f"/api/v1/documents/shipments/{shipment['id']}",
        headers=headers,
        data={"document_type": "invoice", "profile": "small_parcel"},
        files={"upload": (name, content)},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "name,factory,status",
    [
        ("ok.pdf", lambda: pdf(20), 202),
        ("over.pdf", lambda: pdf(21), 413),
        ("encrypted.pdf", lambda: pdf(encrypted=True), 422),
        ("ok.xlsx", lambda: xlsx(5000), 202),
        ("over.xlsx", lambda: xlsx(5001), 413),
        ("formula.xlsx", lambda: xlsx(formula=True), 422),
        ("missing.xlsx", lambda: xlsx(marker=False), 422),
        ("wrong.jpg", png, 422),
        ("empty.pdf", bytes, 422),
        ("macro.xlsx", lambda: replace_zip(xlsx(), "xl/vbaProject.bin", b"macro"), 422),
        (
            "link.xlsx",
            lambda: replace_zip(
                xlsx(),
                "xl/_rels/workbook.xml.rels",
                b'<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>',
            ),
            422,
        ),
        (
            "bomb.xlsx",
            lambda: replace_zip(xlsx(), "bomb.xml", b" " * (50 * 1024 * 1024 + 1)),
            413,
        ),
        ("traversal.xlsx", lambda: replace_zip(xlsx(), "../escape.xml", b"<a/>"), 422),
        (
            "entity.xlsx",
            lambda: replace_zip(
                xlsx(), "bomb.xml", b'<!DOCTYPE a [<!ENTITY x "bomb">]><a>&x;</a>'
            ),
            422,
        ),
    ],
)
def test_real_formats_and_limits(client, business_accounts, name, factory, status):
    response = upload_content(client, business_accounts[0][1], name, factory())
    assert response.status_code == status, response.text


@pytest.mark.parametrize(
    "size,status", [(20 * 1024 * 1024, 202), (20 * 1024 * 1024 + 1, 413)]
)
def test_exact_file_size(client, business_accounts, size, status):
    data = pdf()
    data += b" " * (size - len(data))
    assert (
        upload_content(client, business_accounts[0][1], "size.pdf", data).status_code
        == status
    )


@pytest.mark.parametrize("width,height,status", [(5000, 5000, 202), (4901, 5101, 413)])
def test_exact_pixels(client, business_accounts, width, height, status):
    from PIL import Image

    assert width * height == (25_000_000 if status == 202 else 25_000_001)
    stream = BytesIO()
    Image.new("1", (width, height)).save(stream, format="PNG")
    assert (
        upload_content(
            client, business_accounts[0][1], "pixels.png", stream.getvalue()
        ).status_code
        == status
    )


def test_atomic_cleanup_and_no_source_delete(
    client, db, business_accounts, monkeypatch, tmp_path
):
    from uuid import UUID

    from fastapi import UploadFile
    from sqlalchemy.exc import SQLAlchemyError

    from app.core.config import settings
    from app.domain.documents.files import store_document

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    user, headers = business_accounts[0]
    source = tmp_path / "user-original.png"
    source.write_bytes(png())
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()

    def fail():
        raise SQLAlchemyError("injected transaction failure")

    monkeypatch.setattr(db, "commit", fail)
    with source.open("rb") as stream:
        with pytest.raises(SQLAlchemyError):
            store_document(
                db,
                user,
                UUID(shipment["id"]),
                UploadFile(file=stream, filename="source.png"),
                "invoice",
            )
    assert source.read_bytes() == png()
    assert list(tmp_path.iterdir()) == [source]


def test_no_url_and_unsupported_scenario(client, business_accounts):
    _, headers = business_accounts[0]
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    url = f"/api/v1/documents/shipments/{shipment['id']}"
    assert (
        client.post(
            url, headers=headers, json={"url": "http://localhost/private"}
        ).status_code
        == 422
    )
    response = client.post(
        url,
        headers=headers,
        data={"document_type": "bill_of_lading", "profile": "small_parcel"},
        files={"upload": ("source.png", png())},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("size,status", [(52_428_800, 202), (52_428_801, 413)])
def test_exact_zip_unpacked_total(client, business_accounts, size, status):
    from zipfile import ZipFile

    base = xlsx()
    with ZipFile(BytesIO(base)) as archive:
        total = sum(i.file_size for i in archive.infolist())
    data = replace_zip(base, "padding.bin", b" " * (size - total))
    with ZipFile(BytesIO(data)) as archive:
        assert sum(i.file_size for i in archive.infolist()) == size
    response = upload_content(client, business_accounts[0][1], "boundary.xlsx", data)
    assert response.status_code == status, response.text


def test_multisheet_rows(client, business_accounts):
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(xlsx(2500)))
    sheet = wb.create_sheet("second")
    sheet.append(["header"])
    for _ in range(2501):
        sheet.append([1])
    stream = BytesIO()
    wb.save(stream)
    assert (
        upload_content(
            client, business_accounts[0][1], "total.xlsx", stream.getvalue()
        ).status_code
        == 413
    )


def test_valid_jpeg_truncated_image_and_unknown_template(client, business_accounts):
    from PIL import Image

    stream = BytesIO()
    Image.new("RGB", (8, 8)).save(stream, format="JPEG")
    data = stream.getvalue()
    assert (
        upload_content(client, business_accounts[0][1], "ok.jpeg", data).status_code
        == 202
    )
    assert (
        upload_content(
            client, business_accounts[0][1], "broken.jpg", data[:40]
        ).status_code
        == 422
    )
    data = replace_zip(
        xlsx(),
        "xl/worksheets/sheet2.xml",
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>unknown-v2</t></is></c></row></sheetData></worksheet>',
    )
    assert (
        upload_content(
            client, business_accounts[0][1], "unknown.xlsx", data
        ).status_code
        == 422
    )


def test_identity_rechecked_after_file_validation(
    client, db, business_accounts, monkeypatch, tmp_path
):
    from uuid import UUID

    from fastapi import HTTPException, UploadFile
    from sqlmodel import Session

    from app.core.config import settings
    from app.core.db import engine
    from app.domain.documents import files
    from app.models import User

    user, headers = business_accounts[0]
    shipment = client.post(
        "/api/v1/shipments/", headers=headers, json=shipment_input()
    ).json()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    validate = files.validate_file

    def reset_during_validation(*args):
        result = validate(*args)
        with Session(engine) as other:
            account = other.get(User, user.id)
            account.credential_version += 1
            other.add(account)
            other.commit()
        return result

    monkeypatch.setattr(files, "validate_file", reset_during_validation)
    with pytest.raises(HTTPException) as error:
        files.store_document(
            db,
            user,
            UUID(shipment["id"]),
            UploadFile(file=BytesIO(png()), filename="ok.png"),
            "invoice",
        )
    assert error.value.status_code == 401
    assert list(tmp_path.iterdir()) == []


def test_sparse_worksheet_counts_data_not_row_index(client, business_accounts):
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(xlsx(0)))
    wb.active["A6000"] = "one data row"
    stream = BytesIO()
    wb.save(stream)
    response = upload_content(
        client, business_accounts[0][1], "sparse.xlsx", stream.getvalue()
    )
    assert response.status_code == 202, response.text


@pytest.mark.parametrize("payload", [
    b'<row r="1000000000"/>',
    b'<row r="3"><c r="A1000000000"/></row>',
    b'<row r="3"><c r="ZZZZ3"/></row>',
    b'<dimension ref="A1:XFD1048576"/>',
    b'<row r="100000"><c r="ALL100000"/></row>',
])
def test_sparse_coordinates_rejected_during_feed(payload):
    from fastapi import HTTPException

    from app.domain.documents.files import BoundedXMLParser, WorkbookXML

    target = WorkbookXML("invoice")
    target.worksheet_parts.add("xl/worksheets/sheet1.xml")
    target.part("xl/worksheets/sheet1.xml")
    parser = BoundedXMLParser(target)
    parser.feed(b'<worksheet><sheetData>')
    with pytest.raises(HTTPException) as exc:
        parser.feed(payload)
    assert exc.value.status_code == 413


def test_expansion_budget_accumulates_across_sheets(monkeypatch):
    from fastapi import HTTPException

    from app.domain.documents import files

    monkeypatch.setattr(files, "MAX_EXPANDED_CELLS", 100)
    target = files.WorkbookXML("invoice")
    target.worksheet_parts.update({"xl/worksheets/sheet1.xml", "xl/custom-sheet.xml"})
    target.part("xl/worksheets/sheet1.xml")
    parser = files.BoundedXMLParser(target)
    parser.feed(b'<worksheet><row r="10"><c r="E10"/></row></worksheet>')
    parser.close()
    target.part("xl/custom-sheet.xml")
    parser = files.BoundedXMLParser(target)
    parser.feed(b'<worksheet><row r="10"><c r="E10"/>')
    with pytest.raises(HTTPException) as exc:
        parser.feed(b'<c/>')  # Implicit sixth column exceeds the cumulative budget.
    assert exc.value.status_code == 413


@pytest.mark.parametrize("rows,status", [(5000, None), (5001, 413)])
def test_shipment_actual_data_row_limit(tmp_path, rows, status):
    from fastapi import HTTPException

    from app.domain.documents.files import validate_file

    data = replace_zip(xlsx(0), "xl/worksheets/sheet1.xml",
        b'<worksheet><sheetData><row><c t="str"><v>marker</v></c></row>'
        b'<row><c t="str"><v>header</v></c></row>' +
        b'<row><c><v>1</v></c></row>' * rows + b'</sheetData></worksheet>')
    path = tmp_path / "orders.xlsx"
    path.write_bytes(data)
    if status:
        with pytest.raises(HTTPException) as exc:
            validate_file(path, ".xlsx", "shipment")
        assert exc.value.status_code == status
    else:
        validate_file(path, ".xlsx", "shipment")


@pytest.mark.parametrize(
    "part",
    [
        "extra.xml",
        "xl/styles.xml",
        "xl/worksheets/sheet1.xml",
        "extra.rels",
        "[Content_Types].xml",
    ],
)
@pytest.mark.parametrize(
    "limit,budget,payload,detail",
    [
        ("MAX_XML_NODES", 400, b"<a>" + b"<b/>" * 500 + b"</a>", "节点"),
        ("MAX_XML_DEPTH", 20, b"<a>" * 30 + b"</a>" * 30, "深度"),
        ("MAX_XML_TEXT", 20_000, b"<a>" + b"x" * 21_000 + b"</a>", "文本"),
        (
            "MAX_XML_VALUE",
            20_000,
            b"<sst><si><t>" + b"x" * 21_000 + b"</t></si></sst>",
            "单值",
        ),
        (
            "MAX_SHARED_STRINGS",
            20,
            b"<sst>" + b"<si><t>x</t></si>" * 30 + b"</sst>",
            "共享字符串",
        ),
    ],
)
def test_xml_resource_limits(
    client, business_accounts, monkeypatch, part, limit, budget, payload, detail
):
    from app.domain.documents import files

    monkeypatch.setattr(files, limit, budget)
    response = upload_content(
        client,
        business_accounts[0][1],
        "resource.xlsx",
        replace_zip(xlsx(), part, payload),
    )
    assert response.status_code == 413, response.text
    assert detail in response.json()["detail"]


def test_xml_nodes_accumulate_across_parts(client, business_accounts, monkeypatch):
    from xml.etree import ElementTree
    from zipfile import ZipFile

    from app.domain.documents import files

    base = xlsx()
    with ZipFile(BytesIO(base)) as archive:
        base_nodes = sum(
            sum(1 for _ in ElementTree.fromstring(archive.read(name)).iter())
            for name in archive.namelist()
            if name.endswith((".xml", ".rels"))
        )
    monkeypatch.setattr(files, "MAX_XML_NODES", base_nodes + 200)
    for index in range(3):
        single = replace_zip(
            base, f"extra{index}.xml", b"<a>" + b"<b/>" * 150 + b"</a>"
        )
        assert (
            upload_content(
                client, business_accounts[0][1], "single.xlsx", single
            ).status_code
            == 202
        )
    data = base
    for index in range(3):
        data = replace_zip(data, f"extra{index}.xml", b"<a>" + b"<b/>" * 150 + b"</a>")
    response = upload_content(client, business_accounts[0][1], "cumulative.xlsx", data)
    assert response.status_code == 413, response.text
    assert "节点" in response.json()["detail"]


@pytest.mark.parametrize(
    "limit,first,second,detail",
    [
        ("MAX_XML_NODES", b"<a><b/><b/>", b"<b/>", "节点"),
        ("MAX_XML_DEPTH", b"<a><b><c>", b"<d>", "深度"),
        ("MAX_XML_TEXT", b"<a>ab", b"c", "文本"),
        ("MAX_SHARED_STRINGS", b"<sst><si/><si/><si/>", b"<si/>", "共享字符串"),
        ("MAX_XML_VALUE", b"<sst><si><t>abc", b"d", "单值"),
    ],
)
def test_xml_rejects_during_feed_before_close(
    monkeypatch, limit, first, second, detail
):
    from defusedxml import ElementTree as SafeET
    from fastapi import HTTPException

    from app.domain.documents import files

    monkeypatch.setattr(files, limit, 3, raising=False)
    target = files.WorkbookXML("invoice")
    target.part("xl/sharedStrings.xml")
    parser = SafeET.DefusedXMLParser(target=target, forbid_dtd=True)
    parser.feed(first)  # Exact small limit is allowed; no close or complete document.
    with pytest.raises(HTTPException) as error:
        parser.feed(second)
    assert error.value.status_code == 413
    assert detail in error.value.detail


def test_shared_string_template_and_reordered_entries(client, business_accounts):
    from zipfile import ZIP_DEFLATED, ZipFile

    data = replace_zip(
        xlsx(),
        "xl/worksheets/sheet2.xml",
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData></worksheet>',
    )
    data = replace_zip(
        data,
        "xl/sharedStrings.xml",
        b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><r><t>wm-document-</t></r><r><t>invoice-v1</t></r></si></sst>',
    )
    with ZipFile(BytesIO(data)) as archive:
        types = archive.read("[Content_Types].xml").replace(
            b"</Types>",
            b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>',
        )
        rels = archive.read("xl/_rels/workbook.xml.rels").replace(
            b"</Relationships>",
            b'<Relationship Id="shared" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        )
    data = replace_zip(data, "[Content_Types].xml", types)
    data = replace_zip(data, "xl/_rels/workbook.xml.rels", rels)
    stream = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(stream, "w", ZIP_DEFLATED) as target:
        for name in reversed(source.namelist()):
            target.writestr(name, source.read(name))
    response = upload_content(
        client, business_accounts[0][1], "shared.xlsx", stream.getvalue()
    )
    assert response.status_code == 202, response.text


@pytest.mark.parametrize(
    "part", ["extra.xml", "extra.rels", "xl/styles.xml", "[Content_Types].xml"]
)
@pytest.mark.parametrize(
    "payload",
    [
        b'<a attr="' + b"x" * 100_000 + b'"/>',
        b"<" + b"x" * 100_000 + b"/>",
        b"<!--" + b"x" * 100_000 + b"--><a/>",
    ],
)
def test_xml_large_tokens_are_bounded(client, business_accounts, part, payload):
    response = upload_content(
        client,
        business_accounts[0][1],
        "token.xlsx",
        replace_zip(xlsx(), part, payload),
    )
    assert response.status_code == 413, response.text
    assert "token" in response.json()["detail"]


def test_xml_unfinished_token_rejected_before_parser_close():
    from fastapi import HTTPException

    from app.domain.documents import files

    target = files.WorkbookXML("invoice")
    target.part("extra.xml")
    parser = files.BoundedXMLParser(target)
    parser.feed(b'<a attr="')
    with pytest.raises(HTTPException) as error:
        for _ in range(100):
            parser.feed(b"x" * 8192)
    assert error.value.status_code == 413
    assert parser.fed <= files.MAX_XML_TOKEN + 1
    assert target.nodes == 0


@pytest.mark.parametrize("part", ["extra.xml", "[Content_Types].xml"])
def test_xml_namespace_expansion_is_bounded(client, business_accounts, part):
    payload = b'<a xmlns:p="' + b"x" * 2048 + b'" p:b="1"/>'
    response = upload_content(
        client,
        business_accounts[0][1],
        "namespace.xlsx",
        replace_zip(xlsx(), part, payload),
    )
    assert response.status_code == 413, response.text
