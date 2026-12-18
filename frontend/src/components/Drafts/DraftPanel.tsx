import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { Copy, FilePenLine } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { DraftsService, JobsService, type DraftView, type NotificationConfirmationView, type TrackingView } from "@/client"
import { Button } from "@/components/ui/button"

function Editor({ draft, latest, refresh }: { draft: DraftView; latest: boolean; refresh: () => Promise<void> }) {
  const [text, setText] = useState(draft.text)
  const [copied, setCopied] = useState(false)
  const displayedText = latest ? text : draft.text
  const edit = useMutation({
    mutationFn: () => DraftsService.editDraft({ path: { draft_id: draft.id }, body: { expected_version: draft.version, text } }),
    onSuccess: refresh,
  })
  const copy = useMutation({ mutationFn: () => navigator.clipboard.writeText(displayedText), onSuccess: () => setCopied(true) })
  return <article className="assistant-card space-y-2 rounded border p-3">
    <p>{draft.is_current ? "当前草稿" : "历史草稿 · 来源已过期"} · {draft.language} · 预警版本 {draft.alert_version} · 轨迹版本 {draft.tracking_version}</p>
    <p>{draft.origin === "user" ? "用户编辑" : "模型原文"} · 版本 {draft.version}</p>
    <textarea aria-label="草稿文本" className="min-h-32 w-full rounded border p-2 text-base" value={displayedText} readOnly={!latest} onChange={e => { setText(e.target.value); setCopied(false) }} />
    <div className="flex flex-wrap gap-2">
      <Button disabled={!latest || edit.isPending || !text.trim() || text === draft.text} onClick={() => edit.mutate()}><FilePenLine />保存编辑</Button>
      <Button onClick={() => copy.mutate()}><Copy />复制草稿</Button>
    </div>
    {copied && <p role="status">已复制，未发送</p>}
    {copy.isError && <p role="alert">复制失败，请手动选择文本复制</p>}
    {edit.isError && <p role="alert">编辑失败或版本已变化，请刷新草稿</p>}
  </article>
}

const failures: Record<string, string> = {
  model_unavailable: "模型未配置、未获授权或不可用",
  budget_paused: "模型预算暂停，已有草稿仍可查看",
  usage_unknown: "用量未知，保留预算预留，不会自动重试",
  model_timeout: "模型超时，用量可能未知，不会自动重试",
  model_credentials: "模型认证失败",
  invalid_output: "输出结构、事实来源或安全边界校验失败",
  source_changed: "预警或轨迹已变化，请重新查看并确认",
  owner_inactive: "账号或登录授权已失效",
  heartbeat_lost: "作业已中断，不会自动重试",
}

export function DraftPanel({ shipmentId, version, tracking, onPendingChange }: { shipmentId: string; version: number; tracking: TrackingView; onPendingChange: (pending: boolean) => void }) {
  const cache = useQueryClient()
  const [language, setLanguage] = useState<"zh" | "en">("zh")
  const [confirmation, setConfirmation] = useState<NotificationConfirmationView | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const request = useRef<{ request_id: string; regenerate: boolean } | null>(null)
  const key = ["drafts", shipmentId, version, tracking.tracking_version]
  const drafts = useQuery({ queryKey: key, queryFn: () => DraftsService.listDrafts({ path: { shipment_id: shipmentId } }) })
  const refresh = async () => {
    await Promise.all([
      cache.invalidateQueries({ queryKey: ["drafts", shipmentId] }),
      cache.invalidateQueries({ queryKey: ["tracking", shipmentId] }),
    ])
  }
  const job = useQuery({ queryKey: ["draft-job", jobId], enabled: !!jobId,
    queryFn: () => JobsService.readJob({ path: { job_id: jobId! } }),
    refetchInterval: q => q.state.data?.data && ["succeeded", "failed", "interrupted"].includes(q.state.data.data.status) ? false : 1000,
  })
  const status = job.data?.data
  const pending = !!jobId && (!status || ["pending", "running"].includes(status.status))
  useEffect(() => { if (status && !["pending", "running"].includes(status.status)) void cache.invalidateQueries({ queryKey: ["drafts", shipmentId] }) }, [status?.status, cache, shipmentId])
  const confirm = useMutation({
    mutationFn: (alert: TrackingView["alerts"][number]) => DraftsService.confirmNotification({ path: { alert_id: alert.id }, body: { alert_version: alert.version, tracking_version: tracking.tracking_version, language } }),
    onSuccess: r => { setConfirmation(r.data); setJobId(null); request.current = null; generate.reset() },
  })
  const generate = useMutation({
    mutationFn: (regenerate: boolean) => {
      if (!request.current) request.current = { request_id: crypto.randomUUID(), regenerate }
      return DraftsService.requestDraft({ path: { confirmation_id: confirmation!.id }, body: request.current })
    },
    onSuccess: r => { setJobId(r.data.id); request.current = null },
    onError: error => {
      if (error instanceof AxiosError && error.response && error.response.status >= 400 && error.response.status < 500 && error.response.status !== 408) {
        request.current = null
      }
    },
  })
  const locked = pending || confirm.isPending || generate.isPending || request.current !== null
  useEffect(() => { onPendingChange(locked); return () => onPendingChange(false) }, [locked, onPendingChange])
  const valid = confirmation && confirmation.tracking_version === tracking.tracking_version && confirmation.language === language
  const error = confirm.error || generate.error
  const message = error instanceof AxiosError && typeof error.response?.data?.detail === "string" ? error.response.data.detail : "请求失败，请刷新当前状态或重试相同操作"
  return <section aria-label="通知草稿" className="assistant-card space-y-3 rounded-lg border bg-white p-4 text-black">
    <h2 className="text-xl font-semibold">通知草稿</h2>
    <p>合成模拟 · 仅草稿，不会发送</p>
    <p className="text-sm">未确认不会调用模型。首次语言和显式重新生成分别计用量；切换语言不自动生成。真实模型安全语义验收待完成。</p>
    <label className="flex flex-wrap items-center gap-2">通知语言<select aria-label="通知语言" className="rounded border p-2" value={language} disabled={locked} onChange={e => { setLanguage(e.target.value as "zh" | "en"); setConfirmation(null); setJobId(null) }}><option value="zh">中文</option><option value="en">English</option></select></label>
    {tracking.alerts.filter(a => !a.closed_at && !a.corrected_at).map(alert => <div key={alert.id} className="assistant-card space-y-2 rounded border p-3"><p>{alert.kind === "reported" ? "已报告异常" : "推测风险"} · {alert.reason} · 预警版本 {alert.version}</p><Button disabled={locked} onClick={() => confirm.mutate(alert)}>确认此预警需要通知</Button></div>)}
    {confirmation && <p>已确认 {confirmation.language} · 预警 {confirmation.alert_id} · 版本 {confirmation.alert_version} / {confirmation.tracking_version}{!valid && " · 来源已过期"}</p>}
    <div className="flex flex-wrap gap-2"><Button disabled={(!valid && request.current === null) || pending || generate.isPending} onClick={() => generate.mutate(false)}>生成{language === "en" ? "英文" : "中文"}草稿</Button><Button disabled={!valid || locked || !status || !["succeeded", "failed", "interrupted"].includes(status.status)} onClick={() => generate.mutate(true)}>显式重新生成 · 新用量</Button><Button disabled={pending} onClick={() => void refresh()}>刷新草稿</Button></div>
    {error && <p role="alert">{message}</p>}
    {pending && <p role="status">{status?.status === "running" ? "生成中" : "排队中"} · 来源与语言已锁定</p>}
    {status?.error_category && <p role="alert">{failures[status.error_category] ?? status.error_category}</p>}
    {job.isError && <p role="alert">作业状态读取失败，不会自动重新生成</p>}
    {drafts.isError && <p role="alert">草稿加载失败</p>}
    {drafts.data?.data.map(draft => <Editor key={draft.id} draft={draft} latest={!drafts.data.data.some(other => other.job_id === draft.job_id && other.version > draft.version)} refresh={refresh} />)}
  </section>
}
