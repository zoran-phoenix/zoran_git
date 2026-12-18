"""只在 raw-v2 评测路径中提取可核验的装箱明细和单位。"""

from unicodedata import normalize

from app.domain.documents.normalization import QUANTITY_UNITS, normalize_value
from app.domain.documents.schemas import (
    ExtractedField,
    ExtractionRevisionView,
    RawDetail,
    TokenEvidence,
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


def complete_packing_rows(ocr: dict) -> list[dict] | None:
    """Read a complete six-column grid using only uniquely located OCR tokens."""
    columns = {**_COLUMNS, "description": {"品名", "description", "品名description"}}
    candidates = [
        (page, table) for page in ocr["pages"] for table in page["tables"]
        if _COLUMNS["sku"] & {"".join(c["text"].split()).casefold() for c in table["cells"]}
        and _COLUMNS["packing_quantity"] & {"".join(c["text"].split()).casefold() for c in table["cells"]}
    ]
    if len(candidates) != 1:
        return None
    page, table = candidates[0]
    headers = {}
    for name, aliases in columns.items():
        matches = [cell["bbox"] for cell in table["cells"]
                   if "".join(cell["text"].split()).casefold() in aliases]
        if len(matches) != 1:
            return None
        headers[name] = matches[0]
    bands = {tuple(box[1::2]) for box in headers.values()}
    spans = {tuple(box[::2]): name for name, box in headers.items()}
    if len(bands) != 1 or len(spans) != len(columns):
        return None
    header_band, = bands
    rows = {}
    for cell in table["cells"]:
        row_top, row_bottom = cell["bbox"][1::2]
        if row_top < header_band[0]:
            continue
        name = spans.get(tuple(cell["bbox"][::2]))
        if name is None:
            return None  # An optional or unrecognized column could contain fields.
        if (row_top, row_bottom) == header_band:
            continue
        if row_top < header_band[1]:
            return None
        fields = rows.setdefault((row_top, row_bottom), {})
        tokens = [token for token in page["tokens"] if _overlaps(token, cell)]
        if name in fields or len(tokens) != 1 or _owners(page, tokens[0]) != [(table, cell)]:
            return None
        raw = tokens[0]["text"]
        fields[name] = {
            "raw_value": raw, "unit": None,
            "evidence": {"kind": "tokens", "page": page["page"], "token_ids": [tokens[0]["id"]]},
        }
    details = []
    for index, (_, fields) in enumerate(sorted(rows.items()), 1):
        if fields.keys() != columns.keys():
            return None
        try:
            unit = normalize_value("unit", fields["unit"]["raw_value"], None)
            for name in ("quantity", "packing_quantity"):
                normalize_value(name, fields[name]["raw_value"], unit)
                fields[name]["unit"] = unit
        except ValueError:
            return None  # Keep the model path when the OCR row is incomplete or invalid.
        details.append({"id": f"ocr-row-{index}", "fields": fields})
    return details or None


def packing_header_from_ocr(ocr: dict) -> dict | None:
    """Use only labeled same-cell OCR, with a single distinct value per header."""
    labels = {
        "document_number": {"单号documentno", "documentno", "单号"},
        "date": {"日期date", "date", "日期"},
        "shipper": {"发货人shipper", "shipper", "发货人"},
        "consignee": {"收货人consignee", "consignee", "收货人"},
        "package_count": _CARTONS,
        "gross_weight": {"毛重grosskg", "grosskg", "毛重grossg", "grossg"},
        "net_weight": {"净重netkg", "netkg", "净重netg", "netg"},
    }
    units = {"package_count": "carton"}
    fields = {}
    for page in ocr["pages"]:
        for token in page["tokens"]:
            label = "".join(token["text"].split()).casefold()
            name = next((field for field, aliases in labels.items() if label in aliases), None)
            if name is None:
                continue
            owners = _owners(page, token)
            if name in fields or not owners:
                return None
            table, cell = owners[0]
            values = [item for item in page["tokens"] if item is not token and _overlaps(item, cell)]
            if len(values) != 1 or _owners(page, values[0]) != [(table, cell)]:
                return None
            value = values[0]
            label_left, label_top, label_right, label_bottom = token["bbox"]
            value_left, value_top, value_right, value_bottom = value["bbox"]
            if not (
                (label_right <= value_left and max(label_top, value_top) < min(label_bottom, value_bottom))
                or (label_bottom <= value_top and max(label_left, value_left) < min(label_right, value_right))
            ):
                return None
            unit = ("kg" if label.endswith("kg") else "g") if name.endswith("weight") else units.get(name)
            try:
                normalize_value(name, value["text"], unit)
            except ValueError:
                return None
            fields[name] = {
                "raw_value": value["text"], "unit": unit,
                "evidence": {"kind": "tokens", "page": page["page"], "token_ids": [value["id"]]},
            }
    return fields if fields.keys() == labels.keys() else None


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
    quantity_unit = row["quantity"].unit
    if len(header_rows) != 1 or (
        not quantity_only and quantity_unit is not None and QUANTITY_UNITS[quantity_unit] != unit
    ):
        return None
    unit_token = locations[1 if quantity_only else 2][0]
    top, bottom = cell["bbox"][1::2]
    if any(t is not unit_token and t["id"] in table["token_ids"] and normalize("NFKC", t["text"]).strip() in QUANTITY_UNITS
           and top < sum(t["bbox"][1::2]) / 2 < bottom for t in tokens.values()):
        return None
    return unit, unit_token["id"]


def _same_row_packed_evidence(
    page: dict, field: ExtractedField, original: TokenEvidence, row: dict[str, ExtractedField]
) -> TokenEvidence | None:
    sku = row.get("sku")
    if (sku is None or sku.evidence.kind != "tokens" or sku.evidence.page != original.page
            or len(sku.evidence.token_ids) != 1 or len(original.token_ids) != 1):
        return None
    tokens = {token["id"]: token for token in page["tokens"]}
    cited = tokens.get(original.token_ids[0])
    if cited is None:
        return None
    sku_owners = _owners(page, tokens[sku.evidence.token_ids[0]])
    cited_owners = _owners(page, cited)
    if not sku_owners or not cited_owners:
        return None
    table, sku_cell = sku_owners[0]
    cited_table, cited_cell = cited_owners[0]
    cited_column = cited_cell["bbox"][::2]
    sku_row = sku_cell["bbox"][1::2]
    if cited_table is not table or cited_cell["bbox"][1::2] == sku_row:
        return None
    headings = [cell for cell in table["cells"]
                if "".join(cell["text"].split()).casefold() in _COLUMNS["packing_quantity"]]
    if len(headings) != 1 or headings[0]["bbox"][::2] != cited_column:
        return None
    if headings[0]["bbox"][3] > min(sku_row[0], cited_cell["bbox"][1]):
        return None
    targets = [cell for cell in table["cells"]
               if cell["bbox"][::2] == cited_column and cell["bbox"][1::2] == sku_row]
    if len(targets) != 1:
        return None
    target = targets[0]
    matches = [token for token in tokens.values() if _overlaps(token, target)]
    if len(matches) != 1 or " ".join(matches[0]["text"].split()) != " ".join(field.raw_value.split()):
        return None
    return original.model_copy(update={"token_ids": [matches[0]["id"]]})


def bind_packing_units(
    revision: ExtractionRevisionView, ocr: dict, originals: list[RawDetail]
) -> list[dict]:
    """在来源校验后补充单位，不改变已归一的数字，也不把单位拼进原文证据。"""
    pages = {p["page"]: p for p in ocr["pages"]}
    links = []
    targets = [(revision.fields.get("package_count"), None, None)]
    for detail, original in zip(revision.details, originals, strict=True):
        packed = original.fields.get("packing_quantity")
        if packed is not None:
            targets.append((detail.fields["packing_quantity"], detail.fields, packed.evidence))
    for field, row, original in targets:
        if field is None:
            continue
        ref = field.evidence if field.evidence.kind == "tokens" else original
        if ref is None or ref.kind != "tokens" or ref.page not in pages:
            continue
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
        source = _unit_source(page, field, row) if field.evidence.kind == "tokens" else None
        replacement = None
        if source is None and row is not None:
            replacement = _same_row_packed_evidence(page, field, ref, row)
            if replacement is not None:
                candidate = field.model_copy(update={"evidence": replacement})
                source = _unit_source(page, candidate, {**row, "packing_quantity": candidate})
        if source is None or (field.unit is not None and QUANTITY_UNITS[field.unit] != source[0]):
            if field.evidence.kind == "tokens":
                field.evidence = UnknownEvidence(kind="unknown", reason="unresolved_packing_unit")
            continue
        if replacement is not None:
            field.evidence = ref = replacement
        unit, unit_token = source
        if field.unit is None:
            field.unit = unit
        links.append({"page": ref.page, "value_token": ref.token_ids[0], "unit_token": unit_token})
        if row is not None and row["quantity"].unit is None:
            quantity = row["quantity"]
            quantity.unit = unit
            links.append({"page": ref.page, "value_token": quantity.evidence.token_ids[0], "unit_token": unit_token})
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
