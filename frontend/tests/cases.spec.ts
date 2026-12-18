import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task4"}`, import.meta.url)))
test.use({
  storageState: { cookies: [], origins: [] },
  launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH },
  trace: "off",
  screenshot: "off",
  video: "off",
})

for (const [mobile, scenario] of [false, true].flatMap((mobile) =>
  ["切换模式", "离开页面"].map((scenario) => [mobile, scenario] as const),
)) {
  test(`合成案例复制隔离 ${scenario} ${mobile ? "手机减少动态" : "桌面"}`, async ({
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
    const errors: string[] = []
    page.on("pageerror", (error) => errors.push(error.message))
    const copy = page.getByRole("button", {
      name: "复制合成小包案例",
      exact: true,
    })
    await expect(
      page.getByText("合成案例，仅供演示", { exact: true }),
    ).toBeVisible()
    const box = await copy.boundingBox()
    expect(box!.height).toBeGreaterThanOrEqual(44)
    expect(box!.width).toBeGreaterThanOrEqual(44)
    const motion = await page.locator("#case-picker").evaluate((element) => ({
      duration: getComputedStyle(element).animationDuration,
      transition: getComputedStyle(element.querySelector("button")!)
        .transitionProperty,
      fontSize: getComputedStyle(element.querySelector("button")!).fontSize,
    }))
    expect(motion.fontSize).toBe("16px")
    expect(motion.transition).toBe(mobile ? "none" : "transform, opacity")
    expect(motion.duration).toBe(mobile ? "0s" : "0.2s")
    await page.evaluate(() => {
      const original = Element.prototype.animate
      ;(window as any).caseExits = []
      Element.prototype.animate = function (frames, options) {
        if (this.id === "case-picker")
          (window as any).caseExits.push({ frames, options })
        return original.call(this, frames, options)
      }
    })
    let releaseResponse: () => void = () => {
      throw new Error("响应尚未挂起")
    }
    const delivery = new Promise<void>((resolve) => {
      releaseResponse = resolve
    })
    let backendReady: () => void = () => {
      throw new Error("请求尚未开始")
    }
    const committed = new Promise<void>((resolve) => {
      backendReady = resolve
    })
    let copies = 0
    await page.route(
      "**/cases/small-parcel/copy",
      async (route) => {
        copies++
        const real = await route.fetch({ maxRetries: 0 })
        expect(real.status()).toBe(201)
        backendReady()
        await delivery
        await route.fulfill({ response: real })
      },
      { times: 1 },
    )
    const response = page.waitForResponse(
      (r) =>
        r.url().endsWith("/cases/small-parcel/copy") &&
        r.request().method() === "POST",
    )
    await copy.click()
    await committed
    const headers = await login(email, password)
    const persisted = await request.get("/api/v1/shipments/", { headers })
    expect(persisted.status()).toBe(200)
    const rows = await persisted.json()
    expect(rows).toHaveLength(1)
    const picker = await page.locator("#case-picker").elementHandle()
    if (!picker) throw new Error("复制期间 CasePicker 缺失")
    try {
      if (scenario === "切换模式") {
        const create = page.getByRole("button", {
          name: "创建任务",
          exact: true,
        })
        await expect.soft(create).toBeDisabled()
        await create.evaluate((button: HTMLButtonElement) => button.click())
        await expect.soft(page.locator("#case-picker")).toBeVisible()
        expect
          .soft(await picker.evaluate((element) => element.isConnected))
          .toBe(true)
        await expect.soft(page.locator("form")).toHaveCount(0)
      } else {
        if (mobile) await page.locator('[data-sidebar="trigger"]').click()
        await page.getByRole("link", { name: "工作台", exact: true }).click()
        await page.waitForURL("/")
        await expect(page.locator("#case-picker")).toHaveCount(0)
        expect(await picker.evaluate((element) => element.isConnected)).toBe(
          false,
        )
      }
    } finally {
      releaseResponse()
    }
    const first = await response
    expect(first.status()).toBe(201)
    const saved = await first.json()
    expect(saved.id).toBe(rows[0].id)
    await expect(page).toHaveURL(`/shipments/${saved.id}`)
    expect(errors).toEqual([])
    expect(copies).toBe(1)
    expect(
      await (await request.get("/api/v1/shipments/", { headers })).json(),
    ).toEqual(rows)
    await expect(
      page.getByText(saved.order_reference, { exact: true }),
    ).toBeVisible()
    const exits = await page.evaluate(() => (window as any).caseExits)
    expect(exits).toHaveLength(mobile || scenario === "离开页面" ? 0 : 1)
    if (!mobile && scenario === "切换模式") {
      expect(exits[0].options.duration).toBeLessThanOrEqual(400)
      for (const frame of exits[0].frames)
        expect(Object.keys(frame).sort()).toEqual(["opacity", "transform"])
    }
    await page.reload()
    await expect(
      page.getByText("商品金额 USD 20.10", { exact: true }),
    ).toBeVisible()
    await page.goto("/shipments")
    const secondResponse = page.waitForResponse(
      (r) =>
        r.url().endsWith("/cases/small-parcel/copy") &&
        r.request().method() === "POST",
    )
    await page
      .getByRole("button", { name: "复制合成小包案例", exact: true })
      .click()
    const second = await (await secondResponse).json()
    expect(second.id).not.toBe(saved.id)
    expect(second.order_reference).not.toBe(saved.order_reference)
    expect(second.packages[0].id).not.toBe(saved.packages[0].id)
    await expect(
      page.getByText(second.order_reference, { exact: true }),
    ).toBeVisible()
    await page.getByRole("button", { name: "编辑任务", exact: true }).click()
    await page.getByLabel("收件人", { exact: true }).fill("独立副本")
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(page.getByText("版本 2", { exact: true })).toBeVisible()
    await page.goto(`/shipments/${saved.id}`)
    await expect(page.getByText("版本 1", { exact: true })).toBeVisible()
    await expect(page.getByText("独立副本", { exact: true })).toHaveCount(0)
  })
}
