import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Link } from "@tanstack/react-router"
import { Download, FileSpreadsheet, Upload } from "lucide-react"
import { useRef, useState } from "react"

import { ImportsService, type ImportPreview, type ImportResult } from "@/client"
import { Button } from "@/components/ui/button"

function errorMessage(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
  return typeof detail === "string" ? detail : "请求失败，请检查文件后重试"
}

export function ImportPanel() {
  const queryClient = useQueryClient()
  const statusRef = useRef<HTMLDivElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const download = useMutation({
    mutationFn: async () => {
      const response = await ImportsService.downloadTemplate({ responseType: "blob" })
      const url = URL.createObjectURL(response.data as Blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = "shipment-v1.xlsx"
      anchor.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    },
    onError: (error) => setError(errorMessage(error)),
  })
  const preflight = useMutation({
    mutationFn: (selected: File) => ImportsService.preflight({ body: { file: selected } }),
    onSuccess: (response) => setPreview(response.data),
    onError: (error) => setError(errorMessage(error)),
  })
  const confirm = useMutation({
    // The click captures the server ID. Editing a file cannot change this request.
    mutationFn: (id: string) => ImportsService.confirm({ body: { preflight_id: id } }),
    onSuccess: (response) => {
      setResult(response.data)
      setPreview(null)
      void queryClient.invalidateQueries({ queryKey: ["shipments"] })
    },
    onError: (error) => setError(errorMessage(error)),
  })
  const pending = preflight.isPending || confirm.isPending
  return (
    <section aria-label="Excel 订单导入" className="import-surface space-y-4 rounded-lg border bg-white p-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><FileSpreadsheet aria-hidden="true" />Excel 订单导入</h2>
      <p>固定 v1 三表模板 · USD · 编号以文本保存 · 有错误时整批不导入</p>
      <Button variant="outline" disabled={download.isPending || pending} onClick={() => download.mutate()}><Download aria-hidden="true" />下载订单模板</Button>
      <label className="block space-y-2">
        <span>订单工作簿</span>
        <input className="block w-full min-w-0 rounded border p-2 text-base" type="file" accept=".xlsx" disabled={pending} onChange={(event) => {
          const selected = event.target.files?.item(0)
          const previous = statusRef.current
          if (previous && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
            previous.animate([{ opacity: 1, transform: "translateY(0)" }, { opacity: 0, transform: "translateY(-4px)" }], { duration: 150 })
          }
          setFile(selected === undefined ? null : selected)
          setPreview(null)
          setResult(null)
          setError(null)
        }} />
      </label>
      <Button disabled={!file || pending} onClick={() => {
        if (!file) return
        setError(null)
        setPreview(null)
        setResult(null)
        preflight.mutate(file)
      }}><Upload aria-hidden="true" />{preflight.isPending ? "正在预检" : "上传预检"}</Button>
      <div ref={statusRef} key={preview?.id ?? (result ? "result" : "empty")} className="import-status space-y-3 break-all" aria-live="polite">
        {error && <p role="alert" className="text-red-700">{error}</p>}
        {preview && <>
          <p className="text-sm">SHA256 {preview.file_hash}</p>
          {preview.errors.length > 0 ? <div role="alert" className="space-y-2 text-red-700">
            {preview.errors.map((issue, index) => <p key={`${issue.sheet}-${issue.row}-${issue.field}-${index}`}>{issue.sheet} · 第 {issue.row} 行 · {issue.field}：{issue.message}</p>)}
            <p>请修改文件后重新上传预检</p>
          </div> : <>
            <p>预检通过 · {preview.order_count} 笔订单</p>
            <Button disabled={pending} onClick={() => { setError(null); confirm.mutate(preview.id) }}>{confirm.isPending ? "正在确认" : `确认导入 ${preview.order_count} 笔订单`}</Button>
          </>}
        </>}
        {result && <>
          <p>已导入 {result.shipment_ids.length} 笔订单</p>
          <div className="flex flex-wrap gap-3">{result.shipment_ids.map((id, index) => <Link className="inline-flex items-center text-blue-700 underline" key={id} to="/shipments/$shipmentId" params={{ shipmentId: id }}>查看导入任务 {index + 1}</Link>)}</div>
        </>}
      </div>
    </section>
  )
}
