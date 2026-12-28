import { expect, test } from "@playwright/test"

import { login } from "./utils/login"
import { chooseTheme } from "./utils/theme"

for (const theme of ["light", "dark"] as const) {
  test(`AI settings form and archive remain usable in ${theme}`, async ({ page }) => {
    await login(page)
    await chooseTheme(page, theme)
    await page.route(/\/api\/v1\/ai\/conversations\?archived=true/, (route) => route.fulfill({ json: {
      data: [
        { id: "layout-archived-1", title: "First archived chat" },
        { id: "layout-archived-2", title: "Second archived chat" },
      ],
      count: 2,
    } }))
    // Unmocked, the quick archive list brings whatever the database holds
    // into a count this test owns. That list answers with a bare array,
    // unlike the conversations' page.
    await page.route(/\/api\/v1\/ai\/quick-chats\?archived=true/, (route) => route.fulfill({ json: [] }))
    await page.getByTestId("space-ai").click()
    const ordinary = await page.getByTestId("ai-new-chat").first().boundingBox()
    // The gear opens the agent's section of Preferences, Models first; the
    // other parts are chosen from the list under that section.
    await page.getByTestId("ai-open-settings").click()
    await page.waitForURL("/preferences/ai/models")
    const settings = page.getByTestId("ai-settings")
    await expect(settings).toBeVisible()
    await expect.poll(() => page.getByTestId("ai-model").evaluate((el) =>
      el.querySelector(".q-field")?.classList.contains("q-field--outlined") ?? false
    )).toBe(true)
    await expect(page.getByTestId("ai-effort")).toBeVisible()
    await page.getByTestId("preferences-part-ai-confirmations").click()
    await expect(page.getByTestId("ai-allow-all")).toBeVisible()
    await page.getByTestId("preferences-part-ai-archive").click()
    const archived = settings.locator('[data-testid^="ai-archived-"]')
    await expect(archived).toHaveCount(2)
    await expect(archived.nth(1)).toHaveCSS("border-top-width", "1px")
    // A row of the archive has room for the ordinary buttons, not a cell's.
    for (const button of ["ai-restore-layout-archived-1", "ai-delete-layout-archived-1"]) {
      expect((await page.getByTestId(button).boundingBox())?.height).toBe(ordinary?.height)
    }
    await page.screenshot({ path: `test-results/ai-settings-${theme}.png` })
    await page.setViewportSize({ width: 390, height: 720 })
    await page.getByTestId("preferences-part-ai-models").click()
    await expect.poll(() => settings.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
    await page.getByTestId("ai-model").scrollIntoViewIfNeeded()
    await expect(page.getByTestId("ai-model")).toBeInViewport()
    await page.getByTestId("preferences-part-ai-confirmations").click()
    await page.getByTestId("ai-allow-all").scrollIntoViewIfNeeded()
    await expect(page.getByTestId("ai-allow-all")).toBeInViewport()
    await page.getByTestId("preferences-part-ai-archive").click()
    await page.getByTestId("ai-restore-layout-archived-2").scrollIntoViewIfNeeded()
    await expect(page.getByTestId("ai-restore-layout-archived-2")).toBeInViewport()
    await page.screenshot({ path: `test-results/ai-settings-${theme}-narrow.png` })
  })
}
