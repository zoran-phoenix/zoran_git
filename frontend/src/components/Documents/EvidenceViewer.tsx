import { useQuery } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { AuditsService, DocumentsService, type ExtractedField } from "@/client"

import { getDocument, GlobalWorkerOptions } from "pdfjs-dist"
import pdfWorker from "pdfjs-dist/build/pdf.worker.min.mjs?url"

GlobalWorkerOptions.workerSrc = pdfWorker

function PdfPage({ url, number }: { url: string, number: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    setError(false)
    const loading = getDocument(url)
    let disposed = false
    let rendering: { cancel: () => void } | undefined
    loading.promise.then(async pdf => {
      const page = await pdf.getPage(number)
      if (disposed || !canvas.current) return
      const viewport = page.getViewport({ scale: 1 })
      const node = canvas.current
      node.width = viewport.width
      node.height = viewport.height
      rendering = page.render({ canvas: node, viewport })
      await (rendering as ReturnType<typeof page.render>).promise
    }).catch(() => { if (!disposed) setError(true) })
    return () => { disposed = true; rendering?.cancel(); void loading.destroy() }
  }, [url, number])
  return <>{error && <p role="alert">PDF 页面渲染失败</p>}<canvas ref={canvas} className="max-h-[60vh] max-w-full" aria-label={`PDF 第 ${number} 页`} /></>
}

type Evidence = { ocr: null | { pages: { page: number, width: number, height: number, tokens: { id: string, text: string, bbox: number[] }[] }[] }, cells: Record<string, string>, media_type: string }

export function EvidenceViewer({ documentId, field }: { documentId: string, field?: ExtractedField }) {
  const query = useQuery({ queryKey: ["evidence", documentId], queryFn: () => AuditsService.readEvidence({ path: { document_id: documentId } }) })
  const data = query.data?.data as Evidence | undefined
  const source = field?.evidence
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    let disposed = false
    let blobUrl: string | undefined
    DocumentsService.downloadOriginal({ path: { document_id: documentId }, responseType: "blob" }).then(response => {
      if (disposed) return
      blobUrl = URL.createObjectURL(response.data as Blob)
      setUrl(blobUrl)
    }).catch(() => { if (!disposed) setUrl(undefined) })
    return () => { disposed = true; if (blobUrl) URL.revokeObjectURL(blobUrl) }
  }, [documentId])
  const page = source?.kind === "tokens" ? data?.ocr?.pages.find(p => p.page === source.page) : undefined
  return <div className="document-status space-y-2 border p-3" aria-label="字段证据">
    {url && data?.media_type.startsWith("image/") && <div className="relative inline-block max-w-full"><img className="max-h-[60vh] max-w-full" src={url} alt="字段原文区域对照" />{page && source?.kind === "tokens" && <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${page.width} ${page.height}`} preserveAspectRatio="none" aria-label="原文证据区域">{page.tokens.filter(token => source.token_ids.includes(token.id)).map(token => <rect key={token.id} x={token.bbox[0]} y={token.bbox[1]} width={token.bbox[2] - token.bbox[0]} height={token.bbox[3] - token.bbox[1]} fill="none" stroke="#1d4ed8" strokeWidth="3" />)}</svg>}</div>}
    {url && data?.media_type === "application/pdf" && <div className="relative inline-block max-w-full"><PdfPage url={url} number={source?.kind === "tokens" ? source.page : 1} />{page && source?.kind === "tokens" && <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${page.width} ${page.height}`} preserveAspectRatio="none" aria-label="原文证据区域">{page.tokens.filter(token => source.token_ids.includes(token.id)).map(token => <rect key={token.id} x={token.bbox[0]} y={token.bbox[1]} width={token.bbox[2] - token.bbox[0]} height={token.bbox[3] - token.bbox[1]} fill="none" stroke="#1d4ed8" strokeWidth="3" />)}</svg>}</div>}
    <p>置信度未知</p>
    {query.isError && <p role="alert">证据读取失败</p>}
    {(!source || source.kind === "unknown") && <p>证据位置未知{source?.kind === "unknown" ? `：${source.reason}` : "，请对照原件后人工录入"}</p>}
    {source?.kind === "tokens" && <div><p>PDF/图片第 {source.page} 页</p>{source.token_ids.map(id => {
      const token = data?.ocr?.pages.find(p => p.page === source.page)?.tokens.find(t => t.id === id)
      return <p key={id}>{token ? `${token.text} · bbox [${token.bbox.join(", ")}]` : "token 位置未知"}</p>
    })}</div>}
    {source?.kind === "cell" && <p>只读 {source.sheet}!{source.cell}：{data?.cells[`${source.sheet}!${source.cell}`] ?? "位置未知"}</p>}
    {data?.ocr && <details><summary className="min-h-11 cursor-pointer">只读 OCR 原文及区域</summary>{data.ocr.pages.map(page => <div key={page.page}><p>页 {page.page}</p>{page.tokens.map(token => <p key={token.id}>{token.id} · {token.text} · bbox [{token.bbox.join(", ")}]</p>)}</div>)}</details>}
    {data && Object.keys(data.cells).length > 0 && <div className="max-h-[60vh] overflow-auto"><table><caption>只读工作表单元格</caption><tbody>{Object.entries(data.cells).map(([cell, value]) => <tr key={cell} aria-current={source?.kind === "cell" && cell === `${source.sheet}!${source.cell}` ? "location" : undefined} className={source?.kind === "cell" && cell === `${source.sheet}!${source.cell}` ? "bg-blue-100" : undefined}><th>{cell}</th><td>{value}</td></tr>)}</tbody></table></div>}
  </div>
}
