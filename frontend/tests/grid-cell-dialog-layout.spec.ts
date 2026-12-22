import { expect, test } from "@playwright/test"

import { createPostgresConnector } from "./utils/connectors"
import { openNode, showOnlySchema } from "./utils/catalog"
import { login } from "./utils/login"
import { deleteConnector, openConnector } from "./utils/workspace"

for (const theme of ["light", "dark"] as const) {
  test(`JSON and scalar cell editors keep their window composition in ${theme}`, async ({ page }) => {
    const name = `e2e-cell-layout-${theme}-${Date.now()}`
    await page.emulateMedia({ colorScheme: theme })
    await login(page)
    await createPostgresConnector(page, name)
    await page.getByTestId("toast").filter({ hasText: "Connection saved" })
      .getByRole("button", { name: "Dismiss", exact: true }).click()
    try {
      await openConnector(page, name)
      await showOnlySchema(page, "demo_lab")
      await openNode(page, "audit_events")

      // An editable JSON cell opens the code editor on a plain double-click
      // (D24), in the wide-form window; the read-only viewer is what a cell
      // that cannot be edited has instead.
      await page.getByTestId("grid-cell-0-payload").dblclick()
      const codeEditor = page.getByRole("dialog").filter({ has: page.getByTestId("grid-cell-editor") })
      const codeRect = await codeEditor.boundingBox()
      await expect(page.getByTestId("grid-cell-editor").locator(".cm-content")).toContainText('"source"')
      // The code text at the reader's editor size (D48), stepped from the
      // smaller and larger buttons at the type line's right end, like any
      // other editor's.
      const drawnSize = () =>
        page.getByTestId("grid-cell-editor").locator(".cm-content")
          .evaluate((node) => getComputedStyle(node).fontSize)
      await expect.poll(drawnSize).toBe("13px")
      await page.getByTestId("grid-edit-text-larger").click()
      await expect.poll(drawnSize).toBe("14px")
      await page.getByTestId("grid-edit-text-smaller").click()
      await expect.poll(drawnSize).toBe("13px")
      await expect(page.getByTestId("grid-edit-copy")).toBeVisible()
      expect(await codeEditor.boundingBox()).toEqual(codeRect)
      await codeEditor.screenshot({ path: `test-results/grid-cell-json-editor-${theme}.png`, animations: "disabled" })
      await codeEditor.getByRole("button", { name: "Cancel", exact: true }).click()
      await expect(page.getByTestId("grid-cell-editor")).toHaveCount(0)

      await openNode(page, "projects")
      await page.getByTestId("grid-cell-0-budget").dblclick()
      const editorContent = page.getByTestId("grid-cell-editor")
      const editor = page.getByRole("dialog").filter({ has: editorContent })
      const editorRect = await editor.boundingBox()
      const value = page.getByTestId("grid-edit-value")
      // A scalar keeps its one-line field, with no text-size buttons beside it.
      await expect(page.getByTestId("grid-edit-text-larger")).toHaveCount(0)
      const valueBox = await value.boundingBox()
      const labelBox = await editor.getByText("Value", { exact: true }).boundingBox()
      if (!valueBox || !labelBox) throw new Error("Missing editor field or label")
      expect(labelBox.x + labelBox.width).toBeLessThan(valueBox.x)
      expect(valueBox.height).toBeLessThanOrEqual(36)

      await page.route("**/api/v1/connectors/*/rows/cell", (route) => route.fulfill({
        status: 400,
        json: { detail: "This value cannot be stored in the selected column" },
      }))
      await page.getByTestId("grid-edit-save").click()
      // Said under the value it is about, as any field's error is (D187).
      await expect(editor.getByRole("alert")).toContainText("cannot be stored")
      await expect(page.getByTestId("grid-edit-save")).toBeEnabled()
      expect(await editor.boundingBox()).toEqual(editorRect)
      await value.focus()
      await editor.screenshot({ path: `test-results/grid-cell-editor-${theme}.png`, animations: "disabled" })

      await page.setViewportSize({ width: 390, height: 500 })
      await expect.poll(async () => {
        const box = await editor.boundingBox()
        return box !== null && box.x >= 0 && box.y >= 0 && box.x + box.width <= 390
      }).toBe(true)
      await expect.poll(async () => {
        const label = await editor.getByText("Value", { exact: true }).boundingBox()
        const field = await value.boundingBox()
        return label && field ? field.y - label.y - label.height : -1
      }).toBeGreaterThanOrEqual(0)
      await expect.poll(() => editorContent.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
      await expect(editor.getByRole("button", { name: "Save", exact: true })).toBeInViewport()
      await editor.screenshot({ path: `test-results/grid-cell-editor-${theme}-narrow.png`, animations: "disabled" })
      await editor.getByRole("button", { name: "Cancel", exact: true }).click()
    } finally {
      await deleteConnector(page, name)
    }
  })
}
