import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { MessageSquare, X } from "lucide-react"
import { useRef, useState } from "react"

import { ConversationsService, PendingChangesService, UsageService, type ChangeResult, type DraftView, type PendingChangeView, type QuoteSnapshotView, type ToolView } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet"

const categories: Record<string, string> = {
  model_unavailable: "模型未配置、未选定或未授权", model_timeout: "模型请求超时，用量未知，未自动重试",
  budget_paused: "模型预算暂停，本地报价和审核仍可用", usage_unknown: "模型用量未知，保留预留，未自动重试",
  invalid_output: "模型输出无效", invalid_tool: "模型工具参数被拒绝", tool_limit: "已达6轮工具上限，任务尚未完成",
  source_changed: "来源版本已变化，历史结果不能作为当前事实", interrupted: "后台请求已中断，请主动发起新请求",
  source_conflict: "来源版本冲突，请重新预览", model_credentials: "模型凭证无效", unsupported_answer: "回答缺少有效业务证据",
}
const names: Record<string, string> = { quote: "查询报价", "read-audit": "读取审核", "request-audit": "发起本地审核", "read-tracking": "读取模拟轨迹", "read-drafts": "读取草稿", "preview-change": "修改预览" }

function errorText(error: unknown) {
  return error instanceof AxiosError && typeof error.response?.data?.detail === "string"
    ? error.response.data.detail : "请求失败，请检查状态后主动重试"
}

function ToolCard({ tool, refresh }: { tool: ToolView; refresh: (result: ChangeResult) => Promise<void> }) {
  const [saved, setSaved] = useState(false)
  const confirm = useMutation({
    mutationFn: (id: string) => PendingChangesService.confirmPendingChange({ body: { pending_change_id: id } }),
    onSuccess: async ({ data }) => { setSaved(true); await refresh(data) },
  })
  const preview = tool.name === "preview-change" && tool.result ? tool.result as PendingChangeView : null
  const quote = tool.name === "quote" && tool.result ? tool.result as QuoteSnapshotView : null
  const drafts = tool.name === "read-drafts" && tool.result ? tool.result as { available: boolean; drafts: DraftView[] } : null
  return <article className="assistant-card space-y-2 rounded-lg border p-4" id={`tool-${tool.id}`}>
    <h3 className="font-medium">{names[tool.name]} · {tool.status === "completed" ? "已完成" : "执行中或中断，未自动重放"}</h3>
    <p className="text-sm">{tool.is_current ? "来源当前" : "历史结果，来源已变化"} · 轮次 {tool.round}</p>
    {quote && <><p>模拟报价 · CNY</p>{quote.calculations.map(c => <p key={c.channel_id}>{c.channel_name} · ¥{c.total} · {c.days_min}—{c.days_max}天</p>)}</>}
    {preview && <>
      <p>对象 {preview.target_type} · {preview.target_id} · 版本 {preview.expected_version}</p>
      <p>有效期15分钟，来源版本变化需重新预览</p>
      <p>到期 {new Date(preview.expires_at).toLocaleString("zh-CN")}</p>
      <details><summary className="min-h-11 cursor-pointer">查看原值与新值</summary><pre className="whitespace-pre-wrap break-all text-sm">{JSON.stringify({ 原值: preview.old_value, 新值: preview.new_value }, null, 2)}</pre></details>
      <p>失效范围 {preview.invalidation.join("、")}</p>
      <Button disabled={confirm.isPending || saved} onClick={() => confirm.mutate(preview.id)}>确认修改</Button>
      {saved && <p role="status">修改已保存，相关报价需重算</p>}
      {confirm.isError && <p role="alert" className="text-red-700">{errorText(confirm.error)}。过期或版本冲突须重新预览</p>}
    </>}
    {tool.name === "read-drafts" && (tool.status !== "completed" ? <p>草稿读取失败或未完成，无可用结果</p>
      : !drafts ? <p>草稿读取未返回结果</p>
      : !drafts.available ? <p>草稿服务不可用</p>
      : drafts.drafts.length === 0 ? <p>未返回持久草稿</p>
      : drafts.drafts.map(draft => <div key={draft.id} className="space-y-1 border-t pt-2">
        <p>{tool.is_current && draft.is_current ? "当前草稿证据" : "历史草稿证据"} · {draft.language} · {draft.origin === "user" ? "用户编辑" : "模型原文"} · 版本 {draft.version}</p>
        <p className="break-all text-sm">草稿 {draft.id} · 作业 {draft.job_id} · 预警 {draft.alert_id} · 版本 {draft.alert_version} / {draft.tracking_version}</p>
        <p className="whitespace-pre-wrap break-words">{draft.text}</p>
      </div>))}
    {!quote && !preview && tool.name !== "read-drafts" && tool.result && <pre className="whitespace-pre-wrap break-all text-sm">{JSON.stringify(tool.result, null, 2)}</pre>}
  </article>
}

export function AssistantPanel({ shipmentId }: { shipmentId: string }) {
  const [open, setOpen] = useState(false)
  const [message, setMessage] = useState("")
  const request = useRef<{ message: string; id: string } | null>(null)
  const createId = useRef(crypto.randomUUID())
  const cache = useQueryClient()
  const key = ["conversations", shipmentId]
  const history = useQuery({ queryKey: key, queryFn: () => ConversationsService.listConversations({ path: { shipment_id: shipmentId } }),
    enabled: open, refetchInterval: open ? 1000 : false })
  const usage = useQuery({ queryKey: ["assistant-usage"], queryFn: () => UsageService.readUsage(), enabled: open })
  const conversations = history.data?.data
  const conversation = conversations?.[0]
  const busy = conversation?.turns.some(t => t.status === "queued" || t.status === "running")
  const refresh = async () => {
    await cache.invalidateQueries({ queryKey: key })
    await cache.invalidateQueries({ queryKey: ["shipment", shipmentId] })
    await cache.invalidateQueries({ queryKey: ["shipment-revisions", shipmentId] })
    await cache.invalidateQueries({ queryKey: ["quotes", shipmentId] })
    await cache.invalidateQueries({ queryKey: ["assistant-usage"] })
  }
  const refreshConfirmed = async (result: ChangeResult) => {
    const keys: string[][] = [key]
    if (result.target_type === "document") {
      keys.push(["documents", shipmentId], ["revisions", result.target_id], ["matches", shipmentId])
    } else {
      keys.push(["shipment", shipmentId], ["shipment-revisions", shipmentId], ["shipments"], ["matches", shipmentId])
    }
    if (result.invalidation.includes("audits")) keys.push(["audits", shipmentId])
    if (result.invalidation.includes("quotes")) keys.push(["quotes", shipmentId])
    if (result.invalidation.includes("selection")) keys.push(["tracking", shipmentId])
    await Promise.all(keys.map(queryKey => cache.invalidateQueries({ queryKey })))
  }
  const send = useMutation({
    mutationFn: async () => {
      let id = conversation?.id
      if (!id) {
        const created = await ConversationsService.createConversation({ path: { shipment_id: shipmentId }, body: { request_id: createId.current } })
        id = created.data.id
      }
      if (!request.current || request.current.message !== message) request.current = { message, id: crypto.randomUUID() }
      return ConversationsService.createTurn({ path: { conversation_id: id }, body: { message, request_id: request.current.id } })
    },
    onSuccess: async () => { setMessage(""); request.current = null; await refresh() },
  })
  return <Sheet open={open} onOpenChange={setOpen}>
    <SheetTrigger asChild><Button><MessageSquare aria-hidden="true" />打开任务助手</Button></SheetTrigger>
    <SheetContent className="assistant-surface w-full overflow-y-auto bg-white text-black sm:max-w-lg [&>button:last-child]:hidden">
      <div className="flex items-center justify-between p-4"><SheetTitle>任务助手</SheetTitle><Button aria-label="关闭助手" onClick={() => setOpen(false)}><X aria-hidden="true" /></Button></div>
      <div className="space-y-4 px-4 pb-4">
        <p className="text-sm">仅当前任务的报价、审核、模拟轨迹、草稿查询和修改预览。不支持发送、支付或购买。确认只通过按钮，预览15分钟有效。</p>
        <p className="text-sm">预算为人民币估算，非服务商账单硬上限。剩余 {usage.data?.data.remaining ?? "待加载"} 元</p>
        <p className="text-sm">模型暂停时仍可在任务页面使用本地报价和审核</p>
        {history.isError && <p role="alert">会话加载失败</p>}
        {conversation?.turns.map(turn => <section key={turn.id} className="assistant-card space-y-3 rounded-lg border border-blue-200 p-3">
          <p className="font-medium">{turn.message}</p>
          <p>{turn.status === "queued" ? "排队中" : turn.status === "running" ? "处理中" : turn.status === "completed" ? "本轮已完成" : "本轮未完成"}</p>
          {!turn.is_current && <p>历史轮次，来源已变化</p>}
          {turn.error_category && <p role="alert" className="text-red-700">{categories[turn.error_category] ?? turn.error_category}</p>}
          {turn.answer && <p className="whitespace-pre-wrap">{turn.answer}</p>}
          {turn.citations.map(id => <a className="inline-flex min-h-11 items-center text-blue-700" href={`#tool-${id}`} key={id}>查看事实来源</a>)}
          {turn.tools.map(tool => <ToolCard key={tool.id} tool={tool} refresh={refreshConfirmed} />)}
        </section>)}
        <form className="space-y-3" onSubmit={event => { event.preventDefault(); send.mutate() }}>
          <label htmlFor={`assistant-message-${shipmentId}`}>助手消息</label>
          <Input id={`assistant-message-${shipmentId}`} value={message} onChange={event => setMessage(event.target.value)} maxLength={12000} />
          <Button type="submit" disabled={!message.trim() || send.isPending || busy || history.isPending}>发送请求</Button>
          {send.isError && <p role="alert" className="text-red-700">{errorText(send.error)}</p>}
        </form>
      </div>
    </SheetContent>
  </Sheet>
}
