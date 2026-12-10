from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from pydantic import TypeAdapter, ValidationError

from app.domain.imports.schemas import ImportErrorView
from app.domain.shipments.schemas import Positive, ShipmentInput

MARKER = "wm-shipment-v1"
SHEETS = {
    "发货任务": dict(zip(
        ["订单号", "起运地址", "起运国家", "目的地址", "目的国家", "目的邮编", "发件人", "收件人", "期望天数", "货物类别", "币种", "贸易条款"],
        ["order_reference", "origin_address", "origin_country", "destination_address", "destination_country", "destination_postcode", "sender", "recipient", "expected_days", "cargo_category", "currency", "trade_terms"], strict=True)),
    "包裹": dict(zip(["订单号", "包裹号", "长cm", "宽cm", "高cm", "实重kg"],
        ["order_reference", "reference", "length_cm", "width_cm", "height_cm", "actual_weight_kg"], strict=True)),
    "商品装箱明细": dict(zip(["订单号", "包裹号", "SKU", "中文品名", "英文品名", "商品总数", "单位", "单价USD", "装箱数"],
        ["order_reference", "reference", "sku", "name_cn", "name_en", "quantity", "unit", "unit_price", "packed"], strict=True)),
}
NUMBERS = {"length_cm", "width_cm", "height_cm", "actual_weight_kg", "quantity", "unit_price", "packed"}
POSITIVE = TypeAdapter(Positive)


def template_bytes() -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, fields in SHEETS.items():
        sheet = workbook.create_sheet(name)
        sheet.append([MARKER])
        sheet.append(list(fields))
        sheet.freeze_panes = "A3"
        for cell in sheet[2]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="1D4ED8")
        for index in range(1, len(fields) + 1):
            from openpyxl.utils import get_column_letter
            sheet.column_dimensions[get_column_letter(index)].width = 20
        # Identifiers must be entered as text, including leading zeroes.
        for row in sheet.iter_rows(min_row=3, max_row=1002, max_col=len(fields)):
            for cell in row:
                cell.number_format = "@"
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def parse_workbook(path: Path) -> tuple[list[ShipmentInput], list[ImportErrorView], dict[str, int]]:
    errors = []
    def error(sheet, row, field, message):
        errors.append(ImportErrorView(sheet=sheet, row=row, field=field, message=message))

    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if workbook.sheetnames != list(SHEETS):
            error("工作簿", 1, "工作表", "必须使用固定三个工作表及顺序")
            return [], errors, {}
        rows = {}
        for name, fields in SHEETS.items():
            sheet = workbook[name]
            sheet.reset_dimensions()  # Never trust attacker-supplied worksheet dimensions.
            iterator = sheet.iter_rows()
            marker = next(iterator, ())
            headers = next(iterator, ())
            if not marker or marker[0].value != MARKER or any(c.value is not None for c in marker[1:]):
                error(name, 1, "模板版本", "模板标识必须为 wm-shipment-v1")
            if [c.value for c in headers] != list(fields):
                error(name, 2, "列名", "列名及顺序必须与 v1 模板一致")
            rows[name] = []
            for number, cells in enumerate(iterator, 3):
                if not any(c.value is not None for c in cells):
                    continue
                if len(cells) > len(fields) and any(c.value is not None for c in cells[len(fields):]):
                    error(name, number, "列名", "不支持额外数据列")
                row = {}
                for index, (label, key) in enumerate(fields.items()):
                    cell = cells[index] if index < len(cells) else None
                    value = cell.value if cell is not None else None
                    if cell is not None and cell.data_type == "f":
                        error(name, number, label, "不支持公式，请填写最终值")
                        continue
                    try:
                        if key in NUMBERS:
                            if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
                                raise ValueError("必须填写正 Decimal 数值")
                            value = POSITIVE.validate_python(Decimal(str(value)))
                        elif key == "expected_days":
                            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                                raise ValueError("必须填写正整数天数")
                            decimal = Decimal(str(value))
                            if not decimal.is_finite() or decimal <= 0 or decimal != decimal.to_integral_value():
                                raise ValueError("必须填写正整数天数")
                            value = int(decimal)
                            if value > 2147483647:
                                raise ValueError("期望天数超出范围")
                        else:
                            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 255:
                                raise ValueError("必须填写 1–255 字符的文本；编号须以文本保存")
                            value = value.strip()
                            if key == "currency" and value != "USD":
                                raise ValueError("商品币种必须为 USD")
                    except (ValueError, InvalidOperation, ValidationError) as exc:
                        error(name, number, label, str(exc))
                    else:
                        row[key] = value
                rows[name].append((number, row))
        if errors:
            return [], errors, {}
        orders = {}
        order_rows = {}
        package_maps = {}
        item_maps = {}
        item_rows = {}
        sources = {}
        for number, row in rows["发货任务"]:
            ref = row["order_reference"]
            if ref in orders:
                error("发货任务", number, "订单号", "订单号不能重复")
                continue
            orders[ref] = {**row, "items": [], "packages": [], "allocations": []}
            order_rows[ref] = number
            package_maps[ref], item_maps[ref] = {}, {}
            sources[ref] = {"packages": [], "items": [], "allocations": []}
        if not orders:
            error("发货任务", 3, "订单号", "至少填写一笔订单")
        for number, row in rows["包裹"]:
            ref, box = row["order_reference"], row["reference"]
            if ref not in orders:
                error("包裹", number, "订单号", "订单不存在")
            elif box in package_maps[ref]:
                error("包裹", number, "包裹号", "同订单包裹号不能重复")
            else:
                package = {"id": uuid4(), **{k: v for k, v in row.items() if k != "order_reference"}}
                orders[ref]["packages"].append(package)
                sources[ref]["packages"].append(number)
                package_maps[ref][box] = package
        pairs = set()
        totals = {}
        for number, row in rows["商品装箱明细"]:
            ref, box, sku = row["order_reference"], row["reference"], row["sku"]
            if ref not in orders:
                error("商品装箱明细", number, "订单号", "订单不存在")
                continue
            if box not in package_maps[ref]:
                error("商品装箱明细", number, "包裹号", "本订单包裹不存在")
                continue
            if (ref, box, sku) in pairs:
                error("商品装箱明细", number, "SKU", "同订单、包裹、SKU 不能重复")
            pairs.add((ref, box, sku))
            attributes = {k: row[k] for k in ("sku", "name_cn", "name_en", "quantity", "unit", "unit_price")}
            if sku in item_maps[ref]:
                item = item_maps[ref][sku]
                for label, key in SHEETS["商品装箱明细"].items():
                    if key in attributes and item[key] != attributes[key]:
                        error("商品装箱明细", number, label, "同订单 SKU 属性必须一致")
            else:
                item = {"id": uuid4(), **attributes}
                item_maps[ref][sku] = item
                orders[ref]["items"].append(item)
                sources[ref]["items"].append(number)
                item_rows[(ref, sku)] = number
                totals[(ref, sku)] = Decimal(0)
            totals[(ref, sku)] += row["packed"]
            orders[ref]["allocations"].append({"id": uuid4(), "item_id": item["id"],
                "package_id": package_maps[ref][box]["id"], "quantity": row["packed"]})
            sources[ref]["allocations"].append(number)
        for (ref, sku), total in totals.items():
            if total != item_maps[ref][sku]["quantity"]:
                error("商品装箱明细", item_rows[(ref, sku)], "装箱数", "装箱合计必须等于商品总数")
        parsed = []
        for ref, order in orders.items():
            try:
                parsed.append(ShipmentInput.model_validate(order))
            except ValidationError as exc:
                for issue in exc.errors():
                    loc = issue["loc"]
                    sheet, number, key = "发货任务", order_rows[ref], "order_reference"
                    if loc and loc[0] in sources[ref]:
                        group = loc[0]
                        sheet = "包裹" if group == "packages" else "商品装箱明细"
                        number = sources[ref][group][loc[1]] if len(loc) > 1 else 3
                        key = loc[2] if len(loc) > 2 else "reference" if group == "packages" else "sku"
                        if group == "allocations":
                            key = {"quantity": "packed", "item_id": "sku", "package_id": "reference"}.get(key, key)
                    elif loc:
                        key = loc[0]
                    field = next(label for label, value in SHEETS[sheet].items() if value == key)
                    error(sheet, number, field, issue["msg"])
        return parsed if not errors else [], errors, order_rows
    finally:
        workbook.close()
