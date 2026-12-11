"""Single paid-call gateway. Commit reservations before network I/O; never auto-retry."""

import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, select

from app.core.config import settings
from app.domain.budget.models import BudgetMonth, UsageReservation
from app.domain.budget.schemas import ReservationView, UsageSummary, UsageView
from app.domain.shipments.service import check_actor
from app.models import User

LIMIT = Decimal("40")
ENDPOINTS = {
    "deepseek": "https://api.deepseek.com",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
}
logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def current_month() -> str:
    return utc_now().astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m")


def estimate_input_tokens(serialized_input: str) -> int:
    # Pass the complete serialized messages/tools/schema, not only user text.
    if not serialized_input:
        raise ValueError("Complete nonempty model input required")
    return len(serialized_input.encode("utf-8"))


def model_configuration(configuration=settings) -> tuple:
    model_endpoint(configuration)
    prices = (
        configuration.MODEL_INPUT_CNY_PER_MILLION,
        configuration.MODEL_OUTPUT_CNY_PER_MILLION,
    )
    if (
        configuration.MODEL_PROVIDER not in ENDPOINTS
        or not configuration.MODEL_NAME
        or not configuration.MODEL_NAME.strip()
        or any(
            not isinstance(p, Decimal)
            or not p.is_finite()
            or p <= 0
            or p.as_tuple().exponent < -12
            or p >= Decimal("1e12")
            for p in prices
        )
        or type(configuration.MODEL_MAX_OUTPUT_TOKENS) is not int
        or not 0 < configuration.MODEL_MAX_OUTPUT_TOKENS <= 2147483647
        or type(configuration.MODEL_TIMEOUT_SECONDS) is not int
        or configuration.MODEL_TIMEOUT_SECONDS <= 0
    ):
        raise HTTPException(503, "模型或人民币价格未配置或无效")
    return configuration.MODEL_PROVIDER, configuration.MODEL_NAME, *prices


def model_endpoint(configuration=settings) -> str:
    provider = configuration.MODEL_PROVIDER
    if provider not in ENDPOINTS:
        raise HTTPException(503, "模型或人民币价格未配置或无效")
    workspace = configuration.BAILIAN_WORKSPACE_ID
    if provider == "qwen" and workspace not in (None, ""):
        if not isinstance(workspace, str) or not re.fullmatch(r"ws-[a-z0-9]{1,60}", workspace):
            raise HTTPException(503, "百炼工作空间 ID 无效")
        return f"https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    return ENDPOINTS[provider]


def cost(
    inputs: int, outputs: int, input_price: Decimal, output_price: Decimal
) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return (
            Decimal(inputs) * input_price + Decimal(outputs) * output_price
        ) / Decimal("1000000")


def total(*amounts: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return sum(amounts, Decimal("0"))


def lock_month(session: Session, month: str) -> BudgetMonth:
    session.execute(
        insert(BudgetMonth)
        .values(month=month, spent_estimate=Decimal("0"), reserved=Decimal("0"))
        .on_conflict_do_nothing(index_elements=["month"])
    )
    return session.get(BudgetMonth, month, populate_existing=True, with_for_update=True)


def usage_view(row: UsageReservation) -> UsageView:
    return UsageView.model_validate(row, from_attributes=True)


def reservation_view(row: UsageReservation) -> ReservationView:
    # Existing request IDs identify an already dispatched attempt, never permission to dispatch again.
    return ReservationView(
        id=row.id,
        month=row.month,
        is_approved=row.status == "reserved",
        reserved=row.reserved,
        pause_reason="usage_unknown" if row.status == "uncertain" else None,
        usage=usage_view(row),
    )


def reserve_usage(
    session: Session,
    actor: User,
    request_id: UUID,
    estimated_input_tokens: int,
    max_output_tokens: int,
    *, configuration=settings,
) -> ReservationView:
    check_actor(session, actor, lock=True)
    if not isinstance(request_id, UUID) or any(
        type(n) is not int or not 0 < n <= 2147483647
        for n in (estimated_input_tokens, max_output_tokens)
    ):
        raise HTTPException(422, "请求编号和 token 上限无效")
    existing = session.exec(
        select(UsageReservation).where(
            UsageReservation.owner_id == actor.id,
            UsageReservation.request_id == request_id,
        )
    ).first()
    if existing is not None:
        if (existing.estimated_input_tokens, existing.max_output_tokens) != (
            estimated_input_tokens,
            max_output_tokens,
        ):
            raise HTTPException(409, "请求编号已用于不同输入")
        result = reservation_view(existing)
        session.commit()
        return result
    provider, model, input_price, output_price = model_configuration(configuration)
    if max_output_tokens > configuration.MODEL_MAX_OUTPUT_TOKENS:
        raise HTTPException(422, "输出 token 超过配置上限")
    month = lock_month(session, current_month())
    amount = cost(estimated_input_tokens, max_output_tokens, input_price, output_price)
    if (
        month.pause_reason
        or total(month.spent_estimate, month.reserved, amount) > LIMIT
    ):
        reason = month.pause_reason or "budget_exhausted"
        session.commit()
        return ReservationView(
            id=None,
            month=month.month,
            is_approved=False,
            reserved=Decimal("0"),
            pause_reason=reason,
            usage=None,
        )
    row = UsageReservation(
        owner_id=actor.id,
        request_id=request_id,
        month=month.month,
        estimated_input_tokens=estimated_input_tokens,
        max_output_tokens=max_output_tokens,
        provider=provider,
        model=model,
        endpoint=model_endpoint(configuration),
        timeout_seconds=configuration.MODEL_TIMEOUT_SECONDS,
        input_price=input_price,
        output_price=output_price,
        reserved=amount,
    )
    month.reserved = total(month.reserved, amount)
    session.add_all([month, row])
    session.commit()
    logger.info("budget_reserved reservation_id=%s month=%s", row.id, row.month)
    return reservation_view(row)


def get_reservation(session: Session, actor: User, reservation_id: UUID) -> UsageView:
    check_actor(session, actor)
    row = session.exec(
        select(UsageReservation).where(
            UsageReservation.id == reservation_id, UsageReservation.owner_id == actor.id
        )
    ).first()
    if row is None:
        raise HTTPException(404, "用量记录不存在")
    return usage_view(row)


def settle_usage(
    session: Session,
    reservation_id: UUID,
    input_tokens: int | None,
    output_tokens: int | None,
) -> UsageView:
    return _settle(session, reservation_id, input_tokens, output_tokens, evidence=None)


def reconcile_usage(
    session: Session,
    reservation_id: UUID,
    input_tokens: int,
    output_tokens: int,
    *,
    evidence: str,
) -> UsageView:
    """Trusted operator/worker only: explicit provider evidence, never inferred from a timeout."""
    if (
        not isinstance(evidence, str)
        or not evidence.strip()
        or len(evidence) > 1000
        or input_tokens is None
        or output_tokens is None
    ):
        raise HTTPException(422, "主动核对需要服务商用量依据")
    return _settle(
        session, reservation_id, input_tokens, output_tokens, evidence=evidence
    )


def _settle(session, reservation_id, input_tokens, output_tokens, *, evidence):
    if any(
        n is not None and (type(n) is not int or not 0 <= n <= 2147483647)
        for n in (input_tokens, output_tokens)
    ):
        raise HTTPException(422, "实际 token 用量无效")
    candidate = session.get(UsageReservation, reservation_id)
    if candidate is None:
        raise HTTPException(404, "用量记录不存在")
    # All settlements acquire month → reservation; no owner lock or network I/O here.
    month = lock_month(session, candidate.month)
    row = session.get(
        UsageReservation, reservation_id, populate_existing=True, with_for_update=True
    )
    if row.status == "settled":
        if (row.input_tokens, row.output_tokens) != (input_tokens, output_tokens):
            raise HTTPException(409, "已结算用量不可改写")
    elif row.status == "uncertain" and evidence is None:
        pass
    elif input_tokens is None or output_tokens is None:
        row.status = "uncertain"
    else:
        actual = cost(input_tokens, output_tokens, row.input_price, row.output_price)
        if actual > row.reserved:
            month.pause_reason = "actual_exceeded_reserve"
        month.reserved = total(month.reserved, row.reserved.copy_negate())
        month.spent_estimate = total(month.spent_estimate, actual)
        row.reserved = Decimal("0")
        row.spent_estimate = actual
        row.input_tokens, row.output_tokens = input_tokens, output_tokens
        row.status, row.reconciliation_evidence = "settled", evidence
    session.add_all([month, row])
    session.commit()
    logger.info("budget_settlement reservation_id=%s status=%s", row.id, row.status)
    return usage_view(row)


def get_usage(session: Session, actor: User) -> UsageSummary:
    check_actor(session, actor)
    month_name = current_month()
    month = lock_month(session, month_name)
    reason = month.pause_reason
    if reason is None and total(month.spent_estimate, month.reserved) >= LIMIT:
        reason = "budget_exhausted"
    if reason is None:
        try:
            model_configuration()
        except HTTPException:
            reason = "model_unconfigured"
    calls = session.exec(
        select(UsageReservation)
        .where(UsageReservation.owner_id == actor.id)
        .order_by(UsageReservation.created_at.desc(), UsageReservation.id)
    ).all()
    summary = UsageSummary(
        month=month_name,
        limit=LIMIT,
        spent_estimate=month.spent_estimate,
        reserved=month.reserved,
        remaining=total(
            LIMIT, month.spent_estimate.copy_negate(), month.reserved.copy_negate()
        ),
        pause_reason=reason,
        calls=[usage_view(r) for r in calls],
    )
    session.commit()
    return summary
