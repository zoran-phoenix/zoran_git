// Browser protocol replacement only; real Task15/quotes APIs, no model acceptance.
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`助手协议替身与真实确认闭环 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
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
    const email = `assistant-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post("/api/v1/users/", { headers: admin, data: { email, password: initial } })).status()).toBe(200)
    let headers = await login(email, initial)
    await request.patch("/api/v1/users/me/password", { headers, data: { current_password: initial, new_password: password } })
    headers = await login(email, password)
    const task = await (await request.post("/api/v1/shipments/cases/small-parcel/copy", { headers })).json()
    const png = readFileSync(new URL("../../samples/development/ocr-smoke/invoice.png", import.meta.url))
    const upload = await request.post(`/api/v1/documents/shipments/${task.id}`, { headers, multipart: {
      document_type: "invoice", profile: "small_parcel", upload: { name: "invoice.png", mimeType: "image/png", buffer: png },
    } })
    expect(upload.status()).toBe(202)
    const document = await upload.json()
    expect((await request.post(`/api/v1/audits/documents/${document.id}/revisions`, { headers, data: {
      expected_version: 1, patch: { fields: { total_amount: { raw_value: "10.04", normalized_value: "10.04", unit: null, confidence: null, evidence: { kind: "unknown", reason: "人工录入" } } }, details: [] },
    } })).ok()).toBeTruthy()
    expect((await request.post(`/api/v1/audits/shipments/${task.id}`, { headers })).ok()).toBeTruthy()
    await page.goto("/login")
    await page.getByTestId("email-input").fill(email)
    await page.getByTestId("password-input").fill(password)
    await page.getByRole("button", { name: "登录", exact: true }).click()
    await page.waitForURL("/")
    await page.goto(`/shipments/${task.id}`)
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    const panel = page.getByRole("dialog", { name: "任务助手" })
    await panel.getByLabel("助手消息").fill("查报价")
    await panel.getByRole("button", { name: "发送请求", exact: true }).click()
    await expect(panel.getByText("模型未配置、未选定或未授权", { exact: true })).toBeVisible()
    await panel.getByRole("button", { name: "关闭助手", exact: true }).click()

    const turns: object[] = []
    const conversationId = randomUUID()
    const conversation = () => ({ id: conversationId, shipment_id: task.id, turns })
    await page.route("**/api/v1/shipments/*/conversations", route => route.fulfill({ json: route.request().method() === "GET" ? [conversation()] : conversation() }))
    await page.route("**/api/v1/conversations/**", async route => {
      if (route.request().method() === "GET") { await route.fulfill({ json: conversation() }); return }
      const body = route.request().postDataJSON()
      const current = await (await request.get(`/api/v1/shipments/${task.id}`, { headers })).json()
      const documentPreview = body.message.includes("单证")
      const preview = body.message.includes("重量") || documentPreview
      const revisions = documentPreview ? await (await request.get(`/api/v1/audits/documents/${document.id}/revisions`, { headers })).json() : []
      const response = preview
        ? await request.post("/api/v1/pending-changes/preview", { headers, data: documentPreview
          ? { target_id: document.id, expected_version: 2, patch: { kind: "document", revision_id: revisions.at(-1).id, fields: { total_amount: { raw_value: "10.05" } } } }
          : { target_id: task.packages[0].id, expected_version: current.version, patch: { kind: "package", actual_weight_kg: "3.5" } } })
        : await request.post(`/api/v1/shipments/${task.id}/quotes`, { headers })
      expect(response.ok()).toBeTruthy()
      const result = await response.json()
      const turn = { id: randomUUID(), request_id: body.request_id, message: body.message, status: "completed", error_category: null,
        answer: null, citations: [], tool_rounds: 1, source_versions: { shipment: current.version }, is_current: true, is_success: true,
        tools: [{ id: randomUUID(), round: 1, name: preview ? "preview-change" : "quote", status: "completed", arguments: {}, result, source_versions: { shipment: current.version }, is_current: true }] }
      turns.push(turn)
      await route.fulfill({ status: 202, json: turn })
    })
    await page.reload()
    const audit = page.getByRole("region", { name: "完整性与一致性审核" })
    await audit.getByRole("button", { name: "人工复核 invoice.png" }).click()
    await expect(audit.getByText("当前报告", { exact: true })).toBeVisible()
    await expect(audit.getByText("单证版本 2 · 修订版本 1", { exact: true })).toBeVisible()
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    await panel.getByLabel("助手消息").fill("查报价")
    await panel.getByRole("button", { name: "发送请求", exact: true }).click()
    await expect(panel.getByText("模拟报价 · CNY", { exact: true })).toBeVisible()
    await panel.getByLabel("助手消息").fill("预览重量")
    await panel.getByRole("button", { name: "发送请求", exact: true }).click()
    await expect(panel.getByText("有效期15分钟，来源版本变化需重新预览", { exact: true })).toBeVisible()
    expect((await (await request.get(`/api/v1/shipments/${task.id}`, { headers })).json()).version).toBe(1)
    await panel.getByRole("button", { name: "确认修改", exact: true }).click()
    await expect(panel.getByText("修改已保存，相关报价需重算", { exact: true })).toBeVisible()
    await panel.getByRole("button", { name: "关闭助手", exact: true }).click()
    await expect(audit.getByText("历史报告 已过期", { exact: true })).toBeVisible()
    await expect(audit.getByText("当前报告", { exact: true })).toHaveCount(0)
    await expect(page.getByText("报价已过期，请重新报价", { exact: true })).toBeVisible()
    await audit.getByRole("button", { name: "运行本地审核", exact: true }).click()
    await expect(audit.getByText("当前报告", { exact: true })).toBeVisible()
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    await panel.getByLabel("助手消息").fill("预览单证")
    await panel.getByRole("button", { name: "发送请求", exact: true }).click()
    await expect(panel.getByText(`对象 document · ${document.id} · 版本 2`, { exact: true })).toBeVisible()
    await panel.getByRole("button", { name: "确认修改", exact: true }).last().click()
    await expect(panel.getByRole("status")).toHaveCount(1)
    await panel.getByRole("button", { name: "关闭助手", exact: true }).click()
    await expect(audit.getByText("历史报告 已过期", { exact: true })).toHaveCount(2)
    await expect(audit.getByText("当前报告", { exact: true })).toHaveCount(0)
    await expect(audit.getByText("单证版本 3 · 修订版本 2", { exact: true })).toBeVisible()
    await expect(audit.getByLabel("字段值 total_amount")).toHaveValue("10.05")
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    await panel.getByLabel("助手消息").fill("重新查报价")
    await panel.getByRole("button", { name: "发送请求", exact: true }).click()
    await expect(panel.getByText("模拟报价 · CNY", { exact: true })).toHaveCount(2)
    const size = await panel.getByRole("button", { name: "发送请求", exact: true }).boundingBox()
    expect(size!.height).toBeGreaterThanOrEqual(44)
    expect(await panel.getByLabel("助手消息").evaluate(el => getComputedStyle(el).fontSize)).toBe("16px")
    const motion = await panel.evaluate(el => ({
      transition: getComputedStyle(el.querySelector('button[type="submit"]')!).transitionProperty,
      animation: getComputedStyle(el.querySelector(".assistant-card")!).animationDuration,
      overflow: el.scrollWidth > el.clientWidth,
    }))
    expect(motion.transition).toBe(mobile ? "none" : "transform, opacity")
    expect(motion.animation).toBe(mobile ? "0s" : "0.2s")
    expect(motion.overflow).toBe(false)
    await page.reload()
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    await expect(panel.getByText("模拟报价 · CNY", { exact: true })).toHaveCount(2)
    expect((await (await request.get(`/api/v1/shipments/${task.id}`, { headers })).json()).version).toBe(2)
  })
}
