import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"

import { catalogAction, catalogCheck, openNode, showOnlySchema } from "./utils/catalog"
import { createFileConnector, createPostgresConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { deleteConnector, openConnector, rowsTabs } from "./utils/workspace"

/**
 * No press looks stuck (D537).
 *
 * The server is held back two seconds, as a remote source holds it, and each
 * scenario asks what is on screen well before the answer: the result opened
 * early, or the pressed control saying it is working. Silence for the whole
 * wait is what this checks against.
 */
const HELD_MS = 2000
/** Past the kit's threshold (about 300 ms) and well short of the held answer. */
const SOON_MS = 1200

async function hold(page: Page, pattern: string, method = "POST") {
  await page.route(pattern, async (route) => {
    if (route.request().method() !== method) return route.continue()
    await new Promise((resolve) => setTimeout(resolve, HELD_MS))
    await route.continue()
  })
}

test("Open as query opens the console at once, and Run says it is starting from the keyboard", async ({
  page,
}) => {
  const name = `e2e-press-query-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await showOnlySchema(page, "demo_lab")
  await openNode(page, "projects")

  await hold(page, "**/api/v1/queries/connectors/*/generate")
  await page.getByTestId("grid-query").click()

  // The console is there before its text: its bar now, the wait inside it.
  await expect(page.getByTestId("query-bar")).toBeVisible({ timeout: SOON_MS })
  await expect(page.getByTestId("query-filling").locator(".q-spinner")).toBeVisible({ timeout: SOON_MS })
  const editor = page.locator(".cm-content")
  await expect(editor).toContainText("SELECT")
  await expect(page.getByTestId("query-filling")).toHaveCount(0)

  // Ctrl+Enter presses no button; Run says the run is on its way all the same.
  await hold(page, "**/api/v1/queries/runs")
  await editor.click()
  await page.keyboard.press("ControlOrMeta+Enter")
  await expect(page.getByTestId("query-run").locator(".q-spinner")).toBeVisible({ timeout: SOON_MS })
  await expect(page.getByTestId("grid-cell-0-0")).toBeVisible({ timeout: 15000 })

  await deleteConnector(page, name)
})

test("a download from the catalog's menu spins the menu's button until it starts", async ({ page }) => {
  const name = `e2e-press-download-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await openConnector(page, name)

  await catalogCheck(page, "logo.png").click()
  await hold(page, "**/api/v1/connectors/*/actions/*/download")
  const started = page.waitForEvent("download")
  await catalogAction(page, "download")

  // The menu has gone; the button that opened it is what says so.
  const menuButton = page.getByTestId("catalog-actions")
  await expect(menuButton).toHaveAttribute("aria-busy", "true", { timeout: SOON_MS })
  await expect(menuButton.locator(".q-spinner")).toBeVisible({ timeout: SOON_MS })
  expect((await started).suggestedFilename()).toBe("logo.png")
  await expect(menuButton.locator(".q-spinner")).toHaveCount(0)

  await deleteConnector(page, name)
})

test("a dialog's command waits on its own button and takes no second press", async ({ page }) => {
  const name = `e2e-press-dialog-${Date.now()}`
  const folder = `held-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await openConnector(page, name)

  let sent = 0
  await page.route("**/api/v1/connectors/*/actions/create_folder", async (route) => {
    if (route.request().method() !== "POST") return route.continue()
    sent += 1
    await new Promise((resolve) => setTimeout(resolve, HELD_MS))
    await route.continue()
  })
  await catalogAction(page, "create_folder")
  await page.getByTestId("action-dialog").getByRole("textbox").first().fill(folder)
  const submit = page.getByTestId("action-submit")
  await submit.click()

  await expect(submit).toHaveAttribute("aria-busy", "true", { timeout: SOON_MS })
  await expect(submit.locator(".q-spinner")).toBeVisible({ timeout: SOON_MS })
  // A second press while it waits is refused by the kit, not sent again.
  await submit.click({ force: true })
  await expect(page.getByTestId("catalog-list")).toContainText(folder)
  expect(sent).toBe(1)

  await deleteConnector(page, name)
})

test("following a key opens the tab it leads to at once and fills it when the source answers", async ({
  page,
}) => {
  const name = `e2e-press-follow-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await showOnlySchema(page, "demo_lab")
  await openNode(page, "projects")
  await expect(page.getByTestId("grid-cell-0-organization_id")).toBeVisible()

  await hold(page, "**/api/v1/connectors/*/references")
  await page.getByTestId("grid-cell-0-organization_id").hover()
  await page.getByTestId("grid-follow-0-organization_id").click()
  await page.getByTestId("menu-item-projects_organization_id_fkey").click()

  // The tab is there before the answer, titled as the rows tab will be, and
  // drawn as the table it will become: its rows to come, its commands greyed.
  const standIn = page.locator('[data-testid^="workspace-tab-following:"]')
  await expect(standIn).toContainText("organizations", { timeout: SOON_MS })
  await expect(standIn).not.toContainText("public.")
  const waiting = page.getByTestId("following-panel")
  await expect(waiting.getByTestId("grid-skeleton")).toBeVisible({ timeout: SOON_MS })
  await expect(waiting.getByRole("button", { name: "The table is opening" }).first()).toBeDisabled()
  await expect(rowsTabs(page)).toHaveCount(1)

  // The rows take its place.
  await expect(rowsTabs(page)).toHaveCount(2)
  await expect(standIn).toHaveCount(0)
  await expect(rowsTabs(page).last()).toContainText("organizations")
  await expect(page.getByTestId("grid-page-range")).toHaveText("Rows 1–1")

  await deleteConnector(page, name)
})
