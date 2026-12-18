import { randomUUID } from "node:crypto"
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task6"}`, import.meta.url)))
test.use({
  storageState: { cookies: [], origins: [] },
  launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH },
  trace: "off",
  screenshot: "off",
  video: "off",
})

for (const mobile of [false, true]) {
  for (const [caseId, label, hours, rule] of [
    ["normal", "正常运输", 120, null],
    ["delayed", "延误", 193, "delay"],
    ["clearance-blocked", "清关受阻", 48, "clearance_blocked"],
    ["delivery-failed", "派送失败", 48, "delivery_failed"],
  ] as const) {
    test(`阶段一 ${caseId} ${mobile ? "手机减少动态" : "桌面"}`, async ({
      page,
      request,
    }) => {
      if (mobile) {
        await page.setViewportSize({ width: 390, height: 844 })
        await page.emulateMedia({ reducedMotion: "reduce" })
      }
      const login = async (email: string, password: string) => {
        const response = await request.post("/api/v1/login/access-token", {
          form: { username: email, password },
        })
        expect(response.status()).toBe(200)
        return {
          Authorization: `Bearer ${(await response.json()).access_token}`,
        }
      }
      let admin = await login(
        env.TEST_FIRST_SUPERUSER,
        env.TEST_FIRST_SUPERUSER_PASSWORD,
      )
      const me = await (
        await request.get("/api/v1/users/me", { headers: admin })
      ).json()
      if (me.must_change_password) {
        const temporary = randomUUID()
        expect(
          (
            await request.patch("/api/v1/users/me/password", {
              headers: admin,
              data: {
                current_password: env.TEST_FIRST_SUPERUSER_PASSWORD,
                new_password: temporary,
              },
            })
          ).status(),
        ).toBe(200)
        admin = await login(env.TEST_FIRST_SUPERUSER, temporary)
        expect(
          (
            await request.patch("/api/v1/users/me/password", {
              headers: admin,
              data: {
                current_password: temporary,
                new_password: env.TEST_FIRST_SUPERUSER_PASSWORD,
              },
            })
          ).status(),
        ).toBe(200)
        admin = await login(
          env.TEST_FIRST_SUPERUSER,
          env.TEST_FIRST_SUPERUSER_PASSWORD,
        )
      }
      const email = `shipment-${randomUUID()}@example.com`,
        initial = randomUUID(),
        password = randomUUID()
      expect(
        (
          await request.post("/api/v1/users/", {
            headers: admin,
            data: { email, password: initial },
          })
        ).status(),
      ).toBe(200)
      const user = await login(email, initial)
      expect(
        (
          await request.patch("/api/v1/users/me/password", {
            headers: user,
            data: { current_password: initial, new_password: password },
          })
        ).status(),
      ).toBe(200)
      await page.goto("/login")
      await page.getByTestId("email-input").fill(email)
      await page.getByTestId("password-input").fill(password)
      await page.getByRole("button", { name: "登录", exact: true }).click()
      await page.waitForURL("/")

      await page.goto("/shipments")
      await page
        .getByRole("button", { name: `复制${label}案例`, exact: true })
        .click()
      await page.waitForURL(/\/shipments\/[a-f0-9-]+$/)
      const quote = page.getByRole("region", { name: "模拟报价" })
      await quote
        .getByRole("button", { name: "生成模拟报价", exact: true })
        .click()
      await quote
        .getByTestId("quote-standard")
        .getByRole("button", { name: "选择整票渠道" })
        .click()
      await expect(
        quote.getByText("当前整票方案", { exact: true }),
      ).toBeVisible()
      const panel = page.getByRole("region", { name: "模拟轨迹与预警" })
      await expect(
        panel.getByText("渠道时效可计算", { exact: true }),
      ).toBeVisible()
      await expect(
        panel.getByText("2026/01/01 08:00:00", { exact: false }).first(),
      ).toBeVisible()
      const input = panel.getByLabel("推进小时数", { exact: true })
      expect(await input.evaluate((el) => getComputedStyle(el).fontSize)).toBe(
        "16px",
      )
      const button = panel.getByRole("button", {
        name: "推进模拟时间",
        exact: true,
      })
      const box = await button.boundingBox()
      expect(box!.height).toBeGreaterThanOrEqual(44)
      expect(box!.width).toBeGreaterThanOrEqual(44)
      const transitions = await button.evaluate(
        (el) => getComputedStyle(el).transitionProperty,
      )
      expect(transitions).toBe(mobile ? "none" : "transform, opacity")
      await input.fill(String(hours))
      await button.click()
      if (rule) {
        await expect(
          panel.locator(`[data-rule="${rule}"][data-active="true"]`),
        ).toHaveCount(2)
        await expect(
          panel
            .getByText(rule === "delay" ? "推测风险" : "已报告异常", {
              exact: true,
            })
            .first(),
        ).toBeVisible()
      } else {
        await expect(panel.getByText("部分送达", { exact: true })).toBeVisible()
        await expect(panel.locator('[data-active="true"]')).toHaveCount(0)
      }
      await expect(
        panel.getByText("规则 demo-v1", { exact: false }).first(),
      ).toBeVisible()
      if (caseId === "delayed") {
        const shipmentId = new URL(page.url()).pathname.split("/").pop()!
        const output = execFileSync("docker", [
          "compose", "--env-file", process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task6", "-p", process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? "wm-test-task6",
          "-f", "compose.test.yml", "run", "--rm", "api", "uv", "run",
          "python", "-m", "tests.utils.tracking_correction", shipmentId,
        ], { encoding: "utf8", cwd: new URL("../../", import.meta.url) })
        expect(output).toContain("VERIFIED: real late scan")
        await page.reload()
        const corrected = panel.locator("article[data-rule]").filter({ hasText: "已更正" })
        await expect(corrected).toHaveCount(1)
        await expect(corrected).toHaveAttribute("data-active", "false")
        await expect(corrected.getByText(/不代表已恢复/)).toBeVisible()
        await expect(corrected.getByText(/^已恢复 /)).toHaveCount(0)
      }
      if (caseId === "clearance-blocked" || caseId === "delivery-failed") {
        await input.fill("24")
        await button.click()
        await expect(
          panel.locator(`[data-rule="${rule}"][data-active="true"]`),
        ).toHaveCount(0)
        await expect(
          panel.locator(`[data-rule="${rule}"][data-active="false"]`),
        ).toHaveCount(2)
        await input.fill("24")
        await button.click()
        await expect(
          panel.locator(`[data-rule="${rule}"][data-active="true"]`),
        ).toHaveCount(2)
      }
      await input.fill(
        String(caseId === "delayed" ? 107 : caseId === "normal" ? 24 : 72),
      )
      await button.click()
      await expect(panel.getByText("全部送达", { exact: true })).toBeVisible()
      await expect(panel.locator('[data-active="true"]')).toHaveCount(0)
      if (rule)
        await expect(
          panel.locator(`[data-rule="${rule}"][data-active="false"]`).first(),
        ).toBeVisible()
      await page.reload()
      await expect(panel.getByText("全部送达", { exact: true })).toBeVisible()
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true)
      const drafts = page.getByRole("region", { name: "通知草稿", exact: true })
      await expect(drafts).toBeVisible()
      await expect(drafts.getByText("合成模拟 · 仅草稿，不会发送", { exact: true })).toBeVisible()
      await expect(drafts.getByRole("button", { name: /发送|购买|下单/ })).toHaveCount(0)
    })
  }
}
