import { useMutation } from "@tanstack/react-query"
import { useRef } from "react"

import { type ShipmentView, ShipmentsService } from "@/client"
import { exitShipment } from "@/components/Shipments/ShipmentForm"
import { Button } from "@/components/ui/button"

export function CasePicker({
  onCopied,
  onCopyingChange,
}: {
  onCopied: (saved: ShipmentView) => void
  onCopyingChange: (copying: boolean) => void
}) {
  const picker = useRef<HTMLElement>(null)
  const copy = useMutation({
    onMutate: () => onCopyingChange(true),
    mutationFn: () =>
      ShipmentsService.copyShipmentCase({ path: { case_id: "small-parcel" } }),
    onSuccess: ({ data }) => {
      const element = picker.current
      if (element) exitShipment(element, () => onCopied(data))
      else onCopied(data)
    },
    onError: () => onCopyingChange(false),
  })
  return (
    <section
      ref={picker}
      id="case-picker"
      className="shipment-mode space-y-3 rounded-lg border bg-white p-4 text-black"
      aria-label="合成小包案例"
    >
      <h2 className="font-semibold">合成案例，仅供演示</h2>
      <p>普通货小包 · 中国至美国 · 独立复制后可编辑</p>
      <Button
        type="button"
        className="bg-blue-700 text-white"
        disabled={copy.isPending || copy.isSuccess}
        onClick={() => copy.mutate()}
      >
        {copy.isPending ? "复制中" : "复制合成小包案例"}
      </Button>
      {copy.isError && (
        <p role="alert" className="text-red-700">
          案例复制失败，请重试
        </p>
      )}
    </section>
  )
}
