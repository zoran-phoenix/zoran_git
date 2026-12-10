import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`固定订单模板原子导入 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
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
    const email = `import-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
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
    const panel = page.getByRole("region", { name: "Excel 订单导入" })
    for (const control of await panel.locator("button, input").all()) {
      const box = await control.boundingBox()
      expect(box!.height).toBeGreaterThanOrEqual(44)
      expect(await control.evaluate(node => parseFloat(getComputedStyle(node).fontSize))).toBeGreaterThanOrEqual(16)
    }
    const downloadEvent = page.waitForEvent("download")
    await panel.getByRole("button", { name: "下载订单模板" }).click()
    expect((await downloadEvent).suggestedFilename()).toBe("shipment-v1.xlsx")
    await panel.getByLabel("订单工作簿").setInputFiles(new URL("../../samples/templates/shipment-v1-invalid.xlsx", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))
    await panel.getByRole("button", { name: "上传预检", exact: true }).click()
    await expect(panel.getByRole("alert")).toContainText("商品装箱明细 · 第 3 行 · 装箱数")
    await expect(panel.getByRole("button", { name: /确认导入/ })).toHaveCount(0)
    expect((await (await request.get("/api/v1/shipments/", { headers })).json()).length).toBe(0)
    await panel.getByLabel("订单工作簿").setInputFiles(new URL("../../samples/templates/shipment-v1-valid.xlsx", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))
    await expect(panel.getByRole("alert")).toHaveCount(0)
    let releasePreflight!: () => void
    const preflightGate = new Promise<void>(resolve => { releasePreflight = resolve })
    await page.route("**/api/v1/imports/preflight", async route => { await preflightGate; await route.continue() })
    await panel.getByRole("button", { name: "上传预检", exact: true }).click()
    await expect(panel.getByLabel("订单工作簿")).toBeDisabled()
    await expect(panel.getByRole("button", { name: "正在预检" })).toBeDisabled()
    releasePreflight()
    await expect(panel.getByText("预检通过 · 2 笔订单")).toBeVisible()
    await expect(panel.getByText(/SHA256/)).toBeVisible()
    await expect(panel.getByRole("button", { name: "确认导入 2 笔订单" })).toBeVisible()
    // Freeze request A while attempting to select another file; pending input is disabled.
    let release!: () => void
    const gate = new Promise<void>(resolve => { release = resolve })
    await page.route("**/api/v1/imports/confirm", async route => { await gate; await route.continue() })
    await panel.getByRole("button", { name: "确认导入 2 笔订单" }).click()
    await expect(panel.getByLabel("订单工作簿")).toBeDisabled()
    await expect(panel.getByRole("button", { name: "正在确认" })).toBeDisabled()
    release()
    await expect(panel.getByText("已导入 2 笔订单")).toBeVisible()
    const shipments = await (await request.get("/api/v1/shipments/", { headers })).json()
    expect(shipments.map((s: { order_reference: string }) => s.order_reference)).toEqual(["000123", "000124"])
    expect(shipments.every((s: { packages: unknown[] }) => s.packages.length === 2)).toBe(true)
    await expect(page.getByRole("link", { name: "000123", exact: true })).toBeVisible()
    await page.reload()
    await expect(page.getByRole("link", { name: "000124", exact: true })).toBeVisible()
    await page.getByRole("link", { name: "000123", exact: true }).click()
    await page.waitForURL(/\/shipments\/[a-f0-9-]+$/)
    await expect(page.getByRole("heading", { name: /000123/ }).first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  })
}
