import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useState } from "react"

import { ShipmentsService } from "@/client"
import { AssistantPanel } from "@/components/Assistant/AssistantPanel"
import { QuotePanel } from "@/components/Quotes/QuotePanel"
import { TrackingPanel } from "@/components/Tracking/TrackingPanel"
import { UploadPanel } from "@/components/Documents/UploadPanel"
import { AuditPanel } from "@/components/Documents/AuditPanel"
import { exitShipment, ShipmentForm } from "@/components/Shipments/ShipmentForm"
import { Button } from "@/components/ui/button"

export const Route = createFileRoute("/_layout/shipments/$shipmentId")({
  component: ShipmentDetail,
})

function ShipmentDetail() {
  const { shipmentId } = Route.useParams()
  const [editing, setEditing] = useState(false)
  const cache = useQueryClient()
  const query = useQuery({
    queryKey: ["shipment", shipmentId],
    queryFn: () =>
      ShipmentsService.getShipment({ path: { shipment_id: shipmentId } }),
  })
  const history = useQuery({
    queryKey: ["shipment-revisions", shipmentId],
    queryFn: () =>
      ShipmentsService.shipmentHistory({ path: { shipment_id: shipmentId } }),
  })
  const shipment = query.data?.data
  return (
    <div className="shipment-surface space-y-6">
      <Link
        className="inline-flex min-h-11 items-center text-blue-700"
        to="/shipments"
      >
        返回任务列表
      </Link>
      {query.isPending && <p>加载中</p>}
      {query.isError && <p role="alert">任务不存在或无法访问</p>}
      {shipment &&
        (editing ? (
          <ShipmentForm
            initial={shipment}
            onCancel={() => setEditing(false)}
            onSaved={(saved) => {
              cache.setQueryData(["shipment", shipmentId], {
                ...query.data,
                data: saved,
              })
              void cache.invalidateQueries({
                queryKey: ["shipment-revisions", shipmentId],
              })
              void cache.invalidateQueries({ queryKey: ["shipments"] })
              setEditing(false)
            }}
          />
        ) : (
          <div className="shipment-mode space-y-6">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="break-all text-2xl font-semibold">
                {shipment.order_reference}
              </h1>
              <span>版本 {shipment.version}</span>
              <AssistantPanel shipmentId={shipment.id} />
              <Button
                onClick={(event) =>
                  exitShipment(
                    event.currentTarget.closest(".shipment-mode")!,
                    () => setEditing(true),
                  )
                }
              >
                编辑任务
              </Button>
            </div>
            <dl className="grid gap-3 break-words md:grid-cols-2">
              {Object.entries({
                起运地址: shipment.origin_address,
                起运国家: shipment.origin_country,
                目的地地址: shipment.destination_address,
                目的地国家: shipment.destination_country,
                目的地邮编: shipment.destination_postcode,
                发件人: shipment.sender,
                收件人: shipment.recipient,
                期望运输天数: shipment.expected_days,
                货物类别: shipment.cargo_category,
                贸易条款: shipment.trade_terms,
              }).map(([label, value]) => (
                <div key={label}>
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <p>商品金额 USD {Number(shipment.total_amount).toFixed(2)}</p>
            <QuotePanel shipmentId={shipment.id} version={shipment.version} />
            <TrackingPanel shipmentId={shipment.id} version={shipment.version} />
            <UploadPanel shipmentId={shipment.id} />
            <AuditPanel shipmentId={shipment.id} />
            <section className="space-y-3">
              <h2 className="text-xl font-semibold">商品</h2>
              {shipment.items.map((row) => (
                <div key={row.id} className="break-words rounded-lg border p-4">
                  {row.sku} · {row.name_cn} · {row.name_en}
                  <p>
                    {row.quantity} {row.unit} · 单价 USD {row.unit_price}
                  </p>
                </div>
              ))}
            </section>
            <section className="space-y-3">
              <h2 className="text-xl font-semibold">包裹与装箱</h2>
              {shipment.packages.map((row) => (
                <div key={row.id} className="rounded-lg border p-4">
                  <h3>包裹 {row.reference}</h3>
                  <p>
                    {row.length_cm} × {row.width_cm} × {row.height_cm} cm
                  </p>
                  <p>{row.actual_weight_kg} kg</p>
                  {shipment.allocations
                    .filter((a) => a.package_id === row.id)
                    .map((a) => (
                      <p key={a.id}>
                        {a.sku} · 装箱数量 {a.quantity}
                      </p>
                    ))}
                </div>
              ))}
            </section>
            <section className="space-y-3">
              <h2 className="text-xl font-semibold">修改历史</h2>
              {history.isError && <p role="alert">修订加载失败</p>}
              {history.data?.data.map((revision) => (
                <div
                  className="break-all rounded-lg border p-4"
                  key={revision.id}
                >
                  <p>修订至版本 {revision.version}</p>
                  <p>修改者 {revision.actor_id}</p>
                  <p>{new Date(revision.created_at).toLocaleString("zh-CN")}</p>
                </div>
              ))}
            </section>
          </div>
        ))}
    </div>
  )
}
