import { expect, test } from "@playwright/test"

import { login } from "./utils/login"

// Keep layout scenarios independent of the signed-in account's real notes.
test.beforeEach(async ({ page }) => {
  const notes = new Map<string, {
    id: string; title: string; body: string; revision: number; created_at: string; updated_at: string
  }>()
  await page.route("**/api/v1/notes/**", async (route) => {
    const request = route.request()
    const id = new URL(request.url()).pathname.split("/").pop() ?? ""
    if (request.method() === "GET") {
      await route.fulfill({ json: { items: [...notes.values()] } })
    } else if (request.method() === "PUT") {
      const body = request.postDataJSON() as { title: string; body: string; revision: number }
      const now = new Date().toISOString()
      const saved = {
        id, title: body.title, body: body.body, revision: body.revision + 1,
        created_at: notes.get(id)?.created_at ?? now, updated_at: now,
      }
      notes.set(id, saved)
      await route.fulfill({ json: saved })
    } else if (request.method() === "POST" && id === "delete") {
      const body = request.postDataJSON() as { ids: string[] }
      const deleted = body.ids.filter((noteId) => notes.delete(noteId)).length
      await route.fulfill({ json: { deleted } })
    } else {
      await route.continue()
    }
  })
})

test("create, switch between, edit, and delete notes from the sidebar", async ({ page }) => {
  await login(page)
  const rail = page.getByTestId("tool-rail-right-bottom")
  await rail.getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  const body = window.getByTestId("notes-body").locator(".cm-content")
  await expect(window).toBeVisible()
  await expect(window.getByTestId("notes-new")).toBeVisible()
  await expect(window.getByTestId("notes-title")).toHaveCount(0)
  await window.getByTestId("notes-new").click()
  await expect(window.locator(".notes-preview__title")).toHaveClass(/q-field--outlined/)
  await window.getByTestId("notes-title").fill("Meeting")
  await body.fill("First draft")
  await expect(window.getByTestId("notes-modified").locator("time")).toHaveAttribute("datetime", /^\d{4}-\d{2}-\d{2}T/)
  await expect(window.getByTestId("notes-item").locator("time")).toHaveCount(0)
  await window.getByTestId("notes-new").click()
  await window.getByTestId("notes-title").fill("Other note")
  const item = window.getByTestId("notes-item").filter({ hasText: "Meeting" })
  await item.getByRole("button").first().click()
  await expect(body).toHaveText("First draft")
  await body.fill("Updated draft")
  await page.getByTestId("window-close-personal-notes").click()
  await rail.getByTestId("command-notes").click()
  await item.getByRole("button").first().click()
  await expect(body).toHaveText("Updated draft")
  const remove = window.getByTestId("notes-delete")
  await expect(remove).toBeDisabled()
  await item.getByTestId("notes-check").click()
  await expect(remove).toBeEnabled()
  await remove.click()
  await page.getByTestId("confirm-accept").click()
  await expect(item).toHaveCount(0)
})

test("delete multiple checked notes together", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  for (const title of ["First", "Second", "Third"]) {
    await window.getByTestId("notes-new").click()
    await window.getByTestId("notes-title").fill(title)
  }
  const items = window.getByTestId("notes-item")
  await items.filter({ hasText: "First" }).getByTestId("notes-check").click()
  await items.filter({ hasText: "Second" }).getByTestId("notes-check").click()
  await window.getByTestId("notes-delete").click()
  await page.getByTestId("confirm-accept").click()
  await expect(items).toHaveCount(1)
  await expect(items).toContainText("Third")
  await expect(window.getByTestId("notes-delete")).toBeDisabled()
})

test("select all notes and clear the selection", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  const selectAll = window.getByTestId("notes-select-all")
  await expect(selectAll).toHaveAttribute("aria-disabled", "true")
  for (const title of ["First", "Second"]) {
    await window.getByTestId("notes-new").click()
    await window.getByTestId("notes-title").fill(title)
  }
  const checks = window.getByTestId("notes-check")
  await checks.first().click()
  await expect(selectAll).toHaveAttribute("aria-checked", "mixed")
  await selectAll.click()
  await expect(checks.nth(0)).toHaveAttribute("aria-checked", "true")
  await expect(checks.nth(1)).toHaveAttribute("aria-checked", "true")
  await selectAll.click()
  await expect(checks.nth(0)).toHaveAttribute("aria-checked", "false")
  await expect(checks.nth(1)).toHaveAttribute("aria-checked", "false")
})

test("the select-all checkbox stays left of the right-aligned commands", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const panel = page.getByTestId("window-personal-notes")
  await expect(panel.locator(".notes-preview__commands .app-toolbar-rule")).toHaveCount(2)
  const check = await panel.getByTestId("notes-select-all").boundingBox()
  const add = await panel.getByTestId("notes-new").boundingBox()
  const filter = await panel.getByTestId("notes-filter-open").boundingBox()
  const sort = await panel.getByTestId("notes-sort").boundingBox()
  const remove = await panel.getByTestId("notes-delete").boundingBox()
  expect(check).not.toBeNull()
  expect(add).not.toBeNull()
  expect(filter).not.toBeNull()
  expect(sort).not.toBeNull()
  expect(remove).not.toBeNull()
  expect(check!.x).toBeLessThan(add!.x)
  expect(add!.x).toBeLessThan(filter!.x)
  expect(filter!.x).toBeLessThan(sort!.x)
  expect(sort!.x).toBeLessThan(remove!.x)
})

test("expand the name filter and clear it when closing", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const panel = page.getByTestId("window-personal-notes")
  for (const title of ["Alpha", "Beta", "Alphabet"]) {
    await panel.getByTestId("notes-new").click()
    await panel.getByTestId("notes-title").fill(title)
  }
  const filter = panel.getByTestId("notes-filter")
  const items = panel.getByTestId("notes-item")
  await panel.getByTestId("notes-filter-open").click()
  await expect(filter).toBeFocused()
  await filter.fill("ALPHA")
  await expect(items).toHaveCount(2)
  await items.first().getByTestId("notes-check").click()
  await filter.fill("Beta")
  await expect(items).toHaveCount(1)
  await expect(items).toContainText("Beta")
  await filter.fill("missing")
  await expect(items).toHaveCount(0)
  await filter.press("Escape")
  await expect(panel.getByTestId("notes-filter-open")).toBeFocused()
  await expect(items).toHaveCount(3)
  await expect(panel.getByTestId("notes-delete")).toBeDisabled()
  await panel.getByTestId("notes-select-all").click()
  await expect(panel.getByTestId("notes-delete")).toBeEnabled()
})

test("sort notes by name and modification date", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  for (const title of ["Zebra", "Alpha", "Beta"]) {
    await window.getByTestId("notes-new").click()
    await window.getByTestId("notes-title").fill(title)
  }
  const names = window.locator(".notes-preview__name")
  await window.getByTestId("notes-sort").click()
  await page.getByTestId("menu-item-name_asc").click()
  await expect(names).toHaveText(["Alpha", "Beta", "Zebra"])
  await window.getByTestId("notes-sort").click()
  await page.getByTestId("menu-item-date_asc").click()
  await expect(names).toHaveText(["Zebra", "Alpha", "Beta"])
})

test("the active note spans the list width", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  await window.getByTestId("notes-new").click()
  const row = window.getByTestId("notes-item")
  const listBox = await row.locator("..").boundingBox()
  const rowBox = await row.boundingBox()
  expect(listBox).not.toBeNull()
  expect(rowBox).not.toBeNull()
  expect(rowBox!.x).toBeCloseTo(listBox!.x, 0)
  expect(rowBox!.width).toBeCloseTo(listBox!.width, 0)
})

test("long untitled notes do not widen the history column", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  const contents = window.getByTestId("notes-contents")
  const before = await contents.boundingBox()
  expect(before).not.toBeNull()
  await window.getByTestId("notes-new").click()
  await window.getByTestId("notes-body").locator(".cm-content").fill("Long note ".repeat(100))
  const after = await contents.boundingBox()
  expect(after).not.toBeNull()
  expect(after?.width).toBe(before?.width)
})

test("the text editor fills the remaining note space", async ({ page }) => {
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const window = page.getByTestId("window-personal-notes")
  await window.getByTestId("notes-new").click()
  const editor = window.getByTestId("notes-body")
  await expect(editor.locator(".cm-content")).toBeVisible()
  const editorBox = await editor.boundingBox()
  const parentBox = await editor.locator("..").boundingBox()
  expect(editorBox).not.toBeNull()
  expect(parentBox).not.toBeNull()
  expect(editorBox!.y + editorBox!.height).toBeCloseTo(parentBox!.y + parentBox!.height, 0)
})

test("note audio, dictation, and text size use the editor controls", async ({ page }) => {
  await page.addInitScript(() => {
    class Recognition {
      onresult: ((event: { resultIndex: number; results: { 0: { transcript: string }; length: number }[] }) => void) | null = null
      private receive = () => this.onresult?.({
        resultIndex: 0,
        results: [{ 0: { transcript: "Spoken words" }, length: 1 }],
      })
      start() { window.addEventListener("test-note-speech", this.receive) }
      stop() { window.removeEventListener("test-note-speech", this.receive) }
    }
    Object.defineProperty(window, "SpeechRecognition", { configurable: true, value: Recognition })
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      value: class {
        onend = null
        onerror = null
        constructor(public text: string) {}
      },
    })
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        getVoices: () => [{ name: "English", lang: "en-US", voiceURI: "english", default: true }],
        addEventListener: () => {},
        removeEventListener: () => {},
        cancel: () => {},
        speak: (utterance: { text: string }) => { document.documentElement.dataset.spokenNote = utterance.text },
      },
    })
  })
  await login(page)
  await page.getByTestId("tool-rail-right-bottom").getByTestId("command-notes").click()
  const panel = page.getByTestId("window-personal-notes")
  await panel.getByTestId("notes-new").click()
  const body = panel.getByTestId("notes-body").locator(".cm-content")
  await body.fill("Written text in the note")
  const fontSize = () => body.evaluate((node) => parseFloat(getComputedStyle(node).fontSize))
  const size = await fontSize()
  await panel.getByTestId("notes-text-larger").click()
  await expect.poll(fontSize).toBe(size + 1)
  await panel.getByTestId("notes-text-smaller").click()
  await expect.poll(fontSize).toBe(size)
  await panel.getByTestId("notes-listen").click()
  await expect(page.locator("html")).toHaveAttribute("data-spoken-note", "Written text in the note")
  await panel.getByTestId("notes-dictate").click()
  await page.evaluate(() => window.dispatchEvent(new Event("test-note-speech")))
  await expect(body).toContainText("Spoken words")
  await panel.getByTestId("notes-new").click()
  await page.evaluate(() => window.dispatchEvent(new Event("test-note-speech")))
  await expect(body).not.toContainText("Spoken words")
})
