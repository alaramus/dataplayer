import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"

import { login } from "./utils/login"

/**
 * What an account chose for itself, on a page of its own.
 *
 * The one scenario worth a browser: a preference is kept by the server, so
 * the proof is that it is still there after a reload — which is exactly what
 * a unit test of the same screen cannot say.
 */

const CHECKS = "preference-connector-checks"
const DEFAULT_LABEL = "Every 15 seconds"

async function openPreferences(page: Page) {
  await page.getByTestId("user-menu").click()
  await page.getByTestId("menu-item-preferences").click()
  await page.waitForURL("/preferences")
}

/** Choose one, and wait for the server to have taken it rather than for a toast. */
async function choose(page: Page, label: string) {
  const saved = page.waitForResponse(
    (response) =>
      response.request().method() === "PATCH" &&
      response.url().endsWith("/users/me/preferences")
  )
  await page.getByTestId(CHECKS).click()
  await page.getByRole("option", { name: label, exact: true }).click()
  await saved
}

/** A select states its answer in an outlined field carrying its name. */
async function expectField(page: Page, testId: string, label: string) {
  const control = page.getByTestId(testId)
  const field = page.locator(".q-field").filter({ has: control }).first()
  await expect(field).toHaveClass(/q-field--outlined/)
  await expect(control).toHaveAttribute("aria-label", label)
}

/** A token as the browser resolves it, so a colour is compared with a colour. */
async function token(page: Page, name: string): Promise<string> {
  return page.evaluate((property) => {
    const probe = document.createElement("span")
    probe.style.color = `var(${property})`
    document.body.appendChild(probe)
    const value = getComputedStyle(probe).color
    probe.remove()
    return value
  }, name)
}

/** What the menu says is on, which is where a select states its answer. */
async function expectChosen(page: Page, label: string) {
  await page.getByTestId(CHECKS).click()
  await expect(page.getByRole("option", { name: label, exact: true })).toHaveAttribute(
    "aria-selected",
    "true"
  )
  await page.keyboard.press("Escape")
}

test("keeps how often connections are checked", async ({ page }) => {
  await login(page)
  await openPreferences(page)
  await expect(page.getByTestId("preferences")).toBeVisible()
  // The theme lives in the General section the address opens.
  await expectField(page, "preference-theme", "Theme")
  // So does how full the person's own storage is (D324).
  await expect(page.getByTestId("preference-storage")).toContainText(/in use/)
  await page.getByTestId("preferences").screenshot({ path: "test-results/preferences-general.png" })

  const connections = page.getByTestId("preferences-section-connections")
  await connections.click()
  // The pointer is still on it after the press: what is shown wears the
  // current ground (D186) at once, not the hover it arrived under.
  await expect(connections).toHaveAttribute("aria-current", "page")
  const current = await token(page, "--dp-tab-current")
  expect(await connections.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe(current)

  const checks = page.locator(".q-field").filter({ has: page.getByTestId(CHECKS) }).first()
  await expect(checks.locator(".q-field__control")).toHaveCSS("height", "32px")
  await expectField(page, CHECKS, "How often connections are checked")

  await choose(page, "Every 5 minutes")

  // The server holds it and not this tab: a reload is what tells them apart.
  await page.reload()
  await expectChosen(page, "Every 5 minutes")

  // Back to the default, so a scenario about a dot still has one.
  await choose(page, DEFAULT_LABEL)
  await page.reload()
  await expectChosen(page, DEFAULT_LABEL)

  await page.getByTestId("back-to-workspace").click()
  await page.waitForURL("/")
})

test("the animated background is switched under Appearance", async ({ page }) => {
  await login(page)
  await openPreferences(page)
  const background = page.getByTestId("preference-animated-background")
  await expect(background).toBeVisible()
  await expect(background).toHaveAttribute("aria-checked", "true")
  await background.click()
  await expect(background).toHaveAttribute("aria-checked", "false")

  await page.reload()
  await expect(page.getByTestId("preference-animated-background")).toHaveAttribute("aria-checked", "false")
})
