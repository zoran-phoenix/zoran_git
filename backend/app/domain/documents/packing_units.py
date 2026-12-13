"""仅用于开发集 raw-v2 装箱单；以数值的原始引用定位，绝不按相同数值搜索。"""

from app.domain.documents.normalization import QUANTITY_UNITS
from app.domain.documents.schemas import (
    ExtractedField,
    ExtractionRevisionView,
    UnknownEvidence,
)


def _inside(token, cell):
    x, y, right, bottom = token["bbox"]
    left, top, end, base = cell["bbox"]
    return left < (x + right) / 2 < end and top < (y + bottom) / 2 < base


def _owners(page, token):
    return [(table, cell) for table in page["tables"] if token["id"] in table["token_ids"]
            for cell in table["cells"] if _inside(token, cell)]


def _unit_source(page: dict, value: ExtractedField, row: dict[str, ExtractedField] | None):
    if row is not None and not {"quantity", "unit"} <= row.keys():
        return None
    fields = [value] if row is None else [value, row["quantity"], row["unit"]]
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
        labels = [t for t in tokens.values() if t is not number and _inside(t, cell)]
        if len(labels) != 1 or _owners(page, labels[0]) != [(table, cell)]:
            return None
        label = labels[0]
        _, top, end, base = label["bbox"]
        left, y, _, bottom = number["bbox"]
        if (end <= left and max(top, y) < min(base, bottom)
                and "".join(label["text"].split()).casefold() in {"箱数", "cartons", "箱数cartons"}):
            return "carton", label["id"]
        return None

    # 三列须各有唯一表头且同属一排；Qty 与 Packed 即使数值相同也不能复用引用。
    headings = ({"装箱数", "packed", "装箱数packed"}, {"数量", "qty", "数量qty"}, {"单位", "unit", "单位unit"})
    header_rows = set()
    for (token, owner, data), names in zip(locations, headings, strict=True):
        if owner is not table or data["bbox"][1::2] != cell["bbox"][1::2]:
            return None
        if any(t is not token and _inside(t, data) for t in tokens.values()):
            return None
        headers = [c["bbox"] for c in table["cells"] if "".join(c["text"].split()).casefold() in names]
        if len(headers) != 1 or headers[0][::2] != data["bbox"][::2] or headers[0][3] > data["bbox"][1]:
            return None
        header_rows.add(tuple(headers[0][1::2]))
    unit = row["unit"].normalized_value
    if len(header_rows) != 1 or QUANTITY_UNITS.get(row["quantity"].unit) != unit:
        return None
    unit_token = locations[2][0]
    top, bottom = cell["bbox"][1::2]
    if any(t is not unit_token and t["id"] in table["token_ids"] and t["text"].strip() in QUANTITY_UNITS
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
        if field.unit is not None and not any(
            t["cells"] and set(ref.token_ids).intersection(t["token_ids"]) for t in page["tables"]
        ):
            continue  # 数值不在有框表格时保留已有的显式单位，不作推断。
        source = _unit_source(page, field, row)
        if source is None or (field.unit is not None and QUANTITY_UNITS[field.unit] != source[0]):
            field.evidence = UnknownEvidence(kind="unknown", reason="unresolved_packing_unit")
            continue
        if field.unit is None:
            field.unit = source[0]
        links.append({"page": ref.page, "value_token": ref.token_ids[0], "unit_token": source[1]})
    return links
