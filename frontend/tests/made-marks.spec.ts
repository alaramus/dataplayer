import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"

import { catalogAction, catalogCheck, catalogRow, openNode } from "./utils/catalog"
import { createFileConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { connectorRow, deleteConnector, openConnector } from "./utils/workspace"

/**
 * What an action made is outlined where it landed (D536).
 *
 * In the browser because the point is the screen: a file uploaded among
 * twenty like it is found by its outline, which has to fall on rows that are
 * already drawn, after the level has been read again.
 */

function marked(page: Page) {
  return page.getByTestId("catalog-list").locator('[data-revealed="true"]')
}

/** The marks go by themselves after a few seconds; a check waits them out. */
async function marksGone(page: Page) {
  await expect(page.getByTestId("catalog-list").locator("[data-revealed]")).toHaveCount(0, { timeout: 10_000 })
}

async function upload(page: Page, names: string[]) {
  await catalogAction(page, "upload")
  await page.getByTestId("action-file").setInputFiles(
    names.map((name) => ({ name, mimeType: "text/csv", buffer: Buffer.from(`id\n${name}\n`) }))
  )
  await page.getByTestId("action-submit").click()
}

test("marks the uploaded file among many like it, and every file pasted", async ({ page }) => {
  test.setTimeout(90_000)
  const name = `e2e-made-${Date.now()}`
  const folder = `made-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await openConnector(page, name)

  // A folder of this run's own, so the samples other scenarios read stay.
  await catalogAction(page, "create_folder")
  await page.getByTestId("field-name").fill(folder)
  await page.getByTestId("action-submit").click()
  await expect(marked(page)).toHaveCount(1)
  await expect(marked(page)).toHaveAttribute("data-testid", `catalog-node-${folder}`)
  await openNode(page, folder)

  const many = Array.from({ length: 20 }, (_, index) => `report-${String(index + 1).padStart(2, "0")}.csv`)
  await upload(page, many)
  await expect(catalogRow(page, "report-20.csv")).toBeVisible()
  await marksGone(page)

  // One more, among twenty that look the same: it alone is outlined.
  await upload(page, ["report-07b.csv"])
  await expect(marked(page)).toHaveCount(1)
  await expect(marked(page)).toHaveAttribute("data-testid", "catalog-node-report-07b.csv")
  await marksGone(page)

  // Three files pasted into a folder below: each one that arrived.
  await catalogAction(page, "create_folder")
  await page.getByTestId("field-name").fill("copies")
  await page.getByTestId("action-submit").click()
  await expect(catalogRow(page, "copies")).toBeVisible()
  await marksGone(page)
  for (const file of ["report-01.csv", "report-02.csv", "report-03.csv"]) {
    await catalogCheck(page, file).click()
  }
  await catalogAction(page, "client:copy")
  await openNode(page, "copies")
  await catalogAction(page, "paste")
  await expect(marked(page)).toHaveCount(3)
  await expect(catalogRow(page, "report-01.csv")).toHaveAttribute("data-revealed", "true")
  await expect(catalogRow(page, "report-03.csv")).toHaveAttribute("data-revealed", "true")

  // A filter that hides what is pasted hides its marks too, and nothing walks
  // or clears it to show them.
  await marksGone(page)
  await page.getByTestId("catalog-home").click()
  await openNode(page, folder)
  await catalogCheck(page, "report-04.csv").click()
  await catalogAction(page, "client:copy")
  await openNode(page, "copies")
  await page.getByTestId("catalog-filter").fill("report-01")
  await catalogAction(page, "paste")
  await expect(page.getByTestId("catalog-filter")).toHaveValue("report-01")
  await expect(catalogRow(page, "report-04.csv")).toHaveCount(0)
  await expect(page.getByTestId("catalog-list").locator("[data-revealed]")).toHaveCount(0)

  // Leave the storage as it was found.
  await page.getByTestId("catalog-filter").fill("")
  await page.getByTestId("catalog-home").click()
  await catalogCheck(page, folder).click()
  await catalogAction(page, "delete")
  await page.getByTestId("action-submit").click()
  await expect(catalogRow(page, folder)).toHaveCount(0)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})
