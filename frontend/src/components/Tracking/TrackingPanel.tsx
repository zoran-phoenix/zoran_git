import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { useEffect, useRef, useState } from "react"

import { TrackingService } from "@/client"
import { exitShipment } from "@/components/Shipments/ShipmentForm"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { DraftPanel } from "@/components/Drafts/DraftPanel"

const statuses: Record<string, string> = {
  pending: "待发运",
  in_transit: "运输中",
  partially_delivered: "部分送达",
  delivered: "全部送达",
  dispatched: "已发运",
  clearance: "正常清关中",
  clearance_blocked: "清关受阻",
  clearance_released: "清关放行",
  out_for_delivery: "派送中",
  delivery_failed: "派送失败",
}
const shanghai = (value: string) =>
  new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(new Date(value))

export function TrackingPanel({
  shipmentId,
  version,
}: {
  shipmentId: string
  version: number
}) {
  const cache = useQueryClient()
  const [hours, setHours] = useState("24")
  const [transitioning, setTransitioning] = useState(false)
  const [draftPending, setDraftPending] = useState(false)
  const result = useRef<HTMLDivElement>(null)
  // Keep the same request after transport failure; retries cannot advance twice.
  const pending = useRef<{ hours: number; request_id: string } | null>(null)
  const key = ["tracking", shipmentId, version]
  const query = useQuery({
    queryKey: key,
    placeholderData: previous => previous?.data.shipment_id === shipmentId ? previous : undefined,
    queryFn: () =>
      TrackingService.getTracking({ path: { shipment_id: shipmentId } }),
  })
  const advance = useMutation({
    mutationFn: () => {
      if (!pending.current)
        pending.current = {
          hours: Number(hours),
          request_id: crypto.randomUUID(),
        }
      return TrackingService.advanceDemo({
        path: { shipment_id: shipmentId },
        body: pending.current,
      })
    },
    onSuccess: (response) => {
      pending.current = null
      const display = () => {
        cache.setQueryData(key, response)
        setTransitioning(false)
      }
      if (result.current) {
        setTransitioning(true)
        exitShipment(result.current, display)
      } else display()
    },
  })
  // A failed query with placeholder data must not discard an unknown draft request.
  const lastTracking = useRef(query.data)
  useEffect(() => { if (query.data) lastTracking.current = query.data }, [query.data])
  const retained = lastTracking.current?.data
  const data = query.data?.data ?? (retained?.shipment_id === shipmentId ? retained : undefined)
  const error = advance.error
  const message =
    error instanceof AxiosError &&
    typeof error.response?.data?.detail === "string"
      ? error.response.data.detail
      : "推进失败，请使用相同小时数重试"
  return (
    <section
      aria-label="模拟轨迹与预警"
      className="tracking-surface space-y-4 rounded-lg border bg-white p-4 text-black"
    >
      <h2 className="text-xl font-semibold">模拟轨迹与预警</h2>
      <p>合成模拟 · 规则 demo-v1 · 上海时间 UTC+8</p>
      <p className="text-sm">
        各包裹独立轨迹，仅展示已发生事件。无更新及超时仅表示推测风险。
      </p>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          advance.mutate()
        }}
      >
        <label className="space-y-1">
          推进小时数
          <Input
            aria-label="推进小时数"
            type="number"
            min="1"
            max="720"
            step="1"
            required
            value={hours}
            disabled={
              draftPending || advance.isPending || transitioning || pending.current !== null
            }
            onChange={(event) => setHours(event.target.value)}
          />
        </label>
        <Button type="submit" disabled={draftPending || advance.isPending || transitioning}>
          推进模拟时间
        </Button>
      </form>
      {error && (
        <p role="alert" className="text-red-700">
          {message}
        </p>
      )}
      {query.isError && <p role="alert">轨迹加载失败</p>}
      {data && (
        <div
          ref={result}
          key={data.tracking_version}
          className="tracking-result space-y-4 break-words"
        >
          <p>
            演示时间 {shanghai(data.demo_now)} · 轨迹版本{" "}
            {data.tracking_version}
          </p>
          <p>{statuses[data.shipment_status]}</p>
          <p>
            {data.delay_calculation === "available"
              ? "渠道时效可计算"
              : data.delay_calculation === "stale_selection"
                ? "渠道选择已过期，无法计算延误；已有预警保留"
                : "尚无有效渠道选择，无法计算延误"}
          </p>
          {data.packages.map((pkg) => (
            <article
              key={pkg.package_id}
              className="space-y-2 rounded-lg border p-3"
            >
              <h3>
                {pkg.reference} ·{" "}
                {pkg.status === "delivered" ? "包裹送达" : statuses[pkg.status]}
              </h3>
              <ol className="space-y-2">
                {data.events
                  .filter((e) => e.package_id === pkg.package_id)
                  .map((e) => (
                    <li key={e.id}>
                      <time>{shanghai(e.event_time)}</time> · {e.description}
                    </li>
                  ))}
              </ol>
            </article>
          ))}
          <h3 className="font-semibold">预警与恢复历史</h3>
          {data.alerts.length === 0 && <p>暂无预警</p>}
          {data.alerts.map((alert) => (
            <article
              key={alert.id}
              data-rule={alert.rule}
              data-active={alert.closed_at === null && alert.corrected_at === null}
              className={`space-y-1 rounded-lg border p-3 ${alert.closed_at || alert.corrected_at ? "text-slate-600" : "text-red-700"}`}
            >
              <p>{alert.kind === "reported" ? "已报告异常" : "推测风险"}</p>
              <p>{alert.reason}</p>
              <p>
                包裹{" "}
                {
                  data.packages.find((p) => p.package_id === alert.package_id)
                    ?.reference
                }
              </p>
              <p>
                依据{" "}
                {
                  data.events.find((e) => e.id === alert.source_event_id)
                    ?.description
                }{" "}
                · {alert.source_event_id}
              </p>
              <p>
                触发 {shanghai(alert.triggered_at)} · 更新{" "}
                {shanghai(alert.updated_at)}
              </p>
              <p>
                规则 {alert.rule_version} · {alert.rule} · 版本 {alert.version}
              </p>
              {alert.channel_id && (
                <p>
                  渠道 {alert.channel_id} · 报价依据 {alert.quote_id}
                </p>
              )}
              {alert.corrected_at && (
                <p>已更正 {shanghai(alert.corrected_at)} · 补录事实改变原轮次，保留原始依据，不代表已恢复</p>
              )}
              {!alert.corrected_at && alert.closed_at && (
                <p>
                  已恢复 {shanghai(alert.closed_at)} · 恢复依据{" "}
                  {alert.recovery_event_id}
                </p>
              )}
            </article>
          ))}
        </div>
      )}
      {data && <DraftPanel shipmentId={shipmentId} version={version} tracking={data} onPendingChange={setDraftPending} />}
    </section>
  )
}
