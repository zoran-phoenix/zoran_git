import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"
import { execFileSync } from "node:child_process"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`离线修订审核与版本历史 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
    if (mobile) { await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: "reduce" }) }
    const login = async (email: string, password: string) => {
      const response = await request.post("/api/v1/login/access-token", { form: { username: email, password } })
      expect(response.status()).toBe(200)
      return { Authorization: `Bearer ${(await response.json()).access_token}` }
    }
    let admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
    const me = await (await request.get("/api/v1/users/me", { headers: admin })).json()
    if (me.must_change_password) {
      const temp = randomUUID()
      await request.patch("/api/v1/users/me/password", { headers: admin, data: { current_password: env.TEST_FIRST_SUPERUSER_PASSWORD, new_password: temp } })
      admin = await login(env.TEST_FIRST_SUPERUSER, temp)
      await request.patch("/api/v1/users/me/password", { headers: admin, data: { current_password: temp, new_password: env.TEST_FIRST_SUPERUSER_PASSWORD } })
      admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
    }
    const email = `audit-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post("/api/v1/users/", { headers: admin, data: { email, password: initial } })).status()).toBe(200)
    let headers = await login(email, initial)
    expect((await request.patch("/api/v1/users/me/password", { headers, data: { current_password: initial, new_password: password } })).status()).toBe(200)
    headers = await login(email, password)
    await page.goto("/login")
    await page.getByTestId("email-input").fill(email)
    await page.getByTestId("password-input").fill(password)
    await page.getByRole("button", { name: "登录", exact: true }).click()
    await page.waitForURL("/")
    await page.goto("/shipments")
    await page.getByRole("button", { name: "复制正常运输案例", exact: true }).click()
    await page.waitForURL(/\/shipments\/[a-f0-9-]+$/)
    const shipmentId = page.url().split("/").at(-1)!
    const png = readFileSync(new URL("../../samples/development/ocr-smoke/invoice.png", import.meta.url))
    const uploaded = await request.post(`/api/v1/documents/shipments/${shipmentId}`, { headers, multipart: { document_type: "invoice", profile: "small_parcel", upload: { name: "invoice.png", mimeType: "image/png", buffer: png } } })
    expect(uploaded.status()).toBe(202)
    const doc = await uploaded.json()
    await page.reload()
    const panel = page.getByRole("region", { name: "完整性与一致性审核" })
    await panel.getByRole("button", { name: "人工复核 invoice.png" }).click()
    await expect(panel.getByText("证据位置未知", { exact: false }).first()).toBeVisible()
    await panel.getByRole("button", { name: "添加字段" }).click()
    await panel.getByLabel("字段值 total_amount").fill("10.04")
    await panel.getByRole("button", { name: "保存并确认单证版本 1" }).click()
    await expect(panel.getByText(/单证版本 2 · 修订版本 1/)).toBeVisible()
    await panel.getByRole("button", { name: "运行本地审核" }).click()
    await expect(panel.getByText("当前报告", { exact: true })).toBeVisible()
    await expect(panel.getByText("仅检查完整性与一致性，不代表清关或监管合规" )).toBeVisible()
    await panel.getByLabel("字段值 total_amount").fill("10.05")
    await panel.getByRole("button", { name: "保存并确认单证版本 2" }).click()
    await expect(panel.getByText("历史报告 已过期", { exact: true })).toBeVisible()
    const shipment = await (await request.get(`/api/v1/shipments/${shipmentId}`, { headers })).json()
    const history = await (await request.get(`/api/v1/audits/documents/${doc.id}/revisions`, { headers })).json()
    expect((await request.post(`/api/v1/audits/documents/${doc.id}/revisions`, { headers, data: {
      expected_version: 3, patch: { fields: history[1].fields, details: [{ id: "manual-line", fields: {} }] }
    } })).status()).toBe(200)
    await page.reload()
    await panel.getByRole("button", { name: "人工复核 invoice.png" }).click()
    await panel.getByRole("checkbox", { name: "匹配明细 manual-line" }).check()
    await panel.getByLabel("任务商品", { exact: true }).selectOption(shipment.items[0].id)
    await panel.getByRole("button", { name: "保存人工关联待确认" }).click()
    await expect(panel.getByText(`目标 ${shipment.items[0].sku} · ${shipment.items[0].name_cn}`, { exact: false })).toBeVisible()
    await panel.getByLabel("任务商品", { exact: true }).selectOption("")
    await expect(panel.getByText(`目标 ${shipment.items[0].sku} · ${shipment.items[0].name_cn}`, { exact: false })).toBeVisible()
    await panel.getByRole("button", { name: "获取模型匹配建议" }).click()
    await expect(panel.getByRole("alert")).toContainText(/未配置|未授权/)
    await panel.getByRole("button", { name: "确认匹配版本 1" }).click()
    await expect(panel.getByText(/匹配版本 2.*已确认/)).toBeVisible()
    await panel.getByRole("button", { name: "运行本地审核" }).click()
    await expect(panel.getByText("当前报告", { exact: true })).toBeVisible()
    expect((await request.get(`/api/v1/audits/documents/${doc.id}/revisions`, { headers: admin })).status()).toBe(404)
    expect((await request.get(`/api/v1/shipments/${shipmentId}`, { headers })).status()).toBe(200)
    const pdf = readFileSync(new URL("../../samples/development/ocr-smoke/two-pages.pdf", import.meta.url))
    const pdfUpload = await request.post(`/api/v1/documents/shipments/${shipmentId}`, { headers, multipart: { document_type: "invoice", profile: "small_parcel", upload: { name: "two-pages.pdf", mimeType: "application/pdf", buffer: pdf } } })
    expect(pdfUpload.status()).toBe(202)
    const pdfDoc = await pdfUpload.json()
    // Seed deterministic OCR evidence, not model results; use a real PDF and real authenticated API.
    const script = `from sqlmodel import Session; from app.core.db import engine; from app.domain.jobs.models import Job; from uuid import UUID
with Session(engine) as session:
 job = session.get(Job, UUID("${pdfDoc.job.id}")); job.stage_results = {"ocr": {"schema_version": 1, "pages": [{"page": 2, "width": 100, "height": 200, "tokens": [{"id": "amount", "text": "10.04", "bbox": [10, 20, 60, 40]}]}]}}; session.add(job); session.commit()`
    execFileSync("docker", ["compose", "--env-file", process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10", "-p", process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? "wm-test-task10", "-f", "compose.test.yml", "exec", "-T", "api", "uv", "run", "python", "-c", script], { cwd: new URL("../..", import.meta.url), stdio: "pipe" })
    expect((await request.post(`/api/v1/audits/documents/${pdfDoc.id}/revisions`, { headers, data: { expected_version: 1, patch: { fields: { total_amount: { raw_value: "10.04", normalized_value: "10.04", unit: null, confidence: null, evidence: { kind: "tokens", page: 2, token_ids: ["amount"] } } }, details: [] } } })).status()).toBe(200)
    await page.reload()
    await panel.getByRole("button", { name: "运行本地审核" }).click()
    const finding = panel.locator("article").filter({ has: page.getByText("当前报告", { exact: true }) }).locator("details").filter({ has: page.locator("summary", { hasText: "invoice.required" }) }).filter({ has: page.getByRole("button", { name: `定位 ${pdfDoc.id} total_amount`, includeHidden: true }) })
    await finding.locator("summary").click()
    await finding.getByRole("button", { name: `定位 ${pdfDoc.id} total_amount` }).click()
    const viewer = panel.getByRole("group", { name: "问题证据定位" })
    await expect(viewer.getByText(`单证 ${pdfDoc.id} · 字段 total_amount`)).toBeVisible()
    await expect(viewer.getByLabel("PDF 第 2 页")).toBeVisible()
    const rect = viewer.getByLabel("原文证据区域").locator("rect")
    await expect(rect).toHaveAttribute("x", "10")
    await expect(rect).toHaveAttribute("width", "50")
    await expect(viewer.getByLabel("原文证据区域")).toHaveAttribute("viewBox", "0 0 100 200")
    await expect(viewer.getByLabel("PDF 第 2 页")).toHaveJSProperty("width", 700)
    const renderedPage = await viewer.getByLabel("PDF 第 2 页").boundingBox()
    const overlay = await viewer.getByLabel("原文证据区域").boundingBox()
    expect(Math.abs(renderedPage!.height - overlay!.height)).toBeLessThan(1)
    expect(Math.abs(renderedPage!.width - overlay!.width)).toBeLessThan(1)
    expect(await viewer.getByLabel("PDF 第 2 页").evaluate(node => {
      const canvas = node as HTMLCanvasElement
      return canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height).data.some((value, i) => i % 4 < 3 && value > 0)
    })).toBe(true)
    // Cache B's evidence, then hold its next original download while switching A -> B.
    // Exercise images and PDFs on the same page number through actual finding buttons.
    for (const kind of ["image", "pdf"] as const) {
      const originalA = kind === "image" ? doc : pdfDoc
      const pageNumber = kind === "image" ? 1 : 2
      const buffer = kind === "image"
        ? Buffer.from(await page.evaluate(() => {
          const canvas = document.createElement("canvas")
          canvas.width = 80; canvas.height = 60
          canvas.getContext("2d")!.fillRect(0, 0, 80, 60)
          return canvas.toDataURL("image/png").split(",")[1]
        }), "base64")
        : Buffer.from(pdf.toString("latin1").replaceAll("/MediaBox[0 0 700 900]", "/MediaBox[0 0 600 900]"), "latin1")
      const uploadB = await request.post(`/api/v1/documents/shipments/${shipmentId}`, { headers, multipart: { document_type: "invoice", profile: "small_parcel", upload: { name: `identity-B.${kind === "image" ? "png" : "pdf"}`, mimeType: kind === "image" ? "image/png" : "application/pdf", buffer } } })
      expect(uploadB.status()).toBe(202)
      const originalB = await uploadB.json()
      const seedEvidence = (jobId: string, x: number) => {
        const seed = script.replace(pdfDoc.job.id, jobId).replace('"page": 2', `"page": ${pageNumber}`).replace("[10, 20, 60, 40]", `[${x}, 20, 60, 40]`)
        execFileSync("docker", ["compose", "--env-file", process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10", "-p", process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? "wm-test-task10", "-f", "compose.test.yml", "exec", "-T", "api", "uv", "run", "python", "-c", seed], { cwd: new URL("../..", import.meta.url), stdio: "pipe" })
      }
      for (const [document, x] of [[originalA, 10], [originalB, 30]] as const) {
        seedEvidence(document.job.id, x)
        const current = await (await request.get(`/api/v1/documents/shipments/${shipmentId}`, { headers })).json()
        expect((await request.post(`/api/v1/audits/documents/${document.id}/revisions`, { headers, data: { expected_version: current.find((d: { id: string }) => d.id === document.id).version, patch: { fields: { total_amount: { raw_value: "10.04", normalized_value: "10.04", unit: null, confidence: null, evidence: { kind: "tokens", page: pageNumber, token_ids: ["amount"] } } }, details: [] } } })).status()).toBe(200)
      }
      await page.reload()
      await panel.getByRole("button", { name: "运行本地审核" }).click()
      const currentReport = panel.locator("article").filter({ has: page.getByText("当前报告", { exact: true }) })
      const locate = async (id: string) => {
        const details = currentReport.locator("details").filter({ has: page.locator("summary", { hasText: "invoice.required" }) }).filter({ has: page.getByRole("button", { name: `定位 ${id} total_amount`, includeHidden: true }) })
        if (!(await details.evaluate(node => node.hasAttribute("open")))) await details.locator("summary").click()
        await details.getByRole("button", { name: `定位 ${id} total_amount` }).click()
        await expect(viewer.getByText(`单证 ${id} · 字段 total_amount`)).toBeVisible()
      }
      const original = kind === "image" ? viewer.getByRole("img", { name: "字段原文区域对照" }) : viewer.getByLabel(`PDF 第 ${pageNumber} 页`)
      const renderedWidth = () => original.evaluate(node => node instanceof HTMLImageElement ? node.naturalWidth : (node as HTMLCanvasElement).width)
      await locate(originalB.id)
      await expect.poll(renderedWidth).toBe(kind === "image" ? 80 : 600)
      await expect(viewer.getByLabel("原文证据区域").locator("rect")).toHaveAttribute("x", "30")
      await locate(originalA.id)
      await expect.poll(renderedWidth).toBe(kind === "image" ? 1400 : 700)
      await expect(viewer.getByLabel("原文证据区域").locator("rect")).toHaveAttribute("x", "10")
      const originalUrl = `**/api/v1/documents/${originalB.id}/original`
      let release!: () => void
      const held = new Promise<void>(resolve => { release = resolve })
      let requested!: () => void
      const intercepted = new Promise<void>(resolve => { requested = resolve })
      await page.route(originalUrl, async route => { requested(); await held; await route.continue() })
      try {
        await locate(originalB.id)
        await intercepted
        await expect(viewer.getByText("10.04 · bbox [30, 20, 60, 40]", { exact: true })).toBeVisible()
        await expect.soft(viewer.locator("img, canvas"), `${kind}: A original must disappear while B is downloading`).toHaveCount(0)
        await expect.soft(viewer.getByLabel("原文证据区域"), `${kind}: B bbox must not overlay A`).toHaveCount(0)
      } finally {
        release()
      }
      await expect.poll(renderedWidth).toBe(kind === "image" ? 80 : 600)
      await expect(viewer.getByLabel("原文证据区域").locator("rect")).toHaveAttribute("x", "30")
      if (kind === "pdf") {
        expect(await original.evaluate(node => {
          const canvas = node as HTMLCanvasElement
          return canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height).data.some((value, i) => i % 4 < 3 && value > 0)
        })).toBe(true)
      }
      await page.unroute(originalUrl)
    }
    if (mobile) {
      await panel.getByRole("button", { name: "人工复核 invoice.png" }).click()
      const button = panel.getByRole("button", { name: "运行本地审核" })
      expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44)
      expect(await panel.getByLabel("字段值 total_amount").evaluate(e => getComputedStyle(e).fontSize)).toBe("16px")
    }
  })
}
