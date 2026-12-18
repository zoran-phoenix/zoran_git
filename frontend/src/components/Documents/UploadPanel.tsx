import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { useEffect, useState } from "react"

import { DocumentsService, JobsService, type DocumentView } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { exitShipment } from "@/components/Shipments/ShipmentForm"
import { EvidenceViewer } from "./EvidenceViewer"

type DocumentType = DocumentView["document_type"]
type Profile = DocumentView["profile"]

const labels: Record<string, string> = {
  pending: "排队中", running: "处理中", succeeded: "处理完成", failed: "处理失败", interrupted: "处理已中断",
  ocr: "解析与文字识别", structure: "结构化提取", audit: "规则审核",
  invoice: "商业发票", packing_list: "装箱单", bill_of_lading: "提单", customs_declaration: "报关单",
  heartbeat_lost: "执行器心跳丢失，请主动重试", owner_inactive: "账号已失效", source_changed: "输入版本已变化，请重新上传",
  parse_failed: "解析失败", model_unavailable: "模型尚不可用", model_timeout: "模型请求超时", invalid_output: "模型输出无效", budget_paused: "模型预算暂停", usage_unknown: "调用用量未知，重试可能产生额外费用",
}

function errorMessage(error: Error | null) {
  if (error instanceof AxiosError && typeof error.response?.data?.detail === "string") return error.response.data.detail
  return "操作失败，请重试"
}

function Original({ document }: { document: DocumentView }) {
  const [url, setUrl] = useState<string>()
  const [error, setError] = useState(false)
  useEffect(() => {
    let disposed = false
    let objectUrl: string | undefined
    DocumentsService.downloadOriginal({ path: { document_id: document.id }, responseType: "blob" }).then((response) => {
      if (disposed) return
      objectUrl = URL.createObjectURL(response.data as Blob)
      setUrl(objectUrl)
    }).catch(() => { if (!disposed) setError(true) })
    return () => { disposed = true; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [document.id])
  if (error) return <p role="alert">原件读取失败，请关闭后重试</p>
  if (!url) return <p role="status">原件加载中</p>
  return <div className="document-original space-y-3">
    <a className="inline-flex items-center text-blue-700" href={url} download={document.original_name}>下载原件</a>
    {document.media_type === "application/pdf" ? <iframe title="PDF 原文对照" className="h-[60vh] w-full border" src={url} /> : document.media_type.startsWith("image/") ? <img className="max-h-[60vh] max-w-full object-contain" alt="单证原文对照" src={url} /> : <EvidenceViewer documentId={document.id} />}
  </div>
}

export function UploadPanel({ shipmentId }: { shipmentId: string }) {
  const cache = useQueryClient()
  const key = ["documents", shipmentId]
  const [profile, setProfile] = useState<Profile>("small_parcel")
  const [type, setType] = useState<DocumentType>("invoice")
  const [file, setFile] = useState<File>()
  const [excel, setExcel] = useState(false)
  const [original, setOriginal] = useState<string>()
  const query = useQuery({ queryKey: key, queryFn: () => DocumentsService.getDocuments({ path: { shipment_id: shipmentId } }), refetchInterval: (query) => query.state.data?.data?.some((d) => ["pending", "running"].includes(d.job.status)) ? 1500 : false })
  const upload = useMutation({ mutationFn: () => {
    if (!file) throw new Error("请选择文件")
    const method = excel ? DocumentsService.uploadExcelDocument : DocumentsService.uploadDocument
    return method({ path: { shipment_id: shipmentId }, body: { upload: file, document_type: type, profile } })
  }, onSuccess: () => { for (const queryKey of [key, ["audits", shipmentId]]) void cache.invalidateQueries({ queryKey }) } })
  const download = useMutation({ mutationFn: async (documentType: DocumentType) => {
    const response = await DocumentsService.downloadDocumentTemplate({ path: { document_type: documentType }, responseType: "blob" })
    const url = URL.createObjectURL(response.data as Blob)
    const link = document.createElement("a")
    link.href = url
    link.download = documentType === "invoice" ? "invoice-v1.xlsx" : "packing-list-v1.xlsx"
    link.click()
    URL.revokeObjectURL(url)
  } })
  const retry = useMutation({ mutationFn: (jobId: string) => JobsService.retryProcessing({ path: { job_id: jobId } }), onSuccess: () => { void cache.invalidateQueries({ queryKey: key }) } })
  const types: DocumentType[] = profile === "small_parcel" ? ["invoice", "packing_list"] : ["bill_of_lading", "packing_list", "customs_declaration", "invoice"]
  return <section aria-label="单证上传与处理" className="document-surface space-y-4 rounded-lg border bg-white p-4 text-black">
    <h2 className="text-xl font-semibold">单证与原件</h2>
    <p>保留原件与阶段结果；模型不可用时可对照原文人工修订并运行本地审核</p>
    <div className="flex flex-wrap gap-3">
      <Button variant="outline" disabled={download.isPending} onClick={() => download.mutate("invoice")}>下载 invoice-v1</Button>
      <Button variant="outline" disabled={download.isPending} onClick={() => download.mutate("packing_list")}>下载 packing-list-v1</Button>
    </div>
    <label className="flex min-h-11 items-center gap-2"><input aria-label="固定 Excel 单证 v1" type="checkbox" disabled={upload.isPending} checked={excel} onChange={event => { setExcel(event.target.checked); setFile(undefined); setType("invoice"); upload.reset() }} />固定 Excel 单证 v1 · 直接解析，无 OCR 或模型</label>
    {excel && <p>单证 A1 为 invoice-v1 或 packing-list-v1；第 10 行起，D 数量，发票 E 单价 / F 行金额。金额填写最终数值，重量 kg，尺寸 cm。订单导入请使用订单模板入口。</p>}
    <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); upload.mutate() }}>
      <label className="grid gap-1">单证场景<select aria-label="单证场景" className="rounded border px-2" value={profile} onChange={(event) => { setProfile(event.target.value as Profile); setType("invoice") }}><option value="small_parcel">跨境小包</option><option value="four_documents">四类单证专项</option></select></label>
      <label className="grid gap-1">单证类型<select disabled={upload.isPending} aria-label="单证类型" className="rounded border px-2" value={type} onChange={(event) => { setType(event.target.value as DocumentType); upload.reset() }}>{(excel ? ["invoice", "packing_list"] : types).map((t) => <option key={t} value={t}>{labels[t]}</option>)}</select></label>
      <label className="grid min-w-0 gap-1">单证文件<Input key={String(excel)} disabled={upload.isPending} aria-label="单证文件" className="max-w-full" type="file" accept={excel ? ".xlsx" : ".pdf,.jpg,.jpeg,.png"} required onChange={(event) => { setFile(event.target.files?.[0]); upload.reset() }} /></label>
      <Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? "上传中" : excel ? "上传并解析 Excel" : "上传原件"}</Button>
    </form>
    <p className="text-sm">单文件 20 MiB · PDF 20 页 · 图片 25MP · Excel 解压 50 MiB、总数据 5000 行。仅固定发票与装箱单模板，不支持公式、宏、外链或加密。</p>
    {(upload.error || retry.error || download.error) && <p role="alert" className="text-red-700">{errorMessage(upload.error || retry.error || download.error)}</p>}
    {query.isError && <p role="alert">单证加载失败</p>}
    {query.isPending && <p>进度加载中</p>}
    {query.data?.data?.map((document) => <article className="document-status space-y-2 rounded border p-3" key={document.id}>
      <h3 className="break-all font-semibold">{document.original_name}</h3>
      <p>{document.profile === "small_parcel" ? "跨境小包" : "四类单证专项"} · {labels[document.document_type]}</p>
      <p className="document-status" key={document.job.status + document.job.stage} role="status">{labels[document.job.status]} · {labels[document.job.stage]} · 已完成 {document.job.completed_stages.length}/3 阶段</p>
      {!document.job.is_current && <p>历史输入版本，结果不会覆盖当前任务</p>}
      {document.job.error_category && <p className="text-red-700">{labels[document.job.error_category] ?? document.job.error_category}</p>}
      {document.job.completed_stages.length === 0 && <p>尚未完成识别或审核</p>}
      <div className="flex flex-wrap gap-3">
        <Button variant="outline" onClick={(event) => {
          const preview = event.currentTarget.closest("article")?.querySelector<HTMLElement>(".document-original")
          if (preview) exitShipment(preview, () => setOriginal(undefined))
          else setOriginal(document.id)
        }}>{original === document.id ? "关闭原文" : "对照原文"}</Button>
        {["failed", "interrupted"].includes(document.job.status) && document.job.is_current && <Button disabled={retry.isPending} onClick={() => retry.mutate(document.job.id)}>主动重试未完成阶段</Button>}
      </div>
      {original === document.id && <Original document={document} />}
    </article>)}
  </section>
}
