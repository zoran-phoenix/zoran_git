import { expect, test } from "@playwright/test"
import { readFileSync } from "node:fs"
import { randomUUID } from "node:crypto"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`真实账号生命周期 ${mobile ? "移动端减少动态" : "桌面"}`, async ({ page, browser }) => {
    if (mobile) {
      await page.setViewportSize({ width: 390, height: 844 })
      await page.emulateMedia({ reducedMotion: "reduce" })
    }
    const email = `identity-${randomUUID()}@example.com`
    const initial = randomUUID()
    const changed = randomUUID()
    const reset = randomUUID()
    const adminPassword = process.env.TASK2_ADMIN_PASSWORD ?? env.TEST_FIRST_SUPERUSER_PASSWORD
    const login = async (target: typeof page, username: string, password: string) => {
      await target.goto("/login")
      await target.getByTestId("email-input").fill(username)
      await target.getByTestId("password-input").fill(password)
      await target.getByRole("button", { name: "登录", exact: true }).click()
    }
    await login(page, env.TEST_FIRST_SUPERUSER, adminPassword)
    await page.waitForURL(url => url.pathname === "/" || url.pathname === "/change-password")
    if (new URL(page.url()).pathname === "/change-password") {
      const temporary = randomUUID()
      await page.getByTestId("current-password-input").fill(adminPassword)
      await page.getByTestId("new-password-input").fill(temporary)
      await page.getByTestId("confirm-password-input").fill(temporary)
      await page.getByRole("button", { name: "修改密码", exact: true }).click()
      await expect(page).toHaveURL(/login/)
      await login(page, env.TEST_FIRST_SUPERUSER, temporary)
      await expect(page.locator('[data-sidebar="trigger"]')).toBeVisible()
      // Restore test environment credential using the real API, never a fixture flag.
      expect((await page.request.patch("/api/v1/users/me/password", {
        headers: { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("access_token"))}` },
        data: { current_password: temporary, new_password: adminPassword },
      })).status()).toBe(200)
      await page.evaluate(() => localStorage.removeItem("access_token"))
      await login(page, env.TEST_FIRST_SUPERUSER, adminPassword)
      await expect(page.locator('[data-sidebar="trigger"]')).toBeVisible()
    }
    await page.goto("/admin")
    await page.getByRole("button", { name: "开通账号", exact: true }).click()
    const dialog = page.getByRole("dialog")
    await dialog.getByLabel("邮箱", { exact: true }).fill(email)
    await dialog.getByLabel("姓名", { exact: true }).fill("生命周期测试")
    await dialog.getByLabel("初始密码", { exact: true }).fill(initial)
    await dialog.getByRole("button", { name: "开通", exact: true }).click()
    const row = page.getByRole("row").filter({ hasText: email })
    await expect(row).toBeVisible()
    const context = await browser.newContext({ baseURL: new URL(page.url()).origin, storageState: { cookies: [], origins: [] }, viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 720 }, reducedMotion: mobile ? "reduce" : "no-preference" })
    const userPage = await context.newPage()
    try {
      await login(userPage, email, initial)
      await expect(userPage).toHaveURL(/change-password/)
      await expect(userPage.getByText("首次登录或密码已重置，请先修改密码")).toBeVisible()
      await userPage.goto("/admin")
      await expect(userPage).toHaveURL(/change-password/)
      await userPage.getByTestId("current-password-input").fill(initial)
      await userPage.getByTestId("new-password-input").fill(changed)
      await userPage.getByTestId("confirm-password-input").fill(changed)
      await userPage.getByRole("button", { name: "修改密码", exact: true }).click()
      await expect(userPage).toHaveURL(/login/)
      expect(await userPage.evaluate(() => localStorage.getItem("access_token"))).toBeNull()
      await login(userPage, email, changed)
      await expect(userPage.locator('[data-sidebar="trigger"]')).toBeVisible()
      const token = await userPage.evaluate(() => localStorage.getItem("access_token"))
      await row.getByRole("button", { name: "停用", exact: true }).click()
      await expect(row.getByRole("button", { name: "启用", exact: true })).toBeVisible()
      const denied = await userPage.request.get("/api/v1/users/me", { headers: { Authorization: `Bearer ${token}` } })
      expect(denied.status()).toBe(401)
      await userPage.reload()
      await expect(userPage).toHaveURL(/login/)
      await row.getByRole("button", { name: "启用", exact: true }).click()
      await expect(row.getByRole("button", { name: "停用", exact: true })).toBeVisible()
      await login(userPage, email, changed)
      await expect(userPage.locator('[data-sidebar="trigger"]')).toBeVisible()
      await row.getByRole("button", { name: "重置密码", exact: true }).click()
      await dialog.getByLabel("新初始密码", { exact: true }).fill(reset)
      await dialog.getByRole("button", { name: "确认重置", exact: true }).click()
      await expect(dialog).toBeHidden()
      await userPage.reload()
      await expect(userPage).toHaveURL(/login/)
      await login(userPage, email, reset)
      await expect(userPage).toHaveURL(/change-password/)
      await userPage.getByRole("button", { name: "退出登录", exact: true }).click()
      await expect(userPage).toHaveURL(/login/)
      if (mobile) {
        await page.getByRole("button", { name: "开通账号", exact: true }).click()
        for (const input of await dialog.locator("input").all()) {
          expect(await input.evaluate(el => Number.parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(16)
        }
        const button = dialog.getByRole("button", { name: "开通", exact: true })
        const box = await button.boundingBox()
        expect(box!.height).toBeGreaterThanOrEqual(44)
      }
    } finally {
      await context.close()
    }
  })
}
