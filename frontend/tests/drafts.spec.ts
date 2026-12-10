// Real confirmation/job/edit/tracking APIs. Offline provider protocol, no semantic acceptance.
import { execFileSync } from "node:child_process"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`通知真实确认与编辑链路 协议替身 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
    test.setTimeout(90000)
    if (mobile) { await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: "reduce" }) }
    const login = async (email: string, password: string) => {
      const result = await request.post("/api/v1/login/access-token", { form: { username: email, password } })
      expect(result.status()).toBe(200)
      return { Authorization: `Bearer ${(await result.json()).access_token}` }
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
    const email = `draft-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post("/api/v1/users/", { headers: admin, data: { email, password: initial } })).ok()).toBeTruthy()
    let headers = await login(email, initial)
    await request.patch("/api/v1/users/me/password", { headers, data: { current_password: initial, new_password: password } })
    headers = await login(email, password)
    const task = await (await request.post("/api/v1/shipments/cases/delayed/copy", { headers })).json()
    await request.post(`/api/v1/shipments/${task.id}/tracking/advance`, { headers, data: { hours: 97, request_id: randomUUID() } })
    await page.goto("/login")
    await page.getByTestId("email-input").fill(email)
    await page.getByTestId("password-input").fill(password)
    await page.getByRole("button", { name: "登录", exact: true }).click()
    await page.waitForURL("/")
    await page.goto(`/shipments/${task.id}`)
    const panel = page.getByRole("region", { name: "通知草稿" })
    await expect(panel).toBeVisible()
    await expect(panel.getByText("合成模拟 · 仅草稿，不会发送", { exact: true })).toBeVisible()
    expect(await (await request.get(`/api/v1/drafts/shipments/${task.id}`, { headers })).json()).toEqual([])
    await panel.getByLabel("通知语言").selectOption("en")
    await panel.getByRole("button", { name: "确认此预警需要通知", exact: true }).first().click()
    await expect(panel.getByRole("button", { name: "生成英文草稿", exact: true })).toBeEnabled()
    // Real source rejection must release consent/language locks without a reload.
    await request.post(`/api/v1/shipments/${task.id}/tracking/advance`, { headers, data: { hours: 1, request_id: randomUUID() } })
    const rejected = page.waitForResponse(r => r.url().includes("/generate") && r.status() === 409)
    await panel.getByRole("button", { name: "生成英文草稿", exact: true }).click()
    await rejected
    await expect(panel.getByLabel("通知语言")).toBeEnabled()
    await panel.getByRole("button", { name: "刷新草稿", exact: true }).click()
    await expect(panel.getByText(/来源已过期/)).toBeVisible()
    await panel.getByLabel("通知语言").selectOption("zh")
    await panel.getByLabel("通知语言").selectOption("en")
    await panel.getByRole("button", { name: "确认此预警需要通知", exact: true }).first().click()
    await expect(panel.getByRole("button", { name: "生成英文草稿", exact: true })).toBeEnabled()
    // Validation rejects before job dispatch; the next confirmation must be reachable.
    await page.route("**/drafts/confirmations/*/generate", route => route.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: "测试明确未派发" }) }), { times: 1 })
    await panel.getByRole("button", { name: "生成英文草稿", exact: true }).click()
    await expect(panel.getByText("测试明确未派发", { exact: true })).toBeVisible()
    await expect(panel.getByLabel("通知语言")).toBeEnabled()
    await panel.getByRole("button", { name: "确认此预警需要通知", exact: true }).first().click()
    await expect(panel.getByText("测试明确未派发", { exact: true })).toHaveCount(0)
    const attempts: { request_id: string; regenerate: boolean }[] = []
    let lostJob: { id: string }
    await page.route("**/drafts/confirmations/*/generate", async route => {
      attempts.push(route.request().postDataJSON())
      if (attempts.length === 1) {
        // Server commits, response is lost: repeat exactly the same operation.
        lostJob = await (await route.fetch()).json()
        await route.abort("failed")
      } else await route.continue()
    })
    await panel.getByRole("button", { name: "生成英文草稿", exact: true }).click()
    await expect(panel.getByRole("alert")).toBeVisible()
    await expect(panel.getByLabel("通知语言")).toBeDisabled()
    await expect(panel.getByRole("button", { name: "确认此预警需要通知", exact: true }).first()).toBeDisabled()
    await expect(panel.getByRole("button", { name: "显式重新生成 · 新用量", exact: true })).toBeDisabled()
    const accepted = page.waitForResponse(r => r.url().includes("/generate") && r.request().method() === "POST")
    await panel.getByRole("button", { name: "生成英文草稿", exact: true }).click()
    const job = await (await accepted).json()
    expect(attempts).toHaveLength(2)
    expect(attempts[1]).toEqual(attempts[0])
    expect(job.id).toBe(lostJob!.id)
    await expect(panel.getByLabel("通知语言")).toBeDisabled()
    await expect(page.getByRole("button", { name: "推进模拟时间", exact: true })).toBeDisabled()
    // Only this test process installs a MockTransport. No product provider/test toggle exists.
    execFileSync("docker", ["compose", "--env-file", process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10", "-p", process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? "wm-test-task10", "-f", "compose.test.yml", "run", "--rm", "api", "uv", "run", "python", "-m", "tests.utils.task17_job", job.id], { cwd: new URL("../../", import.meta.url), timeout: 30000, stdio: "pipe" })
    await expect(panel.getByLabel("草稿文本").first()).toHaveValue(/Simulated/)
    const original = "Simulated tracking: the package may require attention."
    await expect(panel.getByLabel("草稿文本").first()).toHaveValue(original)
    await panel.getByLabel("草稿文本").first().fill("Edited simulated notification, no external action.")
    await panel.getByRole("button", { name: "保存编辑", exact: true }).first().click()
    await expect(panel.getByText("用户编辑 · 版本 2", { exact: true })).toBeVisible()
    await expect(panel.getByLabel("草稿文本").first()).toHaveValue(original)
    await expect(panel.getByLabel("草稿文本").last()).toHaveValue("Edited simulated notification, no external action.")
    await page.evaluate(() => { Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { (window as unknown as { copied: string }).copied = text } } }) })
    await panel.getByRole("button", { name: "复制草稿", exact: true }).first().click()
    expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toBe(original)
    await panel.getByRole("button", { name: "复制草稿", exact: true }).last().click()
    expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toBe("Edited simulated notification, no external action.")
    const before = await (await request.get(`/api/v1/drafts/shipments/${task.id}`, { headers })).json()
    expect(before).toHaveLength(2)
    expect(before[0].version).toBe(1)
    expect(before[0].text).toBe(original)
    expect(before[1].text).toBe("Edited simulated notification, no external action.")
    // A lost regen response must remain replayable after another page delivers
    // the shipment and refreshing invalidates the current confirmation.
    await page.unroute("**/drafts/confirmations/*/generate")
    const recoveryAttempts: { url: string; body: { request_id: string; regenerate: boolean } }[] = []
    let recoveryJob: { id: string }
    await page.route("**/drafts/confirmations/*/generate", async route => {
      recoveryAttempts.push({ url: route.request().url(), body: route.request().postDataJSON() })
      if (recoveryAttempts.length === 1) {
        recoveryJob = await (await route.fetch()).json()
        await route.abort("failed")
      } else await route.continue()
    })
    await panel.getByRole("button", { name: "显式重新生成 · 新用量", exact: true }).click()
    await expect(panel.getByRole("alert")).toBeVisible()
    await expect(panel.getByLabel("通知语言")).toBeDisabled()
    await expect(panel.getByRole("button", { name: "确认此预警需要通知", exact: true }).first()).toBeDisabled()
    await expect(panel.getByRole("button", { name: "显式重新生成 · 新用量", exact: true })).toBeDisabled()
    expect((await request.post(`/api/v1/shipments/${task.id}/tracking/advance`, { headers, data: { hours: 240, request_id: randomUUID() } })).ok()).toBeTruthy()
    await panel.getByRole("button", { name: "刷新草稿", exact: true }).click()
    await expect(page.getByText("全部送达", { exact: true })).toBeVisible()
    await expect(panel.getByText(/^历史草稿 · 来源已过期/)).toHaveCount(2)
    await expect(panel.getByText(/^已确认 .*来源已过期/)).toBeVisible()
    await expect(panel.getByLabel("通知语言")).toBeDisabled()
    await expect(panel.getByRole("button", { name: "确认此预警需要通知", exact: true })).toHaveCount(0)
    await expect(panel.getByRole("button", { name: "显式重新生成 · 新用量", exact: true })).toBeDisabled()
    await expect(panel.getByRole("button", { name: "生成英文草稿", exact: true })).toBeEnabled()
    const recovered = page.waitForResponse(r => r.url().includes("/generate") && r.request().method() === "POST")
    await panel.getByRole("button", { name: "生成英文草稿", exact: true }).click()
    const recoveredResponse = await recovered
    expect(recoveredResponse.status()).toBe(202)
    expect((await recoveredResponse.json()).id).toBe(recoveryJob!.id)
    expect(recoveryAttempts).toHaveLength(2)
    expect(recoveryAttempts[0].body.regenerate).toBe(true)
    expect(recoveryAttempts[1]).toEqual(recoveryAttempts[0])
    await expect(panel.getByRole("alert")).toHaveCount(0)
    await expect(panel.getByRole("button", { name: "生成英文草稿", exact: true })).toBeDisabled()
    await expect(panel.getByLabel("通知语言")).toBeDisabled()
    await expect(page.getByRole("button", { name: "推进模拟时间", exact: true })).toBeDisabled()
    await page.reload()
    await expect(panel.getByText("用户编辑 · 版本 2", { exact: true })).toBeVisible()
    await expect(panel.getByRole("button", { name: /发送|send/i })).toHaveCount(0)
    for (const target of await panel.locator("button,select,textarea").all()) {
      const box = await target.boundingBox()
      expect(box!.height).toBeGreaterThanOrEqual(44)
      if (await target.evaluate(e => e.tagName === "TEXTAREA")) expect(await target.evaluate(e => parseFloat(getComputedStyle(e).fontSize))).toBeGreaterThanOrEqual(16)
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    if (mobile) expect(await panel.evaluate(e => getComputedStyle(e).animationName)).toBe("none")
    expect(await panel.getByRole("button").first().evaluate(e => getComputedStyle(e).transitionProperty)).toMatch(mobile ? /none|all/ : /transform/)
  })
}
