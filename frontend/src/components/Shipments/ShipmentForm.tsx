import { useMutation } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { useId, useRef, useState } from "react"
import { flushSync } from "react-dom"

import {
  type ShipmentInput,
  type ShipmentView,
  ShipmentsService,
} from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

const item = () => ({
  id: crypto.randomUUID(),
  sku: "",
  name_cn: "",
  name_en: "",
  unit: "",
  quantity: "",
  unit_price: "",
})
const parcel = () => ({
  id: crypto.randomUUID(),
  reference: "",
  length_cm: "",
  width_cm: "",
  height_cm: "",
  actual_weight_kg: "",
})
const allocation = () => ({
  id: crypto.randomUUID(),
  item_id: "",
  package_id: "",
  quantity: "",
})
const fields = {
  order_reference: "订单引用",
  origin_address: "起运地址",
  origin_country: "起运国家",
  destination_address: "目的地地址",
  destination_country: "目的地国家",
  destination_postcode: "目的地邮编",
  sender: "发件人",
  recipient: "收件人",
  expected_days: "期望运输天数",
  cargo_category: "货物类别",
  trade_terms: "贸易条款",
}
type Errors = Record<string, string>

export function exitShipment(element: HTMLElement, done: () => void) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    done()
    return
  }
  if (element.dataset.exiting) return
  element.dataset.exiting = "true"
  element.inert = true
  const animation = element.animate(
    [
      { opacity: 1, transform: "translateY(0) scale(1)" },
      { opacity: 0, transform: "translateY(4px) scale(.98)" },
    ],
    { duration: 180, easing: "ease-in", fill: "forwards" },
  )
  void animation.finished.then(done)
}

function Field({
  label,
  value,
  onChange,
  error,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  error?: string
}) {
  const id = useId()
  return (
    <div className="min-w-0 space-y-1">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}

export function ShipmentForm({
  initial: incoming,
  onSaved,
  onCancel,
}: {
  initial?: ShipmentView
  onSaved: (saved: ShipmentView) => void
  onCancel: () => void
}) {
  // Fields and optimistic version must retain the same original snapshot on refetch.
  const [initial] = useState(incoming)
  const form = useRef<HTMLFormElement>(null)
  const [exitingRows, setExitingRows] = useState(0)
  const removeRow = (element: HTMLElement, remove: () => void) => {
    if (element.dataset.exiting) return
    flushSync(() => setExitingRows((count) => count + 1))
    exitShipment(element, () => {
      remove()
      setExitingRows((count) => count - 1)
    })
  }
  const [header, setHeader] = useState(() =>
    Object.fromEntries(
      Object.keys(fields).map((key) => [
        key,
        initial ? String(initial[key as keyof typeof fields]) : "",
      ]),
    ),
  )
  const [items, setItems] = useState(() =>
    initial
      ? initial.items.map((row) => ({
          ...row,
          quantity: String(row.quantity),
          unit_price: String(row.unit_price),
        }))
      : [item()],
  )
  const [packages, setPackages] = useState(() =>
    initial
      ? initial.packages.map((row) => ({
          ...row,
          length_cm: String(row.length_cm),
          width_cm: String(row.width_cm),
          height_cm: String(row.height_cm),
          actual_weight_kg: String(row.actual_weight_kg),
        }))
      : [parcel()],
  )
  const [allocations, setAllocations] = useState(() =>
    initial
      ? initial.allocations.map(({ sku: _sku, ...row }) => ({
          ...row,
          quantity: String(row.quantity),
        }))
      : [allocation()],
  )
  const [errors, setErrors] = useState<Errors>({})
  const save = useMutation({
    mutationFn: async () => {
      const body = {
        ...header,
        expected_days: Number(header.expected_days),
        currency: "USD",
        items,
        packages,
        allocations,
      } as ShipmentInput
      return initial
        ? ShipmentsService.updateShipment({
            path: { shipment_id: initial.id },
            body: { ...body, expected_version: initial.version },
          })
        : ShipmentsService.createShipment({ body })
    },
    onSuccess: (response) =>
      exitShipment(form.current!, () => onSaved(response.data)),
    onError: (error: unknown) => {
      if (!(error instanceof AxiosError)) throw error
      const detail = error.response?.data?.detail
      if (Array.isArray(detail)) {
        setErrors(
          Object.fromEntries(
            detail.map((entry: { loc: (string | number)[]; msg: string }) => [
              entry.loc.slice(1).join("."),
              entry.msg.includes("装箱") ||
              entry.msg.includes("请选择") ||
              entry.msg.includes("重复")
                ? entry.msg.replace("Value error, ", "")
                : "请填写有效的必填值，数值必须为有限正数",
            ]),
          ),
        )
      } else
        setErrors({
          form: typeof detail === "string" ? detail : "保存失败，请重试",
        })
    },
  })
  return (
    <form
      ref={form}
      noValidate
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault()
        if (exitingRows > 0 || save.isPending) return
        setErrors({})
        save.mutate()
      }}
    >
      <h2 className="text-xl font-semibold">
        {initial ? "编辑任务" : "创建任务"}
      </h2>
      <div className="grid gap-4 md:grid-cols-2">
        {Object.entries(fields).map(([key, label]) => (
          <Field
            key={key}
            label={label}
            value={header[key]}
            onChange={(value) => setHeader({ ...header, [key]: value })}
            error={errors[key]}
          />
        ))}
        <p>商品币种 USD</p>
      </div>
      <section className="space-y-3">
        <h3 className="font-semibold">商品</h3>
        {items.map((row, i) => (
          <fieldset
            key={row.id}
            data-testid="item-row"
            className="grid gap-3 rounded-lg border p-4 md:grid-cols-3"
          >
            <legend>商品 {i + 1}</legend>
            {Object.entries({
              sku: "SKU",
              name_cn: "中文品名",
              name_en: "英文品名",
              unit: "单位",
              quantity: "数量",
              unit_price: "单价 USD",
            }).map(([key, label]) => (
              <Field
                key={key}
                label={label}
                value={row[key as keyof typeof row]}
                onChange={(value) =>
                  setItems(
                    items.map((r, n) => (n === i ? { ...r, [key]: value } : r)),
                  )
                }
                error={errors[`items.${i}.${key}`]}
              />
            ))}
            <Button
              type="button"
              variant="outline"
              onClick={(event) =>
                removeRow(event.currentTarget.closest("fieldset")!, () =>
                  setItems((current) => current.filter((r) => r.id !== row.id)),
                )
              }
            >
              移除商品 {i + 1}
            </Button>
          </fieldset>
        ))}
        <Button
          type="button"
          variant="outline"
          onClick={() => setItems([...items, item()])}
        >
          添加商品
        </Button>
        {errors.items && <p role="alert">{errors.items}</p>}
      </section>
      <section className="space-y-3">
        <h3 className="font-semibold">包裹</h3>
        {packages.map((row, i) => (
          <fieldset
            key={row.id}
            data-testid="package-row"
            className="grid gap-3 rounded-lg border p-4 md:grid-cols-3"
          >
            <legend>包裹 {i + 1}</legend>
            {Object.entries({
              reference: "包裹号",
              length_cm: "长 cm",
              width_cm: "宽 cm",
              height_cm: "高 cm",
              actual_weight_kg: "实重 kg",
            }).map(([key, label]) => (
              <Field
                key={key}
                label={label}
                value={row[key as keyof typeof row]}
                onChange={(value) =>
                  setPackages(
                    packages.map((r, n) =>
                      n === i ? { ...r, [key]: value } : r,
                    ),
                  )
                }
                error={errors[`packages.${i}.${key}`]}
              />
            ))}
            <Button
              type="button"
              variant="outline"
              onClick={(event) =>
                removeRow(event.currentTarget.closest("fieldset")!, () =>
                  setPackages((current) =>
                    current.filter((r) => r.id !== row.id),
                  ),
                )
              }
            >
              移除包裹 {i + 1}
            </Button>
          </fieldset>
        ))}
        <Button
          type="button"
          variant="outline"
          onClick={() => setPackages([...packages, parcel()])}
        >
          添加包裹
        </Button>
        {errors.packages && <p role="alert">{errors.packages}</p>}
      </section>
      <section className="space-y-3">
        <h3 className="font-semibold">装箱明细</h3>
        {allocations.map((row, i) => (
          <fieldset
            key={row.id}
            data-testid="allocation-row"
            className="grid gap-3 rounded-lg border p-4 md:grid-cols-3"
          >
            <legend>装箱行 {i + 1}</legend>
            {(["item_id", "package_id"] as const).map((key) => (
              <label key={key} className="space-y-1">
                {key === "item_id" ? "商品" : "包裹"}
                <select
                  aria-label={key === "item_id" ? "商品" : "包裹"}
                  className="block w-full rounded-md border bg-white px-3"
                  value={row[key]}
                  onChange={(event) =>
                    setAllocations(
                      allocations.map((r, n) =>
                        n === i ? { ...r, [key]: event.target.value } : r,
                      ),
                    )
                  }
                >
                  <option value="">请选择</option>
                  {(key === "item_id"
                    ? items.map((r) => ({ id: r.id, label: r.sku }))
                    : packages.map((r) => ({ id: r.id, label: r.reference }))
                  ).map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label}
                    </option>
                  ))}
                </select>
                {errors[`allocations.${i}.${key}`] && (
                  <p role="alert" className="text-sm text-red-700">
                    {errors[`allocations.${i}.${key}`]}
                  </p>
                )}
              </label>
            ))}
            <Field
              label="装箱数量"
              value={row.quantity}
              onChange={(value) =>
                setAllocations(
                  allocations.map((r, n) =>
                    n === i ? { ...r, quantity: value } : r,
                  ),
                )
              }
              error={errors[`allocations.${i}.quantity`]}
            />
            <Button
              type="button"
              variant="outline"
              onClick={(event) =>
                removeRow(event.currentTarget.closest("fieldset")!, () =>
                  setAllocations((current) =>
                    current.filter((r) => r.id !== row.id),
                  ),
                )
              }
            >
              移除装箱行 {i + 1}
            </Button>
          </fieldset>
        ))}
        <Button
          type="button"
          variant="outline"
          onClick={() => setAllocations([...allocations, allocation()])}
        >
          添加装箱行
        </Button>
        {errors.allocations && <p role="alert">{errors.allocations}</p>}
      </section>
      {errors.form && (
        <p role="alert" className="text-red-700">
          {errors.form}
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={save.isPending || exitingRows > 0}>
          保存任务
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => exitShipment(form.current!, onCancel)}
        >
          取消
        </Button>
      </div>
    </form>
  )
}
