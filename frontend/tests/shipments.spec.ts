import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL("../../.env", import.meta.url)))
test.use({
  storageState: { cookies: [], origins: [] },
  launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH },
  trace: "off",
  screenshot: "off",
  video: "off",
})

for (const mobile of [false, true]) {
  test(`两商品两箱保存刷新编辑 ${mobile ? "手机减少动态" : "桌面"}`, async ({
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
      return { Authorization: `Bearer ${(await response.json()).access_token}` }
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
    await page.getByRole("button", { name: "创建任务", exact: true }).click()
    const order = "000" + randomUUID()
    for (const [label, value] of Object.entries({
      订单引用: order,
      起运地址: "深圳市南山区1号",
      起运国家: "CN",
      目的地地址: "123 Main St",
      目的地国家: "US",
      目的地邮编: "00123",
      发件人: "深圳发件人 13800000000",
      收件人: "Recipient +12025550123",
      期望运输天数: "10",
      货物类别: "普通货",
      贸易条款: "DAP",
    })) {
      await page.getByLabel(label, { exact: true }).fill(value)
    }
    await page.getByRole("button", { name: "添加商品" }).click()
    await page.getByRole("button", { name: "添加包裹" }).click()
    await page.getByRole("button", { name: "添加装箱行" }).click()
    for (let i = 0; i < 2; i++) {
      const item = page.getByTestId("item-row").nth(i)
      for (const [label, value] of Object.entries({
        SKU: ["A", "B"][i],
        中文品名: "商品" + i,
        英文品名: "Item" + i,
        单位: "pcs",
        数量: "10",
        "单价 USD": "1.005",
      }))
        await item.getByLabel(label, { exact: true }).fill(value)
      const parcel = page.getByTestId("package-row").nth(i)
      for (const [label, value] of Object.entries({
        包裹号: String(i + 1),
        "长 cm": "20",
        "宽 cm": "15",
        "高 cm": "10",
      }))
        await parcel.getByLabel(label, { exact: true }).fill(value)
      const allocation = page.getByTestId("allocation-row").nth(i)
      await allocation
        .getByLabel("商品", { exact: true })
        .selectOption({ label: ["A", "B"][i] })
      await allocation
        .getByLabel("包裹", { exact: true })
        .selectOption({ label: String(i + 1) })
      await allocation.getByLabel("装箱数量").fill("10")
    }
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(
      page.getByTestId("package-row").first().getByRole("alert"),
    ).toBeVisible()
    for (const row of await page.getByTestId("package-row").all())
      await row.getByLabel("实重 kg").fill("1.2")
    if (mobile) {
      for (const input of await page.locator(".shipment-surface input").all())
        expect(
          await input.evaluate((el) =>
            Number.parseFloat(getComputedStyle(el).fontSize),
          ),
        ).toBeGreaterThanOrEqual(16)
      for (const button of await page.locator(".shipment-surface button").all())
        expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44)
      expect(
        await page
          .locator(".shipment-surface")
          .evaluate((el) => getComputedStyle(el).animationName),
      ).toBe("none")
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true)
    }
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(page.getByText("版本 1", { exact: true })).toBeVisible()
    await page.reload()
    await expect(page.getByText(order, { exact: true })).toBeVisible()
    await expect(
      page.getByText("商品金额 USD 20.10", { exact: true }),
    ).toBeVisible()
    await page.getByRole("button", { name: "编辑任务" }).click()
    await page
      .getByTestId("package-row")
      .first()
      .getByLabel("实重 kg")
      .fill("2.5")
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(page.getByText("版本 2", { exact: true })).toBeVisible()
    await page.reload()
    await expect(page.getByText("2.5 kg", { exact: true })).toBeVisible()
    await expect(page.getByText("修订至版本 2", { exact: true })).toBeVisible()
    await page.goto("/shipments")
    await expect(page.getByRole("link", { name: order })).toBeVisible()
  })
}
