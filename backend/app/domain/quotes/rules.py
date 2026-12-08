import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, localcontext

from fastapi import HTTPException

from app.domain.quotes.schemas import PackageQuote, QuoteCalculation
from app.domain.shipments.schemas import ShipmentInput

RULE_VERSION = "demo-quotes-v1"


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    days_min: int
    days_max: int
    divisor: int
    max_weight: int
    max_side: int
    max_sum: int
    first: int
    additional: int
    handling: int


CHANNELS = (
    Channel("economy", "演示经济专线", 8, 12, 6000, 20, 100, 200, 55, 22, 5),
    Channel("standard", "演示标准专线", 5, 8, 6000, 30, 120, 240, 75, 28, 8),
    Channel("priority", "演示优先快递", 3, 5, 5000, 30, 120, 240, 110, 38, 10),
)


def quote_dependencies(data: ShipmentInput) -> dict:
    # Explicit pricing inputs; names, items and packing quantities do not price freight.
    fields = [
        "origin_address",
        "origin_country",
        "destination_address",
        "destination_country",
        "destination_postcode",
        "expected_days",
        "cargo_category",
        "currency",
    ]
    result = data.model_dump(mode="json", include=set(fields))
    result["packages"] = [
        {
            k: (str(v.normalize()) if isinstance(v, Decimal) else str(v))
            for k, v in p.model_dump(exclude={"reference"}).items()
        }
        for p in sorted(data.packages, key=lambda p: str(p.id))
    ]
    return result


def input_signature(data: ShipmentInput) -> str:
    with localcontext() as context:
        context.prec = 100
        return hashlib.sha256(
            json.dumps(
                quote_dependencies(data), sort_keys=True, ensure_ascii=False
            ).encode()
        ).hexdigest()


def recommend(quotes: list[QuoteCalculation]) -> QuoteCalculation | None:
    return next(
        iter(
            sorted(
                (q for q in quotes if q.eligible),
                key=lambda q: (q.total, q.days_max, q.channel_id),
            )
        ),
        None,
    )


def calculate_quotes(data: ShipmentInput) -> list[QuoteCalculation]:
    payload = data.model_dump(include=set(ShipmentInput.model_fields))
    payload["allocations"] = [
        a.model_dump(include={"id", "item_id", "package_id", "quantity"})
        for a in data.allocations
    ]
    data = ShipmentInput.model_validate(payload)
    if data.origin_country != "CN" or data.destination_country != "US":
        raise HTTPException(422, "模拟报价仅支持中国 CN 至美国 US 线路")
    if data.cargo_category != "普通货":
        raise HTTPException(422, "模拟报价仅支持普通货，不支持带电、液体、粉末或危险品")
    quotes = []
    with localcontext() as ctx:
        ctx.prec = 100  # Three 24-digit dimensions plus exact half-kilo ceiling.
        for channel in CHANNELS:
            packages = []
            reasons = []
            for p in data.packages:
                dimensions = [p.length_cm, p.width_cm, p.height_cm]
                volume = p.length_cm * p.width_cm * p.height_cm / channel.divisor
                weight = (max(p.actual_weight_kg, volume) * 2).to_integral_value(
                    rounding=ROUND_CEILING
                ) / 2
                excluded = []
                if weight > channel.max_weight:
                    excluded.append(f"计费重超过 {channel.max_weight} kg")
                if max(dimensions) > channel.max_side:
                    excluded.append(f"最长边超过 {channel.max_side} cm")
                if sum(dimensions) > channel.max_sum:
                    excluded.append(f"三边和超过 {channel.max_sum} cm")
                reasons.extend(f"包裹 {p.reference}：{r}" for r in excluded)
                steps = int(weight * 2 - 1)
                fee = Decimal(steps * channel.additional)
                packages.append(
                    PackageQuote(
                        package_id=p.id,
                        reference=p.reference,
                        actual_weight_kg=p.actual_weight_kg,
                        volumetric_weight_kg=volume,
                        chargeable_weight_kg=weight,
                        basis="体积重" if volume > p.actual_weight_kg else "实重",
                        first_fee=Decimal(channel.first),
                        additional_steps=steps,
                        additional_fee=fee,
                        handling_fee=Decimal(channel.handling),
                        total=(channel.first + fee + channel.handling).quantize(
                            Decimal(".01"), rounding=ROUND_HALF_UP
                        ),
                        reasons=excluded,
                    )
                )
            if channel.days_max > data.expected_days:
                reasons.append(
                    f"时效上限 {channel.days_max} 天超过期望 {data.expected_days} 天"
                )
            quotes.append(
                QuoteCalculation(
                    channel_id=channel.id,
                    channel_name=channel.name,
                    days_min=channel.days_min,
                    days_max=channel.days_max,
                    divisor=channel.divisor,
                    packages=packages,
                    total=sum((p.total for p in packages), Decimal("0.00")),
                    eligible=not reasons,
                    reasons=reasons,
                )
            )
    return sorted(quotes, key=lambda q: (q.total, q.days_max, q.channel_id))
