// Browser protocol replacement only; real Task15/quotes APIs, no model acceptance.
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL("../../.env.task10", import.meta.url)))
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
      const preview = body.message.includes("重量")
      const response = preview
        ? await request.post("/api/v1/pending-changes/preview", { headers, data: { target_id: task.packages[0].id, expected_version: current.version, patch: { kind: "package", actual_weight_kg: "3.5" } } })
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
    await expect(page.getByText("报价已过期，请重新报价", { exact: true })).toBeVisible()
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
