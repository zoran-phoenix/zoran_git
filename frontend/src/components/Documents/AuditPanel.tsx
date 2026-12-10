import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AxiosError } from "axios"
import { Check, FileSearch } from "lucide-react"
import { useEffect, useState } from "react"
import { AuditsService, DocumentsService, ShipmentsService, type DocumentView, type ExtractedField, type ExtractionRevisionView, type RevisionPatch } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { EvidenceViewer } from "./EvidenceViewer"
import { exitShipment } from "@/components/Shipments/ShipmentForm"

const states: Record<string, string> = { passed: "通过", difference: "差异", needs_review: "待复核", not_applicable: "不适用", not_executed: "未执行" }
const initial = (): RevisionPatch => ({ fields: {}, details: [] })

function failure(error: Error | null) {
  if (error instanceof AxiosError && typeof error.response?.data?.detail === "string") return error.response.data.detail
  if (error instanceof AxiosError && Array.isArray(error.response?.data?.detail)) return error.response.data.detail.map((d: { loc: string[], msg: string }) => `${d.loc.join(" / ")}: ${d.msg}`).join("；")
  return "保存失败，请检查字段、单位及版本后重试"
}

function RevisionEditor({ document, shipmentId }: { document: DocumentView, shipmentId: string }) {
  const cache = useQueryClient()
  const history = useQuery({ queryKey: ["revisions", document.id], queryFn: () => AuditsService.readRevisions({ path: { document_id: document.id } }) })
  const shipment = useQuery({ queryKey: ["shipment", shipmentId], queryFn: () => ShipmentsService.getShipment({ path: { shipment_id: shipmentId } }) })
  const matches = useQuery({ queryKey: ["matches", shipmentId], queryFn: () => AuditsService.readMatches({ path: { shipment_id: shipmentId } }) })
  const [patch, setPatch] = useState<RevisionPatch>(initial)
  const [selected, setSelected] = useState<ExtractedField>()
  const [detailIds, setDetailIds] = useState<string[]>([])
  const [itemId, setItemId] = useState("")
  const revisions = history.data?.data
  const latest = revisions && revisions[revisions.length - 1]
  useEffect(() => { if (latest) setPatch({ fields: latest.fields, details: latest.details }) }, [latest?.id])
  const invalidate = () => { for (const key of [["revisions", document.id], ["documents", shipmentId], ["audits", shipmentId], ["matches", shipmentId]]) void cache.invalidateQueries({ queryKey: key }) }
  const save = useMutation({ mutationFn: () => AuditsService.saveDocumentRevision({ path: { document_id: document.id }, body: { expected_version: document.version, patch } }), onSuccess: invalidate })
  const propose = useMutation({ mutationFn: () => {
    if (!latest || !shipment.data?.data) throw new Error("请先保存提取修订")
    return AuditsService.proposeDocumentMatch({ path: { document_id: document.id }, body: { revision_id: latest.id, shipment_version: shipment.data.data.version, detail_ids: detailIds, item_id: itemId } })
  }, onSuccess: invalidate })
  const suggest = useMutation({ mutationFn: () => {
    if (!latest || !shipment.data?.data) throw new Error("请先保存提取修订")
    return AuditsService.suggestDocumentMatches({ path: { document_id: document.id }, body: { revision_id: latest.id, shipment_version: shipment.data.data.version, request_id: crypto.randomUUID() } })
  }, onSuccess: invalidate })
  const confirm = useMutation({ mutationFn: (match: { id: string, version: number }) => AuditsService.confirmDocumentMatch({ path: { match_id: match.id }, body: { expected_version: match.version } }), onSuccess: invalidate })
  const updateField = (name: string, field: ExtractedField, detail?: string) => {
    if (detail) setPatch(p => ({ ...p, details: p.details.map(d => d.id === detail ? { ...d, fields: { ...d.fields, [name]: field } } : d) }))
    else setPatch(p => ({ ...p, fields: { ...p.fields, [name]: field } }))
  }
  const fieldInput = (name: string, field: ExtractedField, detail?: string) => <div className="flex flex-wrap items-center gap-2" key={name}>
    <label>{detail ? `${detail} / ` : ""}{name}<Input aria-label={`字段值 ${detail ? `${detail} ` : ""}${name}`} value={field.raw_value} onFocus={() => setSelected(field)} onChange={e => updateField(name, { ...field, raw_value: e.target.value }, detail)} /></label>
    <label>单位<Input aria-label={`单位 ${detail ? `${detail} ` : ""}${name}`} value={field.unit === null ? "" : field.unit} onChange={e => updateField(name, { ...field, unit: e.target.value === "" ? null : e.target.value }, detail)} /></label>
    <Button variant="outline" onClick={() => setSelected(field)}>定位证据</Button>
  </div>
  const unknown = (): ExtractedField => ({ raw_value: "", normalized_value: "", unit: null, confidence: null, evidence: { kind: "unknown", reason: "人工录入，原文位置未知" } })
  const [newName, setNewName] = useState("total_amount")
  return <div className="document-original space-y-4 rounded border p-3">
    <p>单证版本 {document.version} · {latest ? `修订版本 ${latest.version}` : "尚无提取，允许对照原件人工录入"}</p>
    <p>保存只修订单证，不修改发货任务；必须绑定当前单证版本确认</p>
    {Object.entries(patch.fields).map(([name, field]) => fieldInput(name, field))}
    <label>新增字段名<Input aria-label="新增字段名" value={newName} onChange={e => setNewName(e.target.value)} /></label>
    <Button variant="outline" onClick={() => setPatch(p => ({ ...p, fields: { ...p.fields, [newName]: unknown() } }))}>添加字段</Button>
    {patch.details.map(detail => <div className="space-y-2 border p-2" key={detail.id}>
      <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={detailIds.includes(detail.id)} onChange={e => setDetailIds(ids => e.target.checked ? [...ids, detail.id] : ids.filter(id => id !== detail.id))} />匹配明细 {detail.id}</label>
      {Object.entries(detail.fields).map(([name, field]) => fieldInput(name, field, detail.id))}
      <Button variant="outline" onClick={() => setPatch(p => ({ ...p, details: p.details.map(d => d.id === detail.id ? { ...d, fields: { ...d.fields, [newName]: unknown() } } : d) }))}>为此明细添加字段</Button>
    </div>)}
    <Button variant="outline" onClick={() => setPatch(p => ({ ...p, details: [...p.details, { id: crypto.randomUUID(), fields: {} }] }))}>添加商品明细</Button>
    <EvidenceViewer documentId={document.id} field={selected} />
    <Button disabled={save.isPending} onClick={() => save.mutate()}><Check />保存并确认单证版本 {document.version}</Button>
    <p>模型仅提供建议与依据，需按钮确认；未配置或未授权时可人工关联</p>
    <Button variant="outline" disabled={!latest || suggest.isPending} onClick={() => suggest.mutate()}>获取模型匹配建议</Button>
    <label>任务商品<select className="min-h-11 border text-base" aria-label="任务商品" value={itemId} onChange={e => setItemId(e.target.value)}><option value="">请选择</option>{shipment.data?.data?.items.map(item => <option key={item.id} value={item.id}>{item.sku} · {item.name_cn}</option>)}</select></label>
    <Button variant="outline" disabled={!itemId || !detailIds.length || !latest || propose.isPending} onClick={() => propose.mutate()}>保存人工关联待确认</Button>
    {matches.data?.data?.filter(m => m.document_id === document.id && m.revision_id === latest?.id).map(m => <div key={m.id}><p>匹配版本 {m.version} · 任务版本 {m.shipment_version} · 修订 {m.revision_id} · 明细 {m.detail_ids.join(", ")} · 目标 {shipment.data?.data?.items.find(item => item.id === m.item_id)?.sku} · {shipment.data?.data?.items.find(item => item.id === m.item_id)?.name_cn} · {m.rationale} · {m.confirmed ? "已确认" : "待确认"}</p>{!m.confirmed && <Button disabled={confirm.isPending} onClick={() => confirm.mutate(m)}>确认匹配版本 {m.version}</Button>}</div>)}
    {(save.error || propose.error || confirm.error || suggest.error) && <p role="alert">{failure(save.error || propose.error || confirm.error || suggest.error)}</p>}
    <details><summary className="min-h-11 cursor-pointer">原始提取与修订历史</summary>{revisions?.map((rev: ExtractionRevisionView) => <pre className="overflow-x-auto text-sm" key={rev.id}>{JSON.stringify(rev, null, 2)}</pre>)}</details>
  </div>
}

export function AuditPanel({ shipmentId }: { shipmentId: string }) {
  const cache = useQueryClient()
  const [profile, setProfile] = useState<"small_parcel" | "four_documents">("small_parcel")
  const [documentId, setDocumentId] = useState<string>()
  const [findingEvidence, setFindingEvidence] = useState<{ documentId: string, path: string, field: ExtractedField }>()
  const documents = useQuery({ queryKey: ["documents", shipmentId], queryFn: () => DocumentsService.getDocuments({ path: { shipment_id: shipmentId } }) })
  const reports = useQuery({ queryKey: ["audits", shipmentId], queryFn: () => AuditsService.readAudits({ path: { shipment_id: shipmentId } }) })
  const run = useMutation({ mutationFn: () => AuditsService.runDocumentAudit({ path: { shipment_id: shipmentId }, query: { profile } }), onSuccess: () => { void cache.invalidateQueries({ queryKey: ["audits", shipmentId] }) } })
  return <section aria-label="完整性与一致性审核" className="document-surface space-y-4 rounded border bg-white p-4 text-black">
    <h2 className="text-xl font-semibold"><FileSearch className="inline" /> 完整性与一致性审核</h2>
    <p>仅检查完整性与一致性，不代表清关或监管合规</p>
    <label>审核场景<select aria-label="审核场景" className="min-h-11 border text-base" value={profile} onChange={e => setProfile(e.target.value as typeof profile)}><option value="small_parcel">小包 发票与装箱单</option><option value="four_documents">专项 提单、装箱单、报关单、发票</option></select></label>
    <Button disabled={run.isPending} onClick={() => run.mutate()}>运行本地审核</Button>
    {(run.error || reports.error) && <p role="alert">{failure(run.error || reports.error)}</p>}
    {documents.data?.data?.filter(d => d.profile === profile).map(document => <div key={document.id} className="space-y-3"><Button variant="outline" onClick={event => {
      const editor = event.currentTarget.parentElement?.querySelector<HTMLElement>(".document-original")
      if (editor) exitShipment(editor, () => setDocumentId(undefined))
      else setDocumentId(document.id)
    }}>人工复核 {document.original_name}</Button>{documentId === document.id && <RevisionEditor document={document} shipmentId={shipmentId} />}</div>)}
    {findingEvidence && <div role="group" aria-label="问题证据定位" className="document-status space-y-2"><p>单证 {findingEvidence.documentId} · 字段 {findingEvidence.path}</p><EvidenceViewer key={findingEvidence.documentId} documentId={findingEvidence.documentId} field={findingEvidence.field} /></div>}
    {reports.data?.data?.filter(r => r.profile === profile).map(report => <article className="document-status space-y-2 border p-3" key={report.id}><h3>{report.is_current ? "当前报告" : "历史报告 已过期"}</h3><p>规则 {report.rule_version} · 输入 {JSON.stringify(report.input_versions)}</p>{report.findings.map((finding, i) => <details key={i}><summary className="min-h-11 cursor-pointer">{states[finding.status]} · {finding.rule}</summary><p>{finding.explanation}</p><pre className="overflow-x-auto text-sm">{JSON.stringify({ values: finding.values, evidence: finding.evidence }, null, 2)}</pre>{finding.evidence.map((e, index) => {
      const evidence = e as { document_id: string, field_path: string, raw_value: string, normalized_value: string, unit: string | null, kind: "tokens" | "cell" | "unknown", page?: number, token_ids?: string[], sheet?: string, cell?: string, reason?: string }
      if (!evidence.document_id || !evidence.field_path) return <p key={index}>历史证据无单证身份，请重审</p>
      const source = evidence.kind === "tokens" ? { kind: evidence.kind, page: evidence.page!, token_ids: evidence.token_ids! } : evidence.kind === "cell" ? { kind: evidence.kind, sheet: evidence.sheet!, cell: evidence.cell! } : { kind: evidence.kind, reason: evidence.reason! }
      return <Button className="h-auto max-w-full whitespace-normal break-all text-left" variant="outline" key={index} onClick={() => setFindingEvidence({ documentId: evidence.document_id, path: evidence.field_path, field: { raw_value: evidence.raw_value, normalized_value: evidence.normalized_value, unit: evidence.unit, confidence: null, evidence: source } })}>定位 {evidence.document_id} {evidence.field_path}</Button>
    })}</details>)}</article>)}
  </section>
}
