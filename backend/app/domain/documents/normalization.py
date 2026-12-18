"""Task 9 冻结归一规则；不可比较的数据显式拒绝，不推测单位或汇率。"""
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

NUMERIC_FIELDS = {"quantity", "package_count", "unit_price", "line_amount", "total_amount", "gross_weight", "net_weight", "length", "width", "height", "packing_quantity"}
QUANTITY_UNITS = {"pcs": "pcs", "件": "pcs", "carton": "carton", "箱": "carton"}


def decimal_value(value: str) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value):
        raise ValueError("Expected explicit finite decimal string")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not number.is_finite():
        raise ValueError("Non-finite decimal")
    return number


def decimal_text(number: Decimal) -> str:
    return "0" if number == 0 else format(number, "f").rstrip("0").rstrip(".") if "." in format(number, "f") else format(number, "f")


def normalize_value(field: str, value: str, unit: str | None) -> str:
    if not isinstance(value, str):
        raise ValueError("Value must be a string")
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    if not text:
        raise ValueError("Missing value")
    if field == "unit":
        if text not in QUANTITY_UNITS:
            raise ValueError("Unknown quantity unit")
        return QUANTITY_UNITS[text]
    if field == "date":
        match = re.fullmatch(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", text)
        if not match:
            raise ValueError("Ambiguous date")
        return date(*(int(part) for part in match.groups())).isoformat()
    if field in NUMERIC_FIELDS:
        number = decimal_value(text)
        if field in {"gross_weight", "net_weight"}:
            if unit not in {"g", "kg"}:
                raise ValueError("Unknown weight unit")
            number *= {"g": Decimal("0.001"), "kg": Decimal("1")}[unit]
        elif field in {"length", "width", "height"}:
            if unit not in {"mm", "cm", "m"}:
                raise ValueError("Unknown dimension unit")
            number *= {"mm": Decimal("0.1"), "cm": Decimal("1"), "m": Decimal("100")}[unit]
        elif field in {"quantity", "packing_quantity", "package_count"} and unit is not None and unit not in QUANTITY_UNITS:
            raise ValueError("Unknown quantity unit")
        return decimal_text(number)
    return text


def convert_quantity(value: str, source: str, target: str, pieces_per_carton: str | None) -> str:
    if source not in QUANTITY_UNITS or target not in QUANTITY_UNITS:
        raise ValueError("Unknown quantity unit")
    number = decimal_value(value)
    if QUANTITY_UNITS[source] != QUANTITY_UNITS[target]:
        if pieces_per_carton is None:
            raise ValueError("Explicit packing relationship required")
        ratio = decimal_value(pieces_per_carton)
        if ratio <= 0:
            raise ValueError("Packing ratio must be positive")
        number = number * ratio if QUANTITY_UNITS[source] == "carton" else number / ratio
    return decimal_text(number)


def comparable_amounts(currency_a: str | None, currency_b: str | None, basis_a: str | None, basis_b: str | None) -> bool:
    known_bases = {"EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"}
    return bool(currency_a in {"USD", "CNY"} and basis_a in known_bases and currency_a == currency_b and basis_a == basis_b)
