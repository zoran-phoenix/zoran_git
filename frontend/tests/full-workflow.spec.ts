// Real local services; provider semantics are covered separately and remain pending.
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task18"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

test("两普通账号与管理员隔离 多包裹四单报价审核预算", async ({ page, request }) => {
  const login = async (email: string, password: string) => {
    const response = await request.post("/api/v1/login/access-token", { form: { username: email, password } })
    expect(response.status()).toBe(200)
    return { Authorization: `Bearer ${(await response.json()).access_token}` }
  }
  let admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
  const me = await (await request.get("/api/v1/users/me", { headers: admin })).json()
  if (me.must_change_password) {
    const temporary = randomUUID()
    expect((await request.patch("/api/v1/users/me/password", { headers: admin, data: { current_password: env.TEST_FIRST_SUPERUSER_PASSWORD, new_password: temporary } })).status()).toBe(200)
    admin = await login(env.TEST_FIRST_SUPERUSER, temporary)
    expect((await request.patch("/api/v1/users/me/password", { headers: admin, data: { current_password: temporary, new_password: env.TEST_FIRST_SUPERUSER_PASSWORD } })).status()).toBe(200)
    admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
  }
  const owners = []
  for (let i = 0; i < 2; i++) {
    const email = `full-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post("/api/v1/users/", { headers: admin, data: { email, password: initial } })).status()).toBe(200)
    let headers = await login(email, initial)
    expect((await request.patch("/api/v1/users/me/password", { headers, data: { current_password: initial, new_password: password } })).status()).toBe(200)
    headers = await login(email, password)
    const response = await request.post("/api/v1/shipments/cases/normal/copy", { headers })
    expect(response.status()).toBe(201)
    const shipment = await response.json()
    expect(shipment.packages).toHaveLength(2)
    owners.push({ email, password, headers, shipment })
  }
  expect(owners[0].shipment.id).not.toBe(owners[1].shipment.id)
  for (const headers of [owners[1].headers, admin]) {
    expect((await request.get(`/api/v1/shipments/${owners[0].shipment.id}`, { headers })).status()).toBe(404)
  }
  const owner = owners[0]
  const special = await request.post("/api/v1/shipments/cases/four-documents/copy", { headers: owner.headers })
  expect(special.status()).toBe(201)
  await page.goto("/login")
  await page.getByTestId("email-input").fill(owner.email)
  await page.getByTestId("password-input").fill(owner.password)
  await page.getByRole("button", { name: "登录", exact: true }).click()
  await page.waitForURL("/")
  await page.goto(`/shipments/${owner.shipment.id}`)
  await page.getByRole("button", { name: "生成模拟报价", exact: true }).click()
  await expect(page.getByRole("region", { name: "报价记录 1", exact: true })).toContainText("模拟 · CNY")
  await page.getByRole("button", { name: "运行本地审核", exact: true }).click()
  await expect(page.getByText("当前报告", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
  await page.getByLabel("助手消息").fill("查报价")
  await page.getByRole("button", { name: "发送请求", exact: true }).click()
  await expect(page.getByText("模型未配置、未选定或未授权", { exact: true })).toBeVisible()
})
