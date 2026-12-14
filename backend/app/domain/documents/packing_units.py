"""仅用于开发集 raw-v2 装箱单；以数值的原始引用定位，绝不按相同数值搜索。"""

from unicodedata import normalize

from app.domain.documents.normalization import QUANTITY_UNITS
from app.domain.documents.schemas import (
    ExtractedField,
    ExtractionRevisionView,
    UnknownEvidence,
)


_CARTONS = {"箱数", "cartons", "箱数cartons"}
_COLUMNS = {
    "packing_quantity": {"装箱数", "packed", "装箱数packed"},
    "quantity": {"数量", "qty", "数量qty"},
    "unit": {"单位", "unit", "单位unit"},
    "sku": {"商品编码", "sku", "商品编码sku"},
    "package_number": {"箱号", "pkg", "箱号pkg"},
}


def _overlaps(token, cell):
    x, y, right, bottom = token["bbox"]
    left, top, end, base = cell["bbox"]
    return x < end and right > left and y < base and bottom > top


def _owners(page, token):
    # 边框相接不算跨格；只要侵入另一格，就不能用中心点强行分配。
    owners = [(table, cell) for table in page["tables"] for cell in table["cells"] if _overlaps(token, cell)]
    if len(owners) != 1:
        return []
    table, cell = owners[0]
    x, y, right, bottom = token["bbox"]
    left, top, end, base = cell["bbox"]
    if token["id"] not in table["token_ids"] or not (left < (x + right) / 2 < end and top < (y + bottom) / 2 < base):
        return []
    return owners


def _unit_source(page: dict, value: ExtractedField, row: dict[str, ExtractedField] | None, *, quantity_only=False):
    columns = {key: _COLUMNS[key] for key in ("quantity", "unit", "sku")} if quantity_only else _COLUMNS
    if row is not None and not columns.keys() <= row.keys():
        return None
    fields = [value] if row is None else [row[name] for name in columns]
    tokens = {t["id"]: t for t in page["tokens"]}
    locations = []
    for field in fields:
        ref = field.evidence
        if ref.kind != "tokens" or ref.page != page["page"] or len(ref.token_ids) != 1:
            return None
        token = tokens[ref.token_ids[0]]
        owners = _owners(page, token)
        if len(owners) != 1:
            return None
        locations.append((token, *owners[0]))

    number, table, cell = locations[0]
    if row is None:
        # 同一封闭格内只允许一对同行的“箱数”标签与数值。
        labels = [t for t in tokens.values() if t is not number and _overlaps(t, cell)]
        if len(labels) != 1 or _owners(page, labels[0]) != [(table, cell)]:
            return None
        label = labels[0]
        label_left, top, end, base = label["bbox"]
        left, y, right, bottom = number["bbox"]
        beside = end <= left and max(top, y) < min(base, bottom)
        above = base <= y and max(label_left, left) < min(end, right)
        if (beside or above) and "".join(label["text"].split()).casefold() in _CARTONS:
            return "carton", label["id"]
        return None

    # SKU、箱号同时锚定商品行，防止 Qty、Unit 和 Packed 整组错移。
    header_rows = set()
    for (token, owner, data), names in zip(locations, columns.values(), strict=True):
        if owner is not table or data["bbox"][1::2] != cell["bbox"][1::2]:
            return None
        if any(t is not token and _overlaps(t, data) for t in tokens.values()):
            return None
        headers = [c["bbox"] for c in table["cells"] if "".join(c["text"].split()).casefold() in names]
        if len(headers) != 1 or headers[0][::2] != data["bbox"][::2] or headers[0][3] > data["bbox"][1]:
            return None
        header_rows.add(tuple(headers[0][1::2]))
    unit = row["unit"].normalized_value
    if len(header_rows) != 1 or (not quantity_only and QUANTITY_UNITS.get(row["quantity"].unit) != unit):
        return None
    unit_token = locations[1 if quantity_only else 2][0]
    top, bottom = cell["bbox"][1::2]
    if any(t is not unit_token and t["id"] in table["token_ids"] and normalize("NFKC", t["text"]).strip() in QUANTITY_UNITS
           and top < sum(t["bbox"][1::2]) / 2 < bottom for t in tokens.values()):
        return None
    return unit, unit_token["id"]


def bind_packing_units(revision: ExtractionRevisionView, ocr: dict) -> list[dict]:
    """在来源校验后补充单位，不改变已归一的数字，也不把单位拼进原文证据。"""
    pages = {p["page"]: p for p in ocr["pages"]}
    links = []
    targets = [(revision.fields.get("package_count"), None)]
    targets.extend((d.fields.get("packing_quantity"), d.fields) for d in revision.details)
    for field, row in targets:
        if field is None or field.evidence.kind != "tokens":
            continue
        ref = field.evidence
        page = pages[ref.page]
        if field.unit is not None:
            # 有明确装箱表时，不能借表外同值数字绕过校验。无关表格不改变原有显式单位。
            labels = _CARTONS if row is None else _COLUMNS["packing_quantity"]
            related_pages = set(pages) if row is None else {ref.page}
            if row is not None:
                related_pages.update(f.evidence.page for f in row.values() if f.evidence.kind == "tokens")
            for page_number in related_pages:
                candidate = pages[page_number]
                ids = {t["id"] for t in candidate["tokens"] if "".join(t["text"].split()).casefold() in labels}
                if page_number == ref.page:
                    ids.update(ref.token_ids)
                if any(t["cells"] and ids.intersection(t["token_ids"]) for t in candidate["tables"]):
                    break
            else:
                continue
        source = _unit_source(page, field, row)
        if source is None or (field.unit is not None and QUANTITY_UNITS[field.unit] != source[0]):
            field.evidence = UnknownEvidence(kind="unknown", reason="unresolved_packing_unit")
            continue
        if field.unit is None:
            field.unit = source[0]
        links.append({"page": ref.page, "value_token": ref.token_ids[0], "unit_token": source[1]})
    return links


def bind_missing_trade_units(revision: ExtractionRevisionView, ocr: dict) -> list[dict]:
    """Fill only absent bill-of-lading carton, invoice, or customs row units with verified OCR references."""
    pages = {p["page"]: p for p in ocr["pages"]}
    if revision.document_type == "bill_of_lading":
        targets = [(revision.fields.get("package_count"), None)]
    else:
        targets = [(d.fields.get("quantity"), d.fields) for d in revision.details]
    links = []
    for field, row in targets:
        if field is None or field.unit is not None or field.evidence.kind != "tokens":
            continue
        ref = field.evidence
        if source := _unit_source(pages[ref.page], field, row, quantity_only=row is not None):
            field.unit, unit_token = source
            links.append({"page": ref.page, "value_token": ref.token_ids[0], "unit_token": unit_token})
    return links
