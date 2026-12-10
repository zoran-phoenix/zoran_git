import { expect, test } from "@playwright/test"
import { readFileSync } from "node:fs"
import { parse } from "dotenv"

const env = parse(readFileSync(new URL(`../../${process.env.PLAYWRIGHT_ENV_FILE ?? ".env"}`, import.meta.url)))

test.use({
  storageState: { cookies: [], origins: [] },
  launchOptions: { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH },
})

test.beforeEach(async ({ page }) => {
  await page.goto("/login")
  await page.getByTestId("email-input").fill(env.TEST_FIRST_SUPERUSER)
  await page.getByTestId("password-input").fill(env.TEST_FIRST_SUPERUSER_PASSWORD)
  const loginResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/v1/login/access-token",
  )
  await page.getByRole("button", { name: "登录", exact: true }).click()
  const response = await loginResponse
  expect(new URL(response.url()).origin).toBe(new URL(page.url()).origin)
  expect(response.status()).toBe(200)
  await expect(page.locator('[data-sidebar="trigger"]')).toBeVisible()
})

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test(`desktop sidebar uses compositor motion (${reducedMotion})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion })
    const sidebar = page.locator('[data-slot="sidebar"][data-state]')
    await expect(sidebar).toHaveAttribute("data-state", "expanded")
    await page.locator('[data-sidebar="trigger"]').click()
    await expect(sidebar).toHaveAttribute("data-state", "collapsed")
    const motion = await page.locator('[data-slot="sidebar-container"]').evaluate((el) => ({
      property: getComputedStyle(el).transitionProperty,
      duration: getComputedStyle(el).transitionDuration,
    }))
    expect(motion.property.split(", ").every((property) =>
      ["transform", "translate", "scale", "rotate", "opacity", "none"].includes(property),
    )).toBe(true)
    if (reducedMotion === "reduce") expect(motion.property).toBe("none")
    const label = page.locator('[data-sidebar="menu-button"] span').first()
    await expect(label).toHaveCSS("opacity", "0")
    await expect(page.locator('[data-slot="sidebar-container"]')).toHaveCSS("width", "48px")
    const transitions = await sidebar.locator(
      '[data-slot="sidebar-gap"], [data-slot="sidebar-container"], [data-sidebar="menu-button"], [data-slot="sidebar-group-label"]',
    ).evaluateAll((elements) =>
      elements.filter((el) => getComputedStyle(el).transitionDuration !== "0s")
        .map((el) => getComputedStyle(el).transitionProperty),
    )
    expect(transitions.flatMap((value) => value.split(", ")).some((property) =>
      /^(all|width|height|padding|margin|left|right|top|bottom)$/.test(property),
    )).toBe(false)
    await page.locator('[data-sidebar="trigger"]').click()
    await expect(sidebar).toHaveAttribute("data-state", "expanded")
    await expect(label).toHaveCSS("opacity", "1")
    await expect(page.locator('[data-slot="sidebar-container"]')).toHaveCSS("width", "256px")
  })

  test(`mobile sidebar touch target and drawer (${reducedMotion})`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.emulateMedia({ reducedMotion })
    const trigger = page.locator('[data-sidebar="trigger"]')
    const box = await trigger.boundingBox()
    expect(box!.width).toBeGreaterThanOrEqual(44)
    expect(box!.height).toBeGreaterThanOrEqual(44)
    await trigger.click()
    const drawer = page.getByRole("dialog")
    await expect(drawer).toBeVisible()
    const timing = await drawer.evaluate((el) => ({
      duration: getComputedStyle(el).animationDuration,
      animation: getComputedStyle(el).animationName,
      transition: getComputedStyle(el).transitionProperty,
    }))
    if (reducedMotion === "reduce") {
      expect(timing.animation).toBe("none")
      expect(timing.transition).toBe("none")
    } else {
      expect(Number.parseFloat(timing.duration)).toBeLessThanOrEqual(0.4)
    }
    await drawer.getByRole("link", { name: "工作台", exact: true }).click()
    await expect(drawer).toBeHidden()
  })
}
