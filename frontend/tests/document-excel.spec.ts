import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"


const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task10"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`固定 Excel 单证解析与审核 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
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
    const uploadPanel = page.getByRole("region", { name: "单证上传与处理" })
    const auditPanel = page.getByRole("region", { name: "完整性与一致性审核" })
    const downloadEvent = page.waitForEvent("download")
    await uploadPanel.getByRole("button", { name: "下载 invoice-v1", exact: true }).click()
    expect((await downloadEvent).suggestedFilename()).toBe("invoice-v1.xlsx")
    const packingDownload = page.waitForEvent("download")
    await uploadPanel.getByRole("button", { name: "下载 packing-list-v1", exact: true }).click()
    expect((await packingDownload).suggestedFilename()).toBe("packing-list-v1.xlsx")
    await uploadPanel.getByLabel("固定 Excel 单证 v1").check()
    for (const [kind, filename] of [["invoice", "invoice-v1-example.xlsx"], ["packing_list", "packing-list-v1-example.xlsx"]]) {
      await uploadPanel.getByLabel("单证类型", { exact: true }).selectOption(kind)
      await uploadPanel.getByLabel("单证文件", { exact: true }).setInputFiles(new URL(`../../samples/templates/${filename}`, import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))
      const response = page.waitForResponse(r => r.url().includes("/documents/excel/shipments/") && r.request().method() === "POST")
      await uploadPanel.getByRole("button", { name: "上传并解析 Excel", exact: true }).click()
      expect((await response).status()).toBe(201)
      await expect(uploadPanel.getByRole("heading", { name: filename, exact: true })).toBeVisible()
    }
    await auditPanel.getByRole("button", { name: "运行本地审核", exact: true }).click()
    await expect(auditPanel.getByText("当前报告", { exact: true })).toBeVisible()
    const current = auditPanel.locator("article").filter({ has: page.getByText("当前报告", { exact: true }) })
    await expect(current.locator("summary").filter({ hasText: "差异" })).toHaveCount(0)
    // Replace the invoice with an intentional final-value error via a new isolated shipment.
    await page.goto("/shipments")
    await page.getByRole("button", { name: "复制正常运输案例", exact: true }).click()
    await page.waitForURL(/\/shipments\/[a-f0-9-]+$/)
    await uploadPanel.getByLabel("固定 Excel 单证 v1").check()
    await uploadPanel.getByLabel("单证文件", { exact: true }).setInputFiles(new URL("../../samples/templates/invoice-v1-difference.xlsx", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))
    await uploadPanel.getByRole("button", { name: "上传并解析 Excel", exact: true }).click()
    await expect(uploadPanel.getByRole("heading", { name: "invoice-v1-difference.xlsx", exact: true })).toBeVisible()
    await auditPanel.getByRole("button", { name: "运行本地审核", exact: true }).click()
    const finding = auditPanel.locator("details").filter({ has: page.locator("summary", { hasText: "invoice.arithmetic" }) })
    await finding.locator("summary").click()
    await expect(finding.locator("summary")).toContainText("差异")
    await finding.getByRole("button", { name: /定位 .* details\/row-10\/line_amount/ }).click()
    const viewer = auditPanel.getByRole("group", { name: "问题证据定位" })
    await expect(viewer.getByText("只读 单证!F10：20.11", { exact: true })).toBeVisible()
    await expect(viewer.locator('tr[aria-current="location"]')).toContainText("F10")
    await auditPanel.getByRole("button", { name: "人工复核 invoice-v1-difference.xlsx", exact: true }).click()
    await auditPanel.getByLabel("字段值 row-10 line_amount", { exact: true }).fill("20.10")
    await auditPanel.getByRole("button", { name: "保存并确认单证版本 1", exact: true }).click()
    await expect(auditPanel.getByText("历史报告 已过期", { exact: true })).toBeVisible()
    await auditPanel.getByRole("button", { name: "运行本地审核", exact: true }).click()
    await expect(auditPanel.getByText("当前报告", { exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  })
}
