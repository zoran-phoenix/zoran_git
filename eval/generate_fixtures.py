"""一次性程序夹具生成器。只读取原创输入原稿；不读取gold，不执行OCR/提取。

冻结后禁止重生成验收集。Windows字体可通过--font显式指定。
生成依赖：reportlab==4.4.5, Pillow, openpyxl。
"""
import argparse
import io
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "document_number": "单号 Document No", "date": "日期 Date", "seller": "卖方 Seller", "buyer": "买方 Buyer",
    "shipper": "发货人 Shipper", "consignee": "收货人 Consignee", "port_of_loading": "起运港 Loading",
    "port_of_discharge": "目的港 Discharge", "package_count": "箱数 Cartons", "gross_weight": "毛重 Gross kg",
    "net_weight": "净重 Net kg", "container_number": "集装箱 Container", "currency": "币种 Currency",
    "trade_basis": "贸易口径 Basis", "total_amount": "总额 Total", "description": "品名 Description",
    "sku": "商品编码 SKU", "quantity": "数量 Qty", "unit": "单位 Unit", "unit_price": "单价 Price",
    "line_amount": "行金额 Amount", "package_number": "箱号 Pkg", "packing_quantity": "装箱数 Packed", "hs_code": "商品编码 HS",
}
TITLES = {"invoice": "商业发票 Commercial Invoice", "packing_list": "装箱单 Packing List", "bill_of_lading": "提单 Bill of Lading", "customs_declaration": "报关单 Customs Declaration"}


def render_image(record, font_path):
    image = Image.new("RGB", (1900, 2500), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 27)
    title = ImageFont.truetype(font_path, 44)
    draw.text((70, 55), TITLES[record["document_type"]], fill="black", font=title)
    draw.text((70, 120), "SYNTHETIC 合成测试用单证 - 无真实个人信息", fill="black", font=font)
    y = 210
    if record["layout"] == "A":
        for name, value in record["headers"].items():
            draw.rectangle((70, y, 1830, y + 65), outline="black", width=2)
            draw.text((85, y + 13), LABELS[name], font=font, fill="black")
            draw.text((670, y + 13), value, font=font, fill="black")
            y += 65
    else:
        for index, (name, value) in enumerate(record["headers"].items()):
            x = 70 + index % 2 * 880
            row_y = y + index // 2 * 115
            draw.rectangle((x, row_y, x + 880, row_y + 115), outline="black", width=2)
            draw.text((x + 14, row_y + 9), LABELS[name], font=font, fill="black")
            draw.text((x + 14, row_y + 58), value, font=font, fill="black")
        y += ((len(record["headers"]) + 1) // 2) * 115
    y += 90
    if record["rows"]:
        columns = list(record["rows"][0])
        widths = {name: (490 if name == "description" else 280 if name == "sku" else 190) for name in columns}
        scale = 1760 / sum(widths.values())
        x_positions = [70]
        for name in columns:
            x_positions.append(x_positions[-1] + int(widths[name] * scale))
        for index, row in enumerate([{name: LABELS[name] for name in columns}] + record["rows"]):
            yy = y + index * 95
            for col, name in enumerate(columns):
                draw.rectangle((x_positions[col], yy, x_positions[col + 1], yy + 95), outline="black", width=2)
                label = row[name]
                # 双语表头换行，不压缩数据字号。
                if index == 0:
                    label = label.replace(" ", "\n", 1)
                draw.multiline_text((x_positions[col] + 10, yy + 12), label, font=font, fill="black", spacing=4)
    draw.text((70, 2380), "Page 1 / 1", fill="black", font=font)
    return image


def render_workbook(record, path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "单证"
    sheet["A1"] = f"WM-DOCUMENT:{record['document_type']}:v1"
    sheet["A2"] = TITLES[record["document_type"]]
    # 固定头字段逐对排在A/B、D/E；明细从10行，D数量 E单价 F金额。
    for index, (name, value) in enumerate(record["headers"].items()):
        row, col = 3 + index // 2, 1 + index % 2 * 3
        sheet.cell(row, col, LABELS[name])
        sheet.cell(row, col + 1, value)
    columns = (["sku", "description", "unit", "quantity", "unit_price", "line_amount"] if record["document_type"] == "invoice"
               else ["sku", "description", "unit", "quantity", "package_number", "packing_quantity"])
    for col, name in enumerate(columns, 1):
        sheet.cell(9, col, LABELS[name])
    for row, values in enumerate(record["rows"], 10):
        for col, name in enumerate(columns, 1):
            sheet.cell(row, col, values[name])
    for row in sheet:
        for cell in row:
            cell.font = Font(name="Microsoft YaHei", size=12, color="000000")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.border = Border(bottom=Side(style="thin", color="999999"))
        sheet.row_dimensions[row[0].row].height = 38
    sheet["A2"].font = Font(name="Microsoft YaHei", size=14, bold=True)
    for cell in sheet[9]:
        cell.fill = PatternFill("solid", fgColor="E8E8E8")
    for column, width in {"A": 28, "B": 40, "C": 18, "D": 28, "E": 28, "F": 24}.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "D10"
    workbook.save(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    args = parser.parse_args()
    for split in ("development", "acceptance"):
        root = ROOT / "samples" / split
        if (root / "manifest.json").exists():
            raise ValueError(f"{split} is frozen; refusing regeneration")
        records = json.loads((root / "source-originals.json").read_text(encoding="utf-8"))
        (root / "files").mkdir(exist_ok=True)
        for record in records:
            target = root / "files" / (record["id"] + "." + record["format"])
            if record["format"] == "xlsx":
                render_workbook(record, target)
            else:
                image = render_image(record, args.font)
                if record["format"] == "pdf":
                    buffer = io.BytesIO()
                    image.save(buffer, "PNG")
                    document = canvas.Canvas(str(target), pagesize=(760, 1000), invariant=1)
                    document.drawImage(ImageReader(buffer), 0, 0, 760, 1000)
                    document.showPage()
                    document.save()
                elif record["format"] == "jpg":
                    image.save(target, quality=97, subsampling=0)
                else:
                    image.save(target)


if __name__ == "__main__":
    main()
