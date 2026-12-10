"""Deterministic completeness and consistency only; no model or regulatory decisions."""

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.domain.audits.schemas import AuditFinding, AuditInput
from app.domain.documents.normalization import comparable_amounts

TYPES = ("invoice", "packing_list", "bill_of_lading", "customs_declaration")


def run_audit(data: AuditInput) -> list[AuditFinding]:
    findings = []

    def add(rule, status, explanation, values=None, fields=()):
        fields = list(fields)
        if status == "passed" and any(f.evidence.kind == "unknown" for f in fields):
            status = "needs_review"
            explanation += "；参与值证据未知，不能声称通过"
        findings.append(
            AuditFinding(
                rule=rule,
                status=status,
                severity="error"
                if status == "difference"
                else "warning"
                if status in {"needs_review", "not_executed"}
                else "info",
                values={} if values is None else values,
                evidence=[f.evidence.model_dump() for f in fields],
                explanation=explanation,
            )
        )

    required = TYPES if data.profile == "four_documents" else TYPES[:2]
    for kind in TYPES:
        revisions = [r for r in data.revisions if r.document_type == kind]
        add(
            f"{kind}.presence",
            "not_applicable"
            if kind not in required
            else "difference"
            if not revisions
            else "needs_review"
            if len(revisions) > 1
            else "passed",
            "按场景检查所需单证；多份同类单证需人工选择",
            {"count": len(revisions)},
        )
    for rev in data.revisions:
        kind = rev.document_type
        prefix = kind
        missing = rev.missing_required()
        unknown = rev.review_fields()
        add(
            f"{prefix}.required",
            "needs_review" if missing or unknown else "passed",
            "必填及证据完整性",
            {"missing": missing, "unknown": unknown},
            rev.fields.values(),
        )
        if kind in {"packing_list", "bill_of_lading"}:
            add(f"{prefix}.amount", "not_applicable", "此类型不要求商品金额")
        else:
            arithmetic(rev, add)
            amount(rev, data.shipment, add)
        weight = rev.fields.get("gross_weight")
        if kind != "invoice":
            count = rev.fields.get("package_count")
            if count is None or data.shipment is None:
                add(f"{prefix}.package_count", "needs_review", "缺少件箱数或任务基准")
            elif count.unit not in {"carton", "箱"}:
                add(
                    f"{prefix}.package_count",
                    "needs_review",
                    "件箱单位不明确，不能直接比较包裹数",
                    fields=[count],
                )
            else:
                expected_count = len(data.shipment.packages)
                add(
                    f"{prefix}.package_count",
                    "passed"
                    if Decimal(count.normalized_value) == expected_count
                    else "difference",
                    "按明确箱数比较任务包裹数",
                    {"document": count.normalized_value, "shipment": expected_count},
                    [count],
                )
        if kind == "invoice":
            add(f"{prefix}.weight", "not_applicable", "发票不要求毛重")
        elif weight is None or data.shipment is None:
            add(f"{prefix}.weight", "needs_review", "缺少毛重或任务基准")
        else:
            expected = sum(
                (p.actual_weight_kg for p in data.shipment.packages), Decimal(0)
            )
            add(
                f"{prefix}.weight",
                "passed"
                if Decimal(weight.normalized_value) == expected
                else "difference",
                "统一 kg 比较毛重",
                {"document": weight.normalized_value, "shipment": str(expected)},
                [weight],
            )
        if kind == "bill_of_lading":
            add(f"{prefix}.items", "not_applicable", "提单件箱数不强制对应商品件数")
        else:
            items(rev, data, add)
    return findings


def arithmetic(rev, add):
    required = {"quantity", "unit_price", "line_amount"}
    total = rev.fields.get("total_amount")
    operands = [f for d in rev.details for n, f in d.fields.items() if n in required]
    if (
        total is None
        or not rev.details
        or any(required - d.fields.keys() for d in rev.details)
    ):
        add(
            f"{rev.document_type}.arithmetic",
            "needs_review",
            "缺少算术输入，未补零",
            fields=operands,
        )
        return
    with localcontext() as context:
        context.prec = max(64, sum(len(f.normalized_value) for f in operands) + 8)
        calculated = [
            (
                Decimal(d.fields["quantity"].normalized_value)
                * Decimal(d.fields["unit_price"].normalized_value)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for d in rev.details
        ]
        declared = [
            Decimal(d.fields["line_amount"].normalized_value) for d in rev.details
        ]
        computed = sum(calculated, Decimal(0))
        different = any(
            abs(a - b) >= Decimal("0.01")
            for a, b in zip(calculated, declared, strict=True)
        ) or abs(computed - Decimal(total.normalized_value)) >= Decimal("0.01")
    add(
        f"{rev.document_type}.arithmetic",
        "difference" if different else "passed",
        "每行 ROUND_HALF_UP 到分后求和，差异达到 0.01 报告",
        {
            "calculated_lines": list(map(str, calculated)),
            "declared_lines": list(map(str, declared)),
            "calculated": str(computed),
            "declared": total.normalized_value,
        },
        [*operands, total],
    )


def amount(rev, shipment, add):
    currency, basis, total = (
        rev.fields.get(n) for n in ("currency", "trade_basis", "total_amount")
    )
    if shipment is None or currency is None:
        add(f"{rev.document_type}.currency", "needs_review", "缺少任务或币种")
        add(f"{rev.document_type}.amount", "needs_review", "金额比较输入不全")
        return
    same = currency.normalized_value == shipment.currency
    add(
        f"{rev.document_type}.currency",
        "passed" if same else "difference",
        "币种直接比较，不换汇",
        {"document": currency.normalized_value, "shipment": shipment.currency},
        [currency],
    )
    comparable = basis is not None and comparable_amounts(
        currency.normalized_value,
        shipment.currency,
        basis.normalized_value,
        shipment.trade_terms,
    )
    status = (
        "needs_review"
        if not comparable or total is None
        else "difference"
        if abs(Decimal(total.normalized_value) - shipment.total_amount)
        >= Decimal("0.01")
        else "passed"
    )
    add(
        f"{rev.document_type}.amount",
        status,
        "仅在同币种且明确相同贸易口径时比较",
        {
            "shipment": str(shipment.total_amount),
            "document": None if total is None else total.normalized_value,
        },
        [f for f in (currency, basis, total) if f is not None],
    )


def items(rev, data, add):
    prefix = rev.document_type
    if data.shipment is None:
        add(f"{prefix}.items", "not_executed", "缺少任务或已确认匹配")
        return
    matches = [
        m
        for m in data.matches
        if m.document_id == rev.document_id
        and m.revision_id == rev.id
        and m.shipment_version == data.shipment.version
        and m.confirmed
    ]
    covered = Counter(d for m in matches for d in m.detail_ids)
    ids = {d.id for d in rev.details}
    task_codes = {item.sku for item in data.shipment.items}
    codes = Counter(
        d.fields["sku"].normalized_value for d in rev.details if "sku" in d.fields
    )
    duplicates = [code for code, count in codes.items() if count > 1]
    if duplicates:
        packages = [d.fields.get("package_number") for d in rev.details]
        split = (
            prefix == "packing_list"
            and all(p is not None for p in packages)
            and len(
                {
                    (
                        d.fields["sku"].normalized_value,
                        d.fields["package_number"].normalized_value,
                    )
                    for d in rev.details
                    if "sku" in d.fields
                }
            )
            == len(rev.details)
        )
        if not split:
            add(
                f"{prefix}.items",
                "needs_review",
                "重复编码无法唯一对应，不按行强配",
                {"duplicate": duplicates},
            )
            return
    extra = [
        d.fields["sku"].normalized_value
        for d in rev.details
        if "sku" in d.fields and d.fields["sku"].normalized_value not in task_codes
    ]
    if extra:
        add(
            f"{prefix}.items",
            "difference",
            "存在任务外明确编码的额外商品",
            {"extra": extra},
        )
        return
    if not ids or set(covered) != ids or any(n != 1 for n in covered.values()):
        add(
            f"{prefix}.items",
            "not_executed",
            "商品关系未确认、重复或有额外明细，不按行强配",
            {"unmatched": sorted(ids - set(covered))},
        )
        return
    by_id = {d.id: d for d in rev.details}
    targets = {i.id: i for i in data.shipment.items}
    matched = {m.item_id for m in matches}
    if matched != set(targets):
        add(
            f"{prefix}.items",
            "difference",
            "存在漏项或额外商品",
            {"missing": [str(i) for i in set(targets) - matched]},
        )
    else:
        add(f"{prefix}.items", "passed", "已确认对应关系覆盖全部商品")
    for item_id in matched & set(targets):
        item = targets[item_id]
        rows = [by_id[d] for m in matches if m.item_id == item_id for d in m.detail_ids]
        quantity_name = "packing_quantity" if prefix == "packing_list" else "quantity"
        fields = [d.fields.get(quantity_name) for d in rows]
        units = [d.fields.get("unit") for d in rows]
        if any(f is None for f in fields) or any(
            u is None or u.normalized_value != item.unit for u in units
        ):
            add(
                f"{prefix}.quantity:{item.sku}",
                "needs_review",
                "缺少数量或单位不可比，需要明确装箱换算关系",
            )
        else:
            total = sum((Decimal(f.normalized_value) for f in fields), Decimal(0))
            add(
                f"{prefix}.quantity:{item.sku}",
                "passed" if total == item.quantity else "difference",
                "多包裹按商品统一单位汇总",
                {"document": str(total), "shipment": str(item.quantity)},
                fields,
            )
        names = [d.fields.get("description") for d in rows]
        add(
            f"{prefix}.description:{item.sku}",
            "needs_review"
            if any(n is None for n in names)
            else "passed"
            if all(n.normalized_value in {item.name_cn, item.name_en} for n in names)
            else "difference",
            "对照任务中英文品名，不推断翻译相等",
            fields=[n for n in names if n is not None],
        )
