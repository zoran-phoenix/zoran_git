import { execFileSync } from "node:child_process"
import { randomUUID } from "node:crypto"
import { readFileSync } from "node:fs"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task7"}`, import.meta.url)))
test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const mobile of [false, true]) {
  test(`受保护单证持久化进度与终态 ${mobile ? "手机" : "桌面"}`, async ({ page, request }) => {
    if (mobile) { await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: "reduce" }) }
    const login = async (email: string, password: string) => {
      const response = await request.post('/api/v1/login/access-token', { form: { username: email, password } })
      expect(response.status()).toBe(200)
      return { Authorization: `Bearer ${(await response.json()).access_token}` }
    }
    let admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
    const me = await (await request.get('/api/v1/users/me', { headers: admin })).json()
    if (me.must_change_password) {
      const temp = randomUUID()
      expect((await request.patch('/api/v1/users/me/password', { headers: admin, data: { current_password: env.TEST_FIRST_SUPERUSER_PASSWORD, new_password: temp } })).status()).toBe(200)
      admin = await login(env.TEST_FIRST_SUPERUSER, temp)
      expect((await request.patch('/api/v1/users/me/password', { headers: admin, data: { current_password: temp, new_password: env.TEST_FIRST_SUPERUSER_PASSWORD } })).status()).toBe(200)
      admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
    }
    const email = `doc-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post('/api/v1/users/', { headers: admin, data: { email, password: initial } })).status()).toBe(200)
    let headers = await login(email, initial)
    expect((await request.patch('/api/v1/users/me/password', { headers, data: { current_password: initial, new_password: password } })).status()).toBe(200)
    headers = await login(email, password)
    await page.goto('/login')
    await page.getByTestId('email-input').fill(email)
    await page.getByTestId('password-input').fill(password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('/')
    await page.goto('/shipments')
    await page.getByRole('button', { name: '复制正常运输案例', exact: true }).click()
    await page.waitForURL(/\/shipments\/[a-f0-9-]+$/)
    const panel = page.getByRole('region', { name: '单证上传与处理' })
    await expect(panel.getByLabel('单证类型').locator('option')).toHaveCount(2)
    await panel.getByLabel('单证场景').selectOption('four_documents')
    await expect(panel.getByLabel('单证类型').locator('option')).toHaveCount(4)
    await panel.getByLabel('单证场景').selectOption('small_parcel')
    await panel.getByLabel('单证文件').setInputFiles({ name: 'bad.pdf', mimeType: 'application/pdf', buffer: Buffer.from('bad file') })
    await panel.getByRole('button', { name: '上传原件', exact: true }).click()
    await expect(panel.getByRole('alert')).toHaveText('文件结构或真实格式无效')
    const png = execFileSync('docker', ['compose', '--env-file', process.env.PLAYWRIGHT_ENV_FILE ?? '.env.task7', '-p', process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? 'wm-test-task7', '-f', 'compose.test.yml', 'exec', '-T', 'api', 'uv', 'run', 'python', '-c', 'import base64; from tests.api.test_files import png; print(base64.b64encode(png()).decode())'], { cwd: new URL('../../', import.meta.url), encoding: 'utf8' }).trim()
    const image = Buffer.from(png, 'base64')
    await panel.getByLabel('单证文件').setInputFiles({ name: '原件.png', mimeType: 'image/png', buffer: Buffer.concat([image, Buffer.alloc(2 * 1024 * 1024)]) })
    const response = page.waitForResponse((r) => r.url().includes('/documents/shipments/') && r.request().method() === 'POST')
    await panel.getByRole('button', { name: '上传原件', exact: true }).click()
    const doc = await (await response).json()
    await expect(panel.getByRole('status')).toContainText('排队中')
    await page.reload()
    await expect(panel.getByRole('status')).toContainText('排队中')
    let downloadAuth = false
    page.on('request', (req) => { if (req.url().includes('/original')) { expect(req.url()).not.toContain('token'); downloadAuth = Boolean(req.headers().authorization) } })
    await panel.getByRole('button', { name: '对照原文', exact: true }).click()
    await expect(panel.getByAltText('单证原文对照')).toBeVisible()
    expect(downloadAuth).toBe(true)
    expect(await panel.getByAltText('单证原文对照').getAttribute('src')).toMatch(/^blob:/)
    expect((await request.get(`/api/v1/documents/${doc.id}/original`, { headers: admin })).status()).toBe(404)
    expect((await request.get(`/api/v1/jobs/${doc.job.id}`, { headers: admin })).status()).toBe(404)
    const transition = (action: string) => execFileSync('docker', ['compose', '--env-file', process.env.PLAYWRIGHT_ENV_FILE ?? '.env.task7', '-p', process.env.PLAYWRIGHT_COMPOSE_PROJECT ?? 'wm-test-task7', '-f', 'compose.test.yml', 'exec', '-T', 'api', 'uv', 'run', 'python', '-m', 'tests.utils.task7_job', doc.job.id, action], { cwd: new URL('../../', import.meta.url), stdio: 'pipe' })
    transition('failed')
    await expect(panel.getByRole('status')).toContainText('处理失败')
    let polls = 0
    const listener = (req: { url(): string }) => { if (req.url().includes('/documents/shipments/')) polls++ }
    page.on('request', listener)
    await page.waitForTimeout(3500)
    expect(polls).toBe(0)
    await panel.getByRole('button', { name: '主动重试未完成阶段' }).click()
    await expect(panel.getByRole('status')).toContainText('排队中')
    transition('interrupted')
    await expect(panel.getByRole('status')).toContainText('处理已中断')
    await page.reload()
    await expect(panel.getByRole('status')).toContainText('处理已中断')
    await expect(panel.getByText('尚未完成识别或审核')).toBeVisible()
    await panel.getByRole('button', { name: '主动重试未完成阶段' }).click()
    await expect(panel.getByRole('status')).toContainText('排队中')
    transition('failed')
    await expect(panel.getByRole('status')).toContainText('处理失败')
    if (mobile) {
      const rect = await panel.getByRole('button', { name: '对照原文', exact: true }).boundingBox()
      expect(rect!.height).toBeGreaterThanOrEqual(44)
      expect(await panel.getByLabel('单证文件').evaluate((e) => getComputedStyle(e).fontSize)).toBe('16px')
      expect(await panel.evaluate((e) => getComputedStyle(e).animationName)).toBe('none')
    }
  })
}
