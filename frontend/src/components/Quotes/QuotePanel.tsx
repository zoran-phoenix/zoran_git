import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { useRef, useState } from "react"

import { QuotesService } from "@/client"
import { exitShipment } from "@/components/Shipments/ShipmentForm"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

export function QuotePanel({
  shipmentId,
  version,
}: {
  shipmentId: string
  version: number
}) {
  const cache = useQueryClient()
  const key = ["quotes", shipmentId, version]
  const [onlyEligible, setOnlyEligible] = useState(false)
  const [changingFilter, setChangingFilter] = useState(false)
  const results = useRef<HTMLDivElement>(null)
  const query = useQuery({
    queryKey: key,
    queryFn: () =>
      QuotesService.getQuotes({ path: { shipment_id: shipmentId } }),
  })
  const refresh = async () => {
    await cache.invalidateQueries({ queryKey: ["quotes", shipmentId] })
    await cache.invalidateQueries({ queryKey: ["tracking", shipmentId] })
  }
  const create = useMutation({
    mutationFn: () =>
      QuotesService.createQuote({ path: { shipment_id: shipmentId } }),
    onSuccess: refresh,
  })
  const select = useMutation({
    mutationFn: (data: { id: string; version: number; channel: string }) =>
      QuotesService.selectQuote({
        path: { quote_id: data.id },
        body: { expected_version: data.version, channel_id: data.channel },
      }),
    onSuccess: refresh,
    onError: refresh,
  })
  const error = create.error ?? select.error
  const message =
    error instanceof AxiosError &&
    typeof error.response?.data?.detail === "string"
      ? error.response.data.detail
      : "报价操作失败，请重试"
  return (
    <section aria-label="模拟报价" className="quote-surface space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-xl font-semibold">模拟报价</h2>
        <Badge variant="outline">模拟 · CNY · demo-quotes-v1</Badge>
      </div>
      <p className="text-sm text-muted-foreground">
        商品货值 USD，运费
        CNY，不做汇率转换。无需等待单证审核，模拟方案不代表可发运或真实交易。
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          disabled={create.isPending || select.isPending}
          onClick={() => create.mutate()}
        >
          生成模拟报价
        </Button>
        <Button
          variant="outline"
          disabled={changingFilter}
          onClick={() => {
            if (changingFilter) return
            if (!results.current) {
              setOnlyEligible(!onlyEligible)
              return
            }
            setChangingFilter(true)
            exitShipment(results.current, () => {
              setOnlyEligible(!onlyEligible)
              setChangingFilter(false)
            })
          }}
        >
          {onlyEligible ? "显示全部渠道" : "仅看符合方案"}
        </Button>
      </div>
      {error && (
        <p role="alert" className="text-red-700">
          {message}
        </p>
      )}
      {query.isPending && <p>报价加载中</p>}
      {query.isError && <p role="alert">报价记录加载失败</p>}
      {query.data?.data.length === 0 && <p>尚无报价，请生成模拟报价</p>}
      <div
        ref={results}
        key={`${onlyEligible}-${query.dataUpdatedAt}`}
        className="quote-results space-y-6"
      >
        {query.data?.data.map((snapshot, index) => (
          <section
            key={snapshot.id}
            className="space-y-3"
            aria-label={`报价记录 ${index + 1}`}
          >
            <p className="break-words text-sm">
              模拟 · {snapshot.currency} · 规则 {snapshot.rule_version} ·
              任务版本 {snapshot.shipment_version} · 报价输入版本{" "}
              {snapshot.input_version}
            </p>
            {snapshot.stale && (
              <p role="status" className="text-red-700">
                报价已过期，请重新报价
              </p>
            )}
            {snapshot.selection?.stale && (
              <p className="text-red-700">原整票方案已过期</p>
            )}
            {!snapshot.stale && !snapshot.recommended_channel_id && (
              <p>没有符合期望时效和包裹限制的方案</p>
            )}
            {snapshot.calculations
              .filter((q) => !onlyEligible || q.eligible)
              .map((q) => (
                <Card key={q.channel_id} data-testid={`quote-${q.channel_id}`}>
                  <CardHeader>
                    <CardTitle>{q.channel_name}</CardTitle>
                    <p>
                      模拟 CNY {q.total} · {q.days_min}–{q.days_max} 天
                    </p>
                    {!snapshot.stale &&
                      snapshot.recommended_channel_id === q.channel_id && (
                        <p className="text-blue-700">
                          推荐理由：满足期望时效的整票最低价，同价依次按时效上限与渠道编号排序
                        </p>
                      )}
                    {snapshot.selection?.channel_id === q.channel_id &&
                      !snapshot.selection.stale && (
                        <p className="text-blue-700">当前整票方案</p>
                      )}
                    {q.reasons.map((reason) => (
                      <p key={reason} className="text-red-700">
                        {reason}
                      </p>
                    ))}
                  </CardHeader>
                  <CardContent className="min-w-0 space-y-3">
                    <p className="text-sm">
                      体积除数 {q.divisor} · 各包独算 · 计费重向上进位至 0.5 kg
                    </p>
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>包裹</TableHead>
                          <TableHead>实重 kg</TableHead>
                          <TableHead>体积重 kg</TableHead>
                          <TableHead>计费重 kg / 依据</TableHead>
                          <TableHead>首重 + 续重 + 操作费 CNY</TableHead>
                          <TableHead>小计 CNY</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {q.packages.map((p) => (
                          <TableRow key={p.package_id}>
                            <TableCell>{p.reference}</TableCell>
                            <TableCell>{p.actual_weight_kg}</TableCell>
                            <TableCell>{p.volumetric_weight_kg}</TableCell>
                            <TableCell>
                              {p.chargeable_weight_kg} / {p.basis}
                            </TableCell>
                            <TableCell>
                              {p.first_fee} + {p.additional_fee}（
                              {p.additional_steps} 档）+ {p.handling_fee}
                            </TableCell>
                            <TableCell>{p.total}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    <Button
                      variant="outline"
                      disabled={
                        snapshot.stale ||
                        !q.eligible ||
                        select.isPending ||
                        create.isPending
                      }
                      onClick={() =>
                        select.mutate({
                          id: snapshot.id,
                          version: snapshot.input_version,
                          channel: q.channel_id,
                        })
                      }
                    >
                      选择整票渠道
                    </Button>
                  </CardContent>
                </Card>
              ))}
          </section>
        ))}
      </div>
    </section>
  )
}
