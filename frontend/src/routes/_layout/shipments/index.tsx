import { useQuery } from "@tanstack/react-query"
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { useState } from "react"

import { ShipmentsService } from "@/client"
import { ImportPanel } from "@/components/Imports/ImportPanel"
import { CasePicker } from "@/components/Shipments/CasePicker"
import { exitShipment, ShipmentForm } from "@/components/Shipments/ShipmentForm"
import { Button } from "@/components/ui/button"

export const Route = createFileRoute("/_layout/shipments/")({
  component: Shipments,
})

function Shipments() {
  const [creating, setCreating] = useState(false)
  const [copying, setCopying] = useState(false)
  const navigate = useNavigate()
  const query = useQuery({
    queryKey: ["shipments"],
    queryFn: () => ShipmentsService.listShipments(),
  })
  return (
    <div className="shipment-surface space-y-6">
      {creating ? (
        <ShipmentForm
          onCancel={() => setCreating(false)}
          onSaved={(saved) => {
            void navigate({
              to: "/shipments/$shipmentId",
              params: { shipmentId: saved.id },
            })
          }}
        />
      ) : (
        <div className="shipment-mode space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="text-2xl font-semibold">发货任务</h1>
            <Button
              disabled={copying}
              onClick={(event) =>
                exitShipment(
                  event.currentTarget.closest(".shipment-mode")!,
                  () => setCreating(true),
                )
              }
            >
              创建任务
            </Button>
          </div>
          <ImportPanel />
          <CasePicker
            onCopyingChange={setCopying}
            onCopied={(saved) => {
              void navigate({
                to: "/shipments/$shipmentId",
                params: { shipmentId: saved.id },
              })
            }}
          />
          {query.isPending && <p>加载中</p>}
          {query.isError && <p role="alert">任务加载失败，请刷新重试</p>}
          {query.data?.data.length === 0 && <p>暂无发货任务</p>}
          <div className="grid gap-3">
            {query.data?.data.map((shipment) => (
              <Link
                className="block min-h-11 break-all rounded-lg border p-4"
                key={shipment.id}
                to="/shipments/$shipmentId"
                params={{ shipmentId: shipment.id }}
                aria-label={shipment.order_reference}
              >
                <span className="font-semibold text-blue-700">
                  {shipment.order_reference}
                </span>
                <p>
                  {shipment.destination_country} · {shipment.packages.length}{" "}
                  个包裹 · 版本 {shipment.version}
                </p>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
