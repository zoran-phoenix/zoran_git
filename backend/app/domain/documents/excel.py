"""Fixed document v1 layouts. All reads pass the shared OOXML security boundary."""
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from openpyxl import Workbook, load_workbook

from app.domain.documents.files import reject, validate_file
from app.domain.documents.normalization import normalize_value
from app.domain.documents.schemas import (
    ExtractedDetail,
    ExtractedField,
    ExtractionRevisionView,
)

HEADERS = {
    "invoice": ["document_number", "date", "seller", "buyer", "currency", "trade_basis", "total_amount"],
    "packing_list": ["document_number", "date", "shipper", "consignee", "package_count", "gross_weight", "net_weight"],
}
DETAILS = {
    "invoice": ["sku", "description", "unit", "quantity", "unit_price", "line_amount"],
    "packing_list": ["sku", "description", "unit", "quantity", "package_number", "packing_quantity", "length", "width", "height"],
}
VERSIONS = {"invoice": "invoice-v1", "packing_list": "packing-list-v1"}


def template_bytes(document_type: str) -> bytes:
    if document_type not in HEADERS:
        reject("Excel 仅支持 invoice-v1 / packing-list-v1")
    book = Workbook()
    sheet = book.active
    sheet.title = "单证"
    sheet["A1"] = VERSIONS[document_type]
    for row, name in enumerate(HEADERS[document_type], 2):
        sheet.cell(row, 1, name)
        sheet.cell(row, 2).number_format = "@"
    sheet.append(DETAILS[document_type])
    sheet.freeze_panes = "A10"
    for column in "ABCDEFGHI":
        sheet.column_dimensions[column].width = 24
    for cells in sheet.iter_rows(min_row=10, max_row=109, max_col=len(DETAILS[document_type])):
        for cell in cells:
            cell.number_format = "@"
    book.create_sheet("_template")["A1"] = f"wm-document-{document_type}-v1"
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def parse_document_workbook(path: Path, document_type: str) -> ExtractionRevisionView:
    if document_type not in HEADERS:
        reject("Excel 仅支持 invoice-v1 / packing-list-v1")
    validate_file(path, ".xlsx", document_type, fixed_excel=True)
    with path.open("rb") as stream:
        book = load_workbook(stream, read_only=True, data_only=False, keep_links=False)
        try:
            if book.sheetnames != ["单证", "_template"]:
                reject("必须使用固定 v1 单证布局")
            marker = book["_template"]
            marker.reset_dimensions()
            if {cell.coordinate: str(cell.value) for row in marker for cell in row if cell.value is not None} != {"A1": f"wm-document-{document_type}-v1"}:
                reject("模板标识工作表布局无效")
            sheet = book["单证"]
            sheet.reset_dimensions()
            cells = {cell.coordinate: str(cell.value) for row in sheet for cell in row if cell.value is not None}
            expected = {"A1": VERSIONS[document_type]}
            expected.update({f"A{row}": name for row, name in enumerate(HEADERS[document_type], 2)})
            expected.update({f"{chr(65 + col)}9": name for col, name in enumerate(DETAILS[document_type])})
            if any(cells.get(cell) != value for cell, value in expected.items()):
                reject("模板版本、字段名或列顺序不匹配")
            header_cells = {f"B{row}": name for row, name in enumerate(HEADERS[document_type], 2)}
            detail_cells: dict[int, dict[str, str]] = {}
            for cell in cells.keys() - expected.keys() - header_cells.keys():
                from openpyxl.utils.cell import coordinate_from_string

                column, row = coordinate_from_string(cell)
                if row < 10 or len(column) != 1 or ord(column) - 65 >= len(DETAILS[document_type]):
                    reject(f"未知布局 单证!{cell}")
                detail_cells.setdefault(row, {})[DETAILS[document_type][ord(column) - 65]] = cell

            def field(name, cell, row=None):
                unit = None
                if name in {"quantity", "packing_quantity"}:
                    unit = cells.get(f"C{row}")
                elif name == "package_count":
                    unit = "carton"
                elif name in {"gross_weight", "net_weight"}:
                    unit = "kg"
                elif name in {"length", "width", "height"}:
                    unit = "cm"
                try:
                    normalized = normalize_value(name, cells[cell], unit)
                except ValueError as error:
                    reject(f"单证!{cell} {name}: {error}")
                return ExtractedField(raw_value=cells[cell], normalized_value=normalized, unit=unit,
                                      evidence={"kind": "cell", "sheet": "单证", "cell": cell})

            result = ExtractionRevisionView(
                id=uuid4(), document_id=uuid4(), document_type=document_type, document_version=1,
                version=1, modified_by=None, origin="automatic",
                fields={name: field(name, cell) for cell, name in header_cells.items() if cell in cells},
                details=[ExtractedDetail(id=f"row-{row}", fields={name: field(name, cell, row) for name, cell in values.items()})
                         for row, values in sorted(detail_cells.items())],
            )
            result.validate_sources(None, {f"单证!{cell}": value for cell, value in cells.items()})
            return result
        finally:
            book.close()
