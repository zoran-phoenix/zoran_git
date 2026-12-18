import { expect, test } from "@playwright/test"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env"}`, import.meta.url)))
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
    const checkExit = async (buttonName: string, selector: string) => {
      const frames = await page
        .getByRole("button", { name: buttonName, exact: true })
        .evaluate((button, selector) => {
          const target = button.closest(selector)!
          ;(button as HTMLButtonElement).click()
          return {
            attached: target.isConnected,
            animations: target.getAnimations().map((a) => ({
              duration: a.effect!.getTiming().duration,
              frames: (a.effect as KeyframeEffect).getKeyframes(),
            })),
          }
        }, selector)
      if (!mobile) {
        expect(frames.attached).toBe(true)
        expect(
          frames.animations.some(
            (a) =>
              Number(a.duration) > 0 &&
              Number(a.duration) <= 400 &&
              a.frames.some((f) => f.opacity === "0" && f.transform),
          ),
        ).toBe(true)
      } else expect(frames.animations).toEqual([])
    }
    await checkExit("取消", "form")
    await expect(
      page.getByRole("button", { name: "创建任务", exact: true }),
    ).toBeVisible()
    await page.getByRole("button", { name: "创建任务", exact: true }).click()
    for (const [add, remove, id] of [
      ["添加商品", "移除商品 2", "item-row"],
      ["添加包裹", "移除包裹 2", "package-row"],
      ["添加装箱行", "移除装箱行 2", "allocation-row"],
    ]) {
      await page.getByRole("button", { name: add, exact: true }).click()
      await checkExit(remove, "fieldset")
      await expect(page.getByTestId(id)).toHaveCount(1)
    }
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
    // A valid two-allocation form must not POST its old rows during removal.
    const posts: { allocations: { item_id: string }[] }[] = []
    page.on("request", (request) => {
      if (request.method() === "POST" && request.url().endsWith("/shipments/"))
        posts.push(request.postDataJSON())
    })
    const removal = await page
      .getByRole("button", { name: "移除装箱行 2", exact: true })
      .evaluate((button) => {
        const row = button.closest("fieldset")!
        const form = button.closest("form")!
        const save = form.querySelector<HTMLButtonElement>(
          'button[type="submit"]',
        )!
        ;(button as HTMLButtonElement).click()
        // Hold the real exit animation open while exercising keyboard submission.
        const animations = row.getAnimations()
        for (const animation of animations) animation.pause()
        save.click()
        save.click()
        form.requestSubmit()
        form.requestSubmit()
        return { disabled: save.disabled, animations: animations.length }
      })
    if (!mobile) {
      await page.getByLabel("订单引用", { exact: true }).press("Enter")
      await page.waitForTimeout(50)
      expect(posts, "no stale allocation POST within the exit window").toEqual(
        [],
      )
      expect(removal.disabled).toBe(true)
      expect(removal.animations).toBeGreaterThan(0)
      await page
        .getByTestId("allocation-row")
        .nth(1)
        .evaluate((row) => {
          for (const animation of row.getAnimations()) animation.play()
        })
    } else {
      await page.waitForTimeout(50)
      expect(
        posts,
        "same-tick submit waits for the reduced-motion state commit",
      ).toEqual([])
      expect(removal.animations).toBe(0)
    }
    await expect(page.getByTestId("allocation-row")).toHaveCount(1)
    await expect(
      page.getByRole("button", { name: "保存任务", exact: true }),
    ).toBeEnabled()
    const afterRemoval = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().endsWith("/shipments/"),
    )
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    // Remaining rows are intentionally incomplete: the real API rejects them.
    expect((await afterRemoval).status()).toBe(422)
    expect(posts).toHaveLength(1)
    expect(posts[0].allocations).toHaveLength(1)
    await page.getByRole("button", { name: "添加装箱行", exact: true }).click()
    const restored = page.getByTestId("allocation-row").nth(1)
    await restored
      .getByLabel("商品", { exact: true })
      .selectOption({ label: "B" })
    await restored
      .getByLabel("包裹", { exact: true })
      .selectOption({ label: "2" })
    await restored.getByLabel("装箱数量").fill("10")
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    await expect(page.getByText("版本 1", { exact: true })).toBeVisible()
    await page.reload()
    await expect(page.getByText(order, { exact: true })).toBeVisible()
    await expect(
      page.getByText("商品金额 USD 20.10", { exact: true }),
    ).toBeVisible()
    await page.getByRole("button", { name: "编辑任务" }).click()
    await checkExit("取消", "form")
    await expect(page.getByText("版本 1", { exact: true })).toBeVisible()
    await page.getByRole("button", { name: "编辑任务", exact: true }).click()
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
    await page.getByRole("button", { name: "编辑任务", exact: true }).click()
    await page.getByLabel("收件人", { exact: true }).fill("A unsaved edit")
    const userHeaders = await login(email, password)
    const path = `/api/v1/shipments/${page.url().split("/").pop()}`
    const {
      id: _id,
      owner_id: _owner,
      version,
      quote_version: _quoteVersion,
      total_amount: _total,
      ...current
    } = await (await request.get(path, { headers: userHeaders })).json()
    const updated = await request.put(path, {
      headers: userHeaders,
      data: {
        ...current,
        allocations: current.allocations.map(
          ({ sku: _sku, ...row }: { sku: string }) => row,
        ),
        recipient: "B API edit",
        expected_version: version,
      },
    })
    expect(updated.status()).toBe(200)
    // React Query refetches on visibility restoration; observe the real GET.
    await page.evaluate(() => {
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "hidden",
      })
      window.dispatchEvent(new Event("visibilitychange"))
    })
    const refreshed = page.waitForResponse(
      (r) => r.url().endsWith(path) && r.request().method() === "GET",
    )
    await page.evaluate(() => {
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "visible",
      })
      window.dispatchEvent(new Event("visibilitychange"))
    })
    expect((await (await refreshed).json()).version).toBe(3)
    await expect(page.getByLabel("收件人", { exact: true })).toHaveValue(
      "A unsaved edit",
    )
    const submitted = page.waitForResponse(
      (r) => r.url().endsWith(path) && r.request().method() === "PUT",
    )
    await page.getByRole("button", { name: "保存任务", exact: true }).click()
    expect((await submitted).status()).toBe(409)
    expect(
      (await (await request.get(path, { headers: userHeaders })).json())
        .recipient,
    ).toBe("B API edit")
    await expect(page.getByRole("alert")).toContainText("任务已更新")
    await page.goto("/shipments")
    await expect(page.getByRole("link", { name: order })).toBeVisible()
  })
}
