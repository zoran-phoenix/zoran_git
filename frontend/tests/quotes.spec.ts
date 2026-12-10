import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task5"}`, import.meta.url)))
test.use({
  storageState: { cookies: [], origins: [] },
  launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH },
  trace: "off",
  screenshot: "off",
  video: "off",
})

for (const mobile of [false, true]) {
  test(`模拟报价筛选选择改重过期 ${mobile ? "手机减少动态" : "桌面"}`, async ({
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

    const headers = await login(email, password)
    const copied = await request.post(
      "/api/v1/shipments/cases/small-parcel/copy",
      { headers },
    )
    expect(copied.status()).toBe(201)
    const task = await copied.json()
    await page.goto(`/shipments/${task.id}`)
    const panel = page.getByRole("region", { name: "模拟报价" })
    await expect(panel).toBeVisible()
    await panel
      .getByRole("button", { name: "生成模拟报价", exact: true })
      .click()
    await expect(
      panel.getByText("规则 demo-quotes-v1", { exact: false }).first(),
    ).toBeVisible()
    await expect(
      panel.getByText("演示标准专线", { exact: true }).first(),
    ).toBeVisible()
    await expect(
      panel.getByText("时效上限 12 天超过期望 10 天", { exact: false }),
    ).toBeVisible()
    await panel.getByRole("button", { name: "仅看符合方案" }).click()
    await expect(panel.getByText("演示经济专线", { exact: true })).toHaveCount(
      0,
    )
    await panel.getByRole("button", { name: "显示全部渠道" }).click()
    const standard = panel.getByTestId("quote-standard").first()
    await standard.getByRole("button", { name: "选择整票渠道" }).click()
    await expect(
      standard.getByText("当前整票方案", { exact: true }),
    ).toBeVisible()
    const size = await panel
      .getByRole("button", { name: "生成模拟报价", exact: true })
      .boundingBox()
    expect(size!.height).toBeGreaterThanOrEqual(44)
    const motion = await panel.evaluate((el) => ({
      duration: getComputedStyle(el).animationDuration,
      transition: getComputedStyle(el.querySelector("button")!)
        .transitionProperty,
    }))
    expect(motion.transition).toBe(mobile ? "none" : "transform, opacity")
    expect(motion.duration).toBe(mobile ? "0s" : "0.2s")
    await page.getByRole("button", { name: "编辑任务", exact: true }).click()
    const weight = page
      .getByTestId("package-row")
      .first()
      .getByLabel("实重 kg", { exact: true })
    expect(await weight.evaluate((el) => getComputedStyle(el).fontSize)).toBe(
      "16px",
    )
    await weight.fill("3.5001")
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(
      panel.getByText("报价已过期，请重新报价", { exact: true }),
    ).toBeVisible()
    await expect(
      panel.getByText("原整票方案已过期", { exact: true }),
    ).toBeVisible()
    await expect(
      panel.getByRole("button", { name: "选择整票渠道" }).first(),
    ).toBeDisabled()
    await page.reload()
    await expect(
      panel.getByText("原整票方案已过期", { exact: true }),
    ).toBeVisible()
    await panel
      .getByRole("button", { name: "生成模拟报价", exact: true })
      .click()
    await expect(
      panel.getByText("报价输入版本 2", { exact: false }),
    ).toBeVisible()
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true)
  })
}
