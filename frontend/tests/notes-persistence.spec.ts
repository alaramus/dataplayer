import { randomUUID } from "node:crypto"

import { expect, test } from "@playwright/test"

import { login } from "./utils/login"

test("a saved note survives a page reload", async ({ page }) => {
  await login(page)
  const title = `notes-e2e-${randomUUID()}`
  const body = "A note saved on the server"
  const rail = page.getByTestId("tool-rail-right-bottom")
  await rail.getByTestId("command-notes").click()
  const panel = page.getByTestId("window-personal-notes")
  await panel.getByTestId("notes-new").click()
  const saved = page.waitForResponse((response) => {
    const request = response.request()
    if (request.method() !== "PUT" || !new URL(response.url()).pathname.includes("/api/v1/notes/")) return false
    const data = request.postDataJSON() as { title: string; body: string }
    return data.title === title && data.body === body && response.ok()
  })
  await panel.getByTestId("notes-title").fill(title)
  await panel.getByTestId("notes-body").locator(".cm-content").fill(body)
  const response = await saved
  await response.finished()
  const note = await response.json() as { id: string }
  const headers = await response.request().allHeaders()
  try {
    await page.reload()
    await rail.getByTestId("command-notes").click()
    const row = panel.getByTestId("notes-item").filter({ hasText: title })
    await expect(row).toBeVisible()
    await row.getByRole("button").first().click()
    await expect(panel.getByTestId("notes-body").locator(".cm-content")).toHaveText(body)
  } finally {
    await page.request.post(new URL("/api/v1/notes/delete", response.url()).href, {
      headers: { authorization: headers.authorization },
      data: { ids: [note.id] },
    })
  }
})
