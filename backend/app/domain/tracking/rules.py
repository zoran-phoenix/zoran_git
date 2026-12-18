from datetime import timedelta

RULE_VERSION = "demo-v1"
NO_UPDATE_HOURS = 72
EXPLICIT = {
    "clearance_blocked": (
        {"clearance_released", "out_for_delivery", "delivered"},
        "承运商模拟事件报告清关受阻",
    ),
    "delivery_failed": (
        {"out_for_delivery", "delivered"},
        "承运商模拟事件报告派送失败",
    ),
}


def conditions(events, now, days_max):
    """Only visible events enter this deterministic rule function."""
    if not events or any(e.code == "delivered" for e in events):
        return {}
    result = {}
    for rule, (recoveries, reason) in EXPLICIT.items():
        relevant = [e for e in events if e.code == rule or e.code in recoveries]
        if relevant and relevant[-1].code == rule:
            result[rule] = ("reported", reason, relevant[-1], relevant[-1].event_time)
    latest = events[-1]
    if now > latest.event_time + timedelta(hours=NO_UPDATE_HOURS):
        result["no_update"] = (
            "suspected",
            f"最新有效事件超过{NO_UPDATE_HOURS}小时无更新，待关注，原因未知",
            latest,
            latest.event_time + timedelta(hours=NO_UPDATE_HOURS, microseconds=1),
        )
    dispatch = next((e for e in events if e.code == "dispatched"), None)
    if (
        days_max is not None
        and dispatch is not None
        and now > dispatch.event_time + timedelta(days=days_max)
    ):
        result["delay"] = (
            "suspected",
            f"发运超过当前所选渠道上限{days_max}天，疑似延误，未承诺到达时间",
            dispatch,
            dispatch.event_time + timedelta(days=days_max, microseconds=1),
        )
    return result
