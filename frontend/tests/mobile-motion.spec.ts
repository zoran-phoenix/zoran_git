import { readFileSync } from "node:fs"
import { randomUUID } from "node:crypto"
import { expect, test } from "@playwright/test"
import { parse } from "dotenv"

test.use({ storageState: { cookies: [], origins: [] }, launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }, trace: "off", screenshot: "off", video: "off" })

for (const reduced of [false, true]) {
  test(`390px 报价复核助手触控与动效 ${reduced ? "减少动态" : "普通动态"}`, async ({ page, request }) => {
    const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env.task18"}`, import.meta.url)))
    const login = async (email: string, password: string) => {
      const response = await request.post("/api/v1/login/access-token", { form: { username: email, password } })
      expect(response.status()).toBe(200)
      return { Authorization: `Bearer ${(await response.json()).access_token}` }
    }
    const admin = await login(env.TEST_FIRST_SUPERUSER, env.TEST_FIRST_SUPERUSER_PASSWORD)
    const email = `motion-${randomUUID()}@example.com`, initial = randomUUID(), password = randomUUID()
    expect((await request.post("/api/v1/users/", { headers: admin, data: { email, password: initial } })).status()).toBe(200)
    let headers = await login(email, initial)
    expect((await request.patch("/api/v1/users/me/password", { headers, data: { current_password: initial, new_password: password } })).status()).toBe(200)
    headers = await login(email, password)
    const response = await request.post("/api/v1/shipments/cases/normal/copy", { headers })
    expect(response.status()).toBe(201)
    const shipment = await response.json()
    await page.setViewportSize({ width: 390, height: 844 })
    await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" })
    await page.goto("/login")
    await page.getByTestId("email-input").fill(email)
    await page.getByTestId("password-input").fill(password)
    await page.getByRole("button", { name: "登录", exact: true }).click()
    await page.waitForURL("/")
    await page.goto(`/shipments/${shipment.id}`)
    await page.getByRole("button", { name: "生成模拟报价", exact: true }).click()
    await expect(page.getByRole("region", { name: "报价记录 1", exact: true })).toBeVisible()
    await page.getByRole("button", { name: "运行本地审核", exact: true }).click()
    await expect(page.getByText("当前报告", { exact: true })).toBeVisible()
    const inspect = async (selector: string) => {
      const failures = await page.locator(selector).evaluateAll(roots => {
        const errors: string[] = []
        const seconds = (value: string) => value.split(",").map(v => parseFloat(v) * (v.trim().endsWith("ms") ? 1 : 1000))
        for (const root of roots) for (const node of [root, ...root.querySelectorAll("*")]) {
          const el = node as HTMLElement, style = getComputedStyle(el), box = el.getBoundingClientRect()
          if (!box.width || !box.height || style.visibility === "hidden" || style.display === "none") continue
          const label = `${el.tagName}:${el.getAttribute("aria-label") ?? el.textContent?.slice(0, 18)}`
          if (el.matches("button,select,input:not([type=hidden]),textarea,summary,a[href]")) {
            if (box.height < 44 || box.width < 44) errors.push(`${label} target ${box.width}x${box.height}`)
            if (el.matches("input,select,textarea") && parseFloat(style.fontSize) < 16) errors.push(`${label} font`)
          }
          if (style.willChange !== "auto") errors.push(`${label} static will-change`)
          if (style.filter !== "none" || style.backdropFilter !== "none") errors.push(`${label} filter`)
          if (seconds(style.transitionDuration).some(v => v > 0)) {
            if (style.transitionProperty.split(",").some(v => !["transform", "opacity"].includes(v.trim()))) errors.push(`${label} transition ${style.transitionProperty}`)
            if (seconds(style.transitionDuration).some(v => v > (el.matches("button") ? 200 : 400))) errors.push(`${label} duration`)
          }
          if (seconds(style.animationDuration).some(v => v > 400)) errors.push(`${label} animation duration`)
        }
        return errors
      })
      expect(failures).toEqual([])
    }
    await inspect(".quote-surface, .document-surface")
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.getByRole("button", { name: "打开任务助手", exact: true }).click()
    await inspect(".assistant-surface")
    if (reduced) expect(await page.locator(".assistant-surface").evaluate(el => getComputedStyle(el).animationDuration)).toBe("0s")
    // Observe closed styles before Radix unmounts, including reduced motion.
    const exit = await page.locator(".assistant-surface").evaluate(el => new Promise<{
      name: string; duration: string; transition: string;
      animations: { duration: EffectTiming["duration"]; properties: string[] }[];
    }>(resolve => {
      const setAttribute = el.setAttribute.bind(el)
      el.setAttribute = (name, value) => {
        setAttribute(name, value)
        if (name !== "data-state" || value !== "closed") return
        const style = getComputedStyle(el)
        const animations = el.getAnimations().map(animation => ({
          duration: animation.effect!.getTiming().duration,
          properties: (animation.effect as KeyframeEffect).getKeyframes().flatMap(frame =>
            Object.keys(frame).filter(key => !["offset", "computedOffset", "easing", "composite"].includes(key))),
        }))
        el.setAttribute = setAttribute
        resolve({ name: style.animationName, duration: style.animationDuration,
          transition: style.transitionProperty, animations })
      }
      el.querySelector<HTMLButtonElement>('button[aria-label="关闭助手"]')!.click()
    }))
    if (reduced) {
      expect(exit.duration).toBe("0s")
      expect(exit.animations).toEqual([])
    } else {
      expect(exit.name).toBe("assistant-exit")
      expect(exit.animations.length).toBeGreaterThan(0)
      for (const animation of exit.animations) {
        expect(animation.duration).toBeLessThanOrEqual(400)
        expect(animation.properties.length).toBeGreaterThan(0)
        for (const property of animation.properties) expect(["transform", "opacity"]).toContain(property)
      }
      for (const property of exit.transition.split(",")) expect(["transform", "opacity"]).toContain(property.trim())
    }
    await expect(page.locator(".assistant-surface")).toHaveCount(0)
  })
}

test("业务动效源码只允许合成属性与短时长", () => {
  const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8")
  const business = css.slice(css.indexOf("/* Account lifecycle"))
  expect(business).not.toMatch(/(?:will-change|backdrop-filter|filter\s*:|transition\s*:\s*all)/)
  const transitions = [...business.matchAll(/transition(?:-property)?\s*:\s*([^;]+)/g)]
  for (const [, value] of transitions) {
    for (const item of value.split(",")) expect(item.trim()).toMatch(/^(transform|opacity|none)(\s|$)/)
    for (const duration of value.matchAll(/(\d+)ms/g)) expect(Number(duration[1])).toBeLessThanOrEqual(200)
  }
  for (const duration of business.matchAll(/animation\s*:[^;]*?(\d+)ms/g)) expect(Number(duration[1])).toBeLessThanOrEqual(400)
  expect(business).toContain("prefers-reduced-motion: reduce")
  const keyframes = [...business.matchAll(/@keyframes\s+([\w-]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g)]
  expect(keyframes.map(([, name]) => name)).toEqual(expect.arrayContaining(["identity-enter", "assistant-exit"]))
  for (const [, , body] of keyframes) {
    const declarations = [...body.matchAll(/([\w-]+)\s*:/g)]
    expect(declarations.length).toBeGreaterThan(0)
    for (const [, property] of declarations) expect(["transform", "opacity"]).toContain(property)
  }
})
