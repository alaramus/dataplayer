import { expect, test } from "@playwright/test"

import type { Locator, Page } from "@playwright/test"

import { createFileConnector, createPostgresConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { chooseTheme } from "./utils/theme"
import { openNode, pickSchema, pinColumn } from "./utils/catalog"
import {
  catalogTab,
  closeWindowDialog,
  connectionsHead,
  deleteConnector,
  editConnector,
  connectorRow,
  openConnector,
  rowsTabs,
} from "./utils/workspace"

test("opens a tab in a window from its own commands, keeps the grid page and dark surface and returns it", async ({ page }) => {
  const name = `e2e-detached-${Date.now()}`
  await login(page)
  await chooseTheme(page, "dark")
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await expect(page.getByTestId("grid-next")).toBeEnabled()
  const surface = await page.getByTestId("grid-column-relname")
    .evaluate((node) => getComputedStyle(node).backgroundColor)
  await expect(page.getByTestId("row-grid")).toHaveCSS("background-color", surface)
  const firstPage = await page.getByTestId("grid-page-range").innerText()
  await page.getByTestId("grid-next").click()
  await expect(page.getByTestId("grid-page-range")).not.toHaveText(firstPage)
  // A page that is still being read says "Reading…", which is not a range.
  await expect(page.getByTestId("grid-page-range")).toHaveText(/^Rows [1-9]/)
  const range = await page.getByTestId("grid-page-range").innerText()
  const tab = rowsTabs(page).first()
  // In the tab's own group of the row, beside reload and Show in catalog
  // (D93): carrying the tab to the header was a gesture nobody found.
  const toWindow = page.getByTestId("grid-group-tab").getByTestId("panel-window")
  await expect(toWindow).toHaveAttribute("aria-label", "Open in a window")

  await toWindow.click()
  const floating = page.getByRole("dialog", { name: "pg_class", exact: true })
  await expect(floating).toBeVisible()
  await expect(tab).toHaveCount(0)
  await expect(floating.getByTestId("grid-page-range")).toHaveText(range)
  // The window has its own raised surface; ordinary cells must keep the
  // docked grid's background instead of showing that through transparent rows.
  await expect(floating).not.toHaveCSS("background-color", surface)
  await expect(floating.getByTestId("row-grid")).toHaveCSS("background-color", surface)
  await expect(floating.getByTestId("grid-column-relname")).toHaveCSS("background-color", surface)
  await floating.getByRole("button", { name: "Maximize", exact: true }).click()
  await floating.getByRole("button", { name: "Minimize", exact: true }).click()
  // Put aside, it is on the taskbar at the foot of the screen and nowhere
  // else, which is the way back to it.
  await page
    .getByTestId("window-taskbar")
    .getByRole("button", { name: "pg_class", exact: true })
    .click()
  await expect(floating.getByTestId("grid-page-range")).toHaveText(range)
  // The frame's own way back.
  await floating.getByTestId("dock-panel").click()
  await expect(floating).toHaveCount(0)
  await expect(tab).toBeVisible()
  await expect(page.getByTestId("grid-page-range")).toHaveText(range)
  await expect(page.getByTestId("row-grid")).toHaveCSS("background-color", surface)

  // In a window the row offers no way back of its own: the window's head
  // has one, and a second beside it only repeated it.
  await toWindow.click()
  await expect(floating.getByTestId("panel-window")).toHaveCount(0)
  await floating.getByTestId("dock-panel").click()
  await expect(floating).toHaveCount(0)

  // A catalog in a window offers no Duplicate and no Pair: there is no column to
  // open one beside, and the window is already the tearing off.
  const catalog = page.getByRole("dialog", { name, exact: true })
  await page.getByTestId("catalog-panel").getByTestId("panel-window").click()
  await expect(catalog).toBeVisible()
  await expect(catalog.getByTestId("catalog-list")).toBeVisible()
  await expect(catalog.getByTestId("catalog-duplicate")).toHaveCount(0)
  await expect(catalog.getByTestId("catalog-pair")).toHaveCount(0)
  await catalog.getByTestId("dock-panel").click()
  await expect(catalog).toHaveCount(0)
  await expect(page.getByTestId("catalog-duplicate")).toBeVisible()

  await toWindow.click()
  await expect(floating).toBeVisible()
  await page.reload()
  await expect(tab).toBeVisible()
  await expect(floating).toHaveCount(0)
  await deleteConnector(page, name)
})

/**
 * The engine is exercised on its own route with placeholder panels: nothing
 * here touches a connector, so a failure is a failure of the layout and not of
 * the data behind it.
 */

test("resizes, collapses and remembers the layout", async ({ page }) => {
  await page.goto("/workspace-demo")

  const alpha = page.getByTestId("workspace-leaf-left")
  const before = (await alpha.boundingBox())?.width ?? 0
  expect(before).toBeGreaterThan(0)

  const separator = page.getByTestId("workspace-separator").first()
  const box = await separator.boundingBox()
  if (box === null) throw new Error("the separator has no box")
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width / 2 + 120, box.y + box.height / 2, { steps: 10 })
  await page.mouse.up()

  const after = (await alpha.boundingBox())?.width ?? 0
  expect(after).toBeGreaterThan(before + 50)

  await page.reload()
  const restored = (await alpha.boundingBox())?.width ?? 0
  expect(Math.abs(restored - after)).toBeLessThan(6)

  await page.getByTestId("workspace-collapse-left").click()
  expect((await alpha.boundingBox())?.width ?? 0).toBeLessThan(48)

  await page.getByTestId("reset-workspace").click()
  expect((await alpha.boundingBox())?.width ?? 0).toBeGreaterThan(50)
})

test("a border is caught a hair inside either card, and drawn no wider", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  const alpha = page.getByTestId("workspace-leaf-left")
  const before = (await alpha.boundingBox())?.width ?? 0
  const gap = await page.getByTestId("workspace-separator").first().boundingBox()
  if (gap === null) throw new Error("the separator has no box")
  const inset = await page.evaluate(() =>
    parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--dp-workspace-inset"))
  )
  expect(gap.width).toBeCloseTo(inset, 1)

  // The pointer finds the gap over the border and the first pixel of the card
  // on either side, and the card itself a pixel further in.
  const y = gap.y + gap.height / 2
  const onGap = (x: number) =>
    page.evaluate(
      (point) =>
        (document.elementFromPoint(point.x, point.y)?.closest('[data-testid="workspace-separator"]') ??
          null) !== null,
      { x, y }
    )
  expect(await onGap(gap.x - 1.5)).toBe(true)
  expect(await onGap(gap.x + gap.width + 1.5)).toBe(true)
  expect(await onGap(gap.x - 3)).toBe(false)
  expect(await onGap(gap.x + gap.width + 3)).toBe(false)

  // And a drag started there moves the border.
  await page.mouse.move(gap.x - 1.5, y)
  await page.mouse.down()
  await page.mouse.move(gap.x - 1.5 + 80, y, { steps: 8 })
  await page.mouse.up()
  expect((await alpha.boundingBox())?.width ?? 0).toBeGreaterThan(before + 50)
})

test("leaves the room of a column on the bar to the cards after it", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  // Gamma to the right edge of the section it shares with beta: two cards of
  // work side by side, which is what a row of open tables is.
  const tab = page.getByTestId("workspace-tab-gamma")
  const main = page.getByTestId("workspace-leaf-main")
  const from = await tab.boundingBox()
  const onto = await main.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the section has no box")
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(onto.x + onto.width * 0.9, onto.y + onto.height * 0.6, { steps: 12 })
  await page.mouse.up()

  const sections = page.locator('[data-testid^="workspace-leaf-"]')
  await expect(sections).toHaveCount(4)

  const left = page.getByTestId("workspace-leaf-left")
  const narrow = (await left.boundingBox())?.width ?? 0
  expect(narrow).toBeGreaterThan(0)

  await page.getByTestId("workspace-aside-main").click()
  await expect(main).toHaveCount(0)

  // The column in front of it has not moved at all: its room went to the
  // sections after it, and the pixels the row stops spending - the gap that is
  // not drawn and the two edges of the card that is not there - went with it,
  // as a fixed part of a section's width rather than as a share of the row.
  expect(Math.abs(((await left.boundingBox())?.width ?? 0) - narrow)).toBeLessThan(0.5)

  // The card that came out of the drag is now between the list and the notes.
  const card = sections.nth(1)
  const before = (await card.boundingBox())?.width ?? 0
  const edge = (page.viewportSize()?.width ?? 0) - 20

  async function dragBy(delta: number) {
    const box = await page.getByTestId("workspace-separator").last().boundingBox()
    if (box === null) throw new Error("the separator has no box")
    const x = box.x + box.width / 2
    const y = box.y + box.height / 2
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(Math.max(20, Math.min(x + delta, edge)), y, { steps: 10 })
    await page.mouse.up()
  }

  // A percentage of the row is worth more pixels while a column is off the
  // screen, which is why the drag is converted from the section in front of
  // the border and not from the row. Converted from the shares of both, the
  // border ran half as far again as the pointer.
  await dragBy(-150)
  expect(Math.abs(((await card.boundingBox())?.width ?? 0) - (before - 150))).toBeLessThan(4)

  // And the room the column on the bar left behind can be dragged away again.
  // Given whole to the card beside it, it was a floor that card could not be
  // pulled below: a card that would not get any narrower.
  await dragBy(-edge)
  expect((await card.boundingBox())?.width ?? 0).toBeLessThan(160)
})

test("keeps the border in front of a column on the bar under the pointer", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  // The data column goes to the bar from between the list and the notes, and
  // its room goes whole to the notes: the list in front of the border borrows
  // none of it.
  await page.getByTestId("workspace-aside-main").click()
  await expect(page.getByTestId("workspace-leaf-main")).toHaveCount(0)

  const left = page.getByTestId("workspace-leaf-left")
  const before = (await left.boundingBox())?.width ?? 0
  const edge = (page.viewportSize()?.width ?? 0) - 20

  async function dragBy(delta: number) {
    const box = await page.getByTestId("workspace-separator").first().boundingBox()
    if (box === null) throw new Error("the separator has no box")
    const x = box.x + box.width / 2
    const y = box.y + box.height / 2
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(Math.max(20, Math.min(x + delta, edge)), y, { steps: 10 })
    await page.mouse.up()
  }

  // Converted from the sizes of both, a pixel was half of one here: the border
  // lagged the pointer and the list stopped at half its minimum.
  await dragBy(100)
  expect(Math.abs(((await left.boundingBox())?.width ?? 0) - (before + 100))).toBeLessThan(4)

  // The demo names no minimum of its own, so the list keeps MIN_PANEL_PX.
  await dragBy(-edge)
  expect(Math.abs(((await left.boundingBox())?.width ?? 0) - 120)).toBeLessThan(2)

  // The other way the border crosses the column on the bar: the notes draw its
  // room as well as their own, and traded in sizes that room was a floor they
  // stopped at however far the border went.
  await dragBy(edge)
  const notes = page.getByTestId("workspace-leaf-notes")
  expect(Math.abs(((await notes.boundingBox())?.width ?? 0) - 120)).toBeLessThan(2)
})

test("opens a panel as a tab and closes it again", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  await page.getByTestId("open-demo-panel").click()
  const tab = page.getByTestId("workspace-tab-demo-1")
  await expect(tab).toBeVisible()

  await page.getByTestId("workspace-close-demo-1").click()
  await expect(tab).toHaveCount(0)
})

/**
 * U09: the tabs were a row of unrelated buttons. Nothing said which was
 * showing, and Tab walked through every tab and every close button to get
 * past the strip.
 */
test("the tab strip is one control, walked with the arrow keys", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()
  await page.getByTestId("open-demo-panel").click()
  await page.getByTestId("open-demo-panel").click()

  const strip = page.getByRole("tablist").first()
  const first = page.getByTestId("workspace-tab-demo-1")
  const second = page.getByTestId("workspace-tab-demo-2")
  await expect(strip).toBeVisible()
  await expect(second).toHaveAttribute("aria-selected", "true")
  await expect(first).toHaveAttribute("aria-selected", "false")

  // One tab stop for the strip: it lands on the tab being shown.
  await second.focus()
  await page.keyboard.press("ArrowLeft")
  await expect(first).toBeFocused()
  // Walking is not choosing.
  await expect(second).toHaveAttribute("aria-selected", "true")

  await page.keyboard.press("Enter")
  await expect(first).toHaveAttribute("aria-selected", "true")
  await expect(second).toHaveAttribute("aria-selected", "false")
})

test("drags a tab to an edge and gets a new section", async ({ page }) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  // Three: two with panels in them and the one that is there before anything
  // is opened in it.
  const sections = page.locator('[data-testid^="workspace-leaf-"]')
  await expect(sections).toHaveCount(3)

  // Gamma shares a section with beta, so the section it leaves survives and
  // the one it lands in is new. Nothing here is provable in jsdom: the drop
  // zone is decided from a measured rectangle under a captured pointer.
  const tab = page.getByTestId("workspace-tab-gamma")
  const main = page.getByTestId("workspace-leaf-main")
  const from = await tab.boundingBox()
  const onto = await main.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the section has no box")

  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  // Into the left quarter, and well clear of the top and bottom quarters, so
  // the zone is the left edge and not a corner.
  await page.mouse.move(onto.x + onto.width * 0.1, onto.y + onto.height * 0.6, { steps: 12 })
  await page.mouse.up()

  await expect(sections).toHaveCount(4)
  await expect(main.getByTestId("workspace-tab-gamma")).toHaveCount(0)
  await expect(page.getByTestId("workspace-tab-gamma")).toBeVisible()
  await expect(main.getByTestId("workspace-tab-beta")).toBeVisible()
})

test("drops a tab where it is aimed in a strip, not at the end of it", async ({
  page,
}) => {
  await page.goto("/workspace-demo")
  await page.getByTestId("reset-workspace").click()

  // Beta and gamma share a section, in that order. Dragging gamma onto the
  // left half of beta means "before beta", and that used to land at the end
  // however carefully it was aimed. Only a browser can say: the place is read
  // from measured tab rectangles under a captured pointer.
  const main = page.getByTestId("workspace-leaf-main")
  const order = () =>
    main.locator('[role="tab"][data-testid^="workspace-tab-"]').evaluateAll((tabs) =>
      tabs.map((tab) => (tab as HTMLElement).dataset.testid ?? "")
    )
  expect(await order()).toEqual(["workspace-tab-beta", "workspace-tab-gamma"])

  const gamma = await page.getByTestId("workspace-tab-gamma").boundingBox()
  const beta = await page.getByTestId("workspace-tab-beta").boundingBox()
  if (gamma === null || beta === null) throw new Error("a tab has no box")

  await page.mouse.move(gamma.x + gamma.width / 2, gamma.y + gamma.height / 2)
  await page.mouse.down()
  await page.mouse.move(beta.x + beta.width * 0.2, beta.y + beta.height / 2, { steps: 12 })
  await expect(page.getByTestId("workspace-tab-insertion")).toBeVisible()
  await page.mouse.up()

  expect(await order()).toEqual(["workspace-tab-gamma", "workspace-tab-beta"])
})

/** A layout a previous run left behind is not the subject of these tests. */
async function freshLayout(page: Page) {
  // Kept per person and per server (D99), so every layout key goes.
  await page.evaluate(() => {
    for (const key of Object.keys(localStorage)) {
      if (key.includes("dataplayer-workspace")) localStorage.removeItem(key)
    }
  })
  await page.reload()
}

test("a signed in user lands on the columns that have something in them", async ({ page }) => {
  // The list is drawn only when it holds something, and no setup step creates a
  // connection: the scenario brings its own instead of relying on one left behind.
  const name = `e2e-landing-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await freshLayout(page)

  // Two columns, not three: the middle one appears together with a catalog,
  // and a screen of blank columns looks broken rather than empty. See P4.
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(2)
  await expect(page.getByTestId("workspace-leaf-navigate")).toHaveCount(0)
  // The column of connections is headed by its commands, not by a tab naming
  // it: it holds nothing else, so there is nothing to pick between.
  await expect(page.getByTestId("connectors-head")).toBeVisible()
  await expect(page.getByTestId("workspace-tab-connectors")).toHaveCount(0)
  await expect(page.getByTestId("connector-list")).toBeVisible()

  // The right-hand column is always there, and what stands in it says what to
  // do next rather than naming the column.
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  // The panel of connections has nothing to close: a column that could be
  // emptied with no way back is not a column.
  await expect(page.getByTestId("workspace-close-connectors")).toHaveCount(0)

  // The screen is closed at the bottom by a bar of its own, waiting for what
  // belongs in a status line.
  await expect(page.getByTestId("app-footer")).toBeVisible()

  // The sections fill the framed work area that the toolbar and status line
  // leave behind. The small inset belongs to the application chrome: it joins
  // the header, workspace and footer into one shell instead of leaving three
  // unrelated edge-to-edge rectangles.
  const viewport = page.viewportSize()
  if (viewport === null) throw new Error("the page has no viewport")
  const workspace = page.getByTestId("workspace")
  const box = await workspace.boundingBox()
  if (box === null) throw new Error("the workspace has no box")
  expect(box.x).toBeGreaterThan(0)
  expect(box.width).toBeLessThan(viewport.width)
  expect(box.height).toBeGreaterThan(viewport.height - 100)
  // The corners belong to each section now: the workspace is the ground they
  // stand on rather than a frame drawn around all of them.
  expect(
    await page
      .getByTestId("workspace-leaf-sources")
      .evaluate((node) => getComputedStyle(node).borderRadius)
  ).not.toBe("0px")
  await deleteConnector(page, name)
})

test("the connections head becomes a name filter and restores its commands", async ({ page }) => {
  const name = `e2e-connection-filter-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await freshLayout(page)

  await page.getByTestId("connectors-filter-open").click()
  const filter = page.getByTestId("connectors-name-filter")
  await expect(filter).toBeFocused()
  await expect(page.getByTestId("add-connector")).toHaveCount(0)
  await expect(page.getByTestId("connectors-head").getByTestId("panel-reload")).toHaveCount(0)

  await filter.fill(name.toUpperCase())
  await expect(connectorRow(page, name)).toBeVisible()
  await filter.fill("no connection has this name")
  await expect(page.getByTestId("connector-list")).toHaveCount(0)
  await expect(page.getByTestId("connectors-panel")).toContainText("No matching connections")
  // Inset from the edge of the card rather than pressed against it.
  const panel = await page.getByTestId("connectors-panel").boundingBox()
  const empty = await page
    .getByTestId("connectors-panel")
    .getByText("No matching connections", { exact: true })
    .boundingBox()
  if (panel === null || empty === null) throw new Error("the list or its text has no box")
  expect(empty.x - panel.x).toBeGreaterThanOrEqual(8)

  await filter.press("Escape")
  await expect(page.getByTestId("connectors-name-filter")).toHaveCount(0)
  await expect(page.getByTestId("add-connector")).toBeVisible()
  await expect(connectorRow(page, name)).toBeVisible()
  await deleteConnector(page, name)
})

test("the connections gear slides out settings that filter and group the list", async ({ page }) => {
  const name = `e2e-connection-settings-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await freshLayout(page)

  // Switched off, the connection is still listed and still editable.
  await editConnector(page, name)
  await page.getByTestId("connector-enabled").click()
  await page.getByTestId("save-connector").click()
  await expect(connectorRow(page, name)).toBeVisible()
  const rowBefore = await connectorRow(page, name).boundingBox()
  if (rowBefore === null) throw new Error("the connection row has no box")

  await page.getByTestId("connectors-settings-open").click()
  const settings = page.getByTestId("connectors-settings")
  await expect(settings).toBeVisible()

  // The strip lays over the rows; it does not push them down.
  expect(await connectorRow(page, name).boundingBox()).toMatchObject({
    x: rowBefore.x,
    y: rowBefore.y,
  })

  // Only enabled connections: the switched-off one leaves the list, and
  // putting it back brings it back.
  await page.getByTestId("connectors-only-active").click()
  await expect(connectorRow(page, name)).toHaveCount(0)
  await page.getByTestId("connectors-only-active").click()
  await expect(connectorRow(page, name)).toBeVisible()

  // Grouped by type: the file connections stand under their type's heading.
  await page.getByTestId("connectors-group-by-type").click()
  await expect(page.getByTestId("connector-group-file")).toBeVisible()
  await expect(connectorRow(page, name)).toBeVisible()

  const background = page.getByTestId("connectors-show-data-network")
  const scene = page.getByTestId("workspace-scene")
  await expect(background).toHaveAttribute("aria-checked", "true")
  await expect(scene.locator("canvas")).toHaveCount(1)
  await background.click()
  await expect(scene.locator("canvas")).toHaveCount(0)
  await expect(scene.getByTestId("scene-keys")).toBeVisible()

  await page.getByTestId("connectors-settings-open").click()
  await expect(settings).toBeHidden()

  // Reloaded, the choices are remembered; the strip itself starts shut.
  await page.reload()
  await page.getByTestId("connectors-settings-open").click()
  await expect(settings).toBeVisible()
  await expect(page.getByTestId("connectors-group-by-type")).toHaveAttribute("aria-checked", "true")
  await expect(page.getByTestId("connectors-only-active")).toHaveAttribute("aria-checked", "false")
  await expect(background).toHaveAttribute("aria-checked", "false")
  await expect(scene.locator("canvas")).toHaveCount(0)
  await background.click()
  await expect(scene.locator("canvas")).toHaveCount(1)
  await page.getByTestId("connectors-settings-open").click()
  await expect(settings).toBeHidden()

  await editConnector(page, name)
  await page.getByTestId("connector-enabled").click()
  await page.getByTestId("save-connector").click()
  await deleteConnector(page, name)
})

test("tab names are expanded from connection display settings", async ({ page }) => {
  await login(page)
  await freshLayout(page)
  await expect(page.getByTestId("workspace-expand-tabs")).toHaveCount(0)
  await page.getByTestId("connectors-settings-open").click()
  const settings = page.getByTestId("connectors-settings")
  const expand = settings.getByTestId("workspace-expand-tabs")
  await expect(expand).toHaveAttribute("aria-checked", "false")
  await expand.click()
  await expect(expand).toHaveAttribute("aria-checked", "true")
  await page.reload()
  await page.getByTestId("connectors-settings-open").click()
  await expect(expand).toHaveAttribute("aria-checked", "true")
  await expand.click()
  await expect(expand).toHaveAttribute("aria-checked", "false")
})

test("a catalog copy opens beside its source and keeps an independent filter", async ({ page }) => {
  const name = `e2e-catalog-copy-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await freshLayout(page)
  await openConnector(page, name)
  await page.getByTestId("catalog-node-reports").click()
  await expect(page.getByTestId("catalog-path")).toContainText("reports")

  await expect(page.getByTestId("catalog-duplicate")).toHaveAccessibleName("Duplicate catalog beside this one")
  await page.getByTestId("catalog-duplicate").click()
  const catalogs = page.getByTestId("catalog-panel")
  await expect(catalogs).toHaveCount(2)
  await expect(catalogs.nth(0).getByTestId("catalog-path")).toContainText("reports")
  await expect(catalogs.nth(1).getByTestId("catalog-path")).toContainText("reports")
  const original = await catalogs.nth(0).boundingBox()
  const copy = await catalogs.nth(1).boundingBox()
  expect(original).not.toBeNull()
  expect(copy).not.toBeNull()
  expect(copy!.x).toBeGreaterThan(original!.x)
  await catalogs.nth(0).getByTestId("catalog-home").click()
  await expect(catalogs.nth(1).getByTestId("catalog-path")).toContainText("reports")
  await catalogs.nth(1).getByTestId("catalog-filter").fill("only-in-the-copy")
  await expect(catalogs.nth(0).getByTestId("catalog-filter")).toHaveValue("")

  await page.reload()
  await expect(page.getByTestId("catalog-panel")).toHaveCount(2)
  await deleteConnector(page, name)
})

test("catalogs stand beside each other, and each connection opens once", async ({ page }) => {
  const first = `e2e-cols-a-${Date.now()}`
  const second = `e2e-cols-b-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, first)
  await createPostgresConnector(page, second)

  // The middle column arrives with the first catalog, and the screen is three
  // columns from there on.
  await openConnector(page, first)
  await expect(page.getByTestId("workspace-leaf-navigate")).toBeVisible()
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(3)
  await expect(catalogTab(page)).toContainText(first)
  await expect(page.getByTestId("catalog-list")).toContainText("connector")

  // As many catalogs as were opened - see P6.
  const catalogs = page.locator('[data-testid^="workspace-tab-catalog:"]')
  await openConnector(page, second)
  await expect(catalogs).toHaveCount(2)

  // Pressing the same connection again brings its tab forward rather than
  // opening a second one: a panel is identified by what it shows.
  await openConnector(page, first)
  await expect(catalogs).toHaveCount(2)

  // Where a catalog had got to survives being switched away from: the section
  // keeps the panel of an inactive tab alive.
  await pickSchema(page, "pg_catalog")
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")
  await catalogs.filter({ hasText: second }).click()
  await expect(page.getByTestId("catalog-list")).not.toContainText("pg_class")
  await catalogs.filter({ hasText: first }).click()
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")

  // Closing the last of them takes the column off the screen again.
  for (const name of [first, second]) {
    const tab = await catalogs.filter({ hasText: name }).getAttribute("data-testid")
    if (tab === null) throw new Error("the catalog tab has no test id")
    await page.getByTestId(tab.replace("workspace-tab-", "workspace-close-")).click()
  }
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(2)
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  for (const name of [first, second]) {
    await deleteConnector(page, name)
    await expect(connectorRow(page, name)).toHaveCount(0)
  }
})

test("the empty scene lists the keys, and one of them adds a connection", async ({ page }) => {
  const name = `e2e-scene-${Date.now()}`
  await login(page)
  await freshLayout(page)

  // With nothing to connect to. The list is answered for here rather than
  // emptied on the server: every scenario shares one account.
  await page.route(
    (url) => url.pathname === "/api/v1/connectors/",
    async (route) => {
      if (route.request().method() !== "GET") return await route.fallback()
      await route.fulfill({ json: { data: [], count: 0 } })
    }
  )
  await page.reload()
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  // Nothing but the keys, at the one size chosen for the scene: the action
  // first, its combination after it and a step brighter.
  const keys = page.getByTestId("scene-keys")
  await expect(keys).toContainText("Ctrl + O")
  await expect(keys).toContainText("Add connection")
  await expect(keys).toContainText("Ctrl + ,")
  await expect(keys).toContainText("Preferences")
  await expect(keys).toContainText("Ctrl + 1")
  await expect(keys).toContainText("Ctrl + 4")
  await expect(keys.getByText("Help Center", { exact: true })).toBeVisible()
  const action = keys.getByText("Search everything", { exact: true })
  const combination = keys.getByText("Ctrl + O", { exact: true })
  await expect(action).toHaveCSS("font-size", "15px")
  await expect(combination).toHaveCSS("font-size", "15px")
  const actionBox = await action.boundingBox()
  const combinationBox = await combination.boundingBox()
  expect(actionBox?.x).toBeLessThan(combinationBox?.x ?? 0)
  const addBox = await keys.getByText("Add connection", { exact: true }).boundingBox()
  expect(addBox?.y).toBeLessThan(actionBox?.y ?? 0)
  const preferencesBox = await keys.getByText("Preferences", { exact: true }).boundingBox()
  expect(preferencesBox?.y).toBeGreaterThan(addBox?.y ?? 0)
  expect(preferencesBox?.y).toBeLessThan(actionBox?.y ?? 0)
  const firstSpaceBox = await keys.getByText("Ctrl + 1", { exact: true }).boundingBox()
  const lastSpaceBox = await keys.getByText("Ctrl + 4", { exact: true }).boundingBox()
  expect(firstSpaceBox?.y).toBeLessThan(lastSpaceBox?.y ?? 0)
  const actionColour = await action.evaluate((node) => getComputedStyle(node).color)
  const combinationColour = await combination.evaluate((node) => getComputedStyle(node).color)
  expect(combinationColour).not.toBe(actionColour)

  // The digits switch the space in the order the rail shows them: 2 is
  // Pipelines, 1 is back to Data and its scene.
  await page.keyboard.press("Control+2")
  await expect(page.getByTestId("space-pipelines")).toHaveAttribute("aria-pressed", "true")
  await page.keyboard.press("Control+1")
  await expect(page.getByTestId("space-data")).toHaveAttribute("aria-pressed", "true")
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  // Mod+, opens Preferences; going back returns to the scene.
  await page.keyboard.press("Control+,")
  await expect(page).toHaveURL(/\/preferences/)
  await page.goBack()
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  // The combination in the list is the one that works: it opens the catalog
  // a new connection is added from.
  await page.keyboard.press("Control+O")
  await expect(page.getByTestId("adapter-catalog")).toBeVisible()
  await closeWindowDialog(page, "adapter-catalog")

  await page.unrouteAll({ behavior: "ignoreErrors" })
  await page.reload()
  await createPostgresConnector(page, name)
  await expect(page.getByTestId("workspace-scene")).toBeVisible()
  await expect(page.getByTestId("scene-keys")).toContainText("Ctrl + K")

  await openConnector(page, name)
  await expect(page.getByTestId("workspace-scene")).toBeVisible()
  await expect(page.getByTestId("scene-keys")).toContainText("Ctrl + K")

  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await expect(page.getByTestId("workspace-scene")).toHaveCount(0)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("the list says which connections are open and which is being read", async ({ page }) => {
  const first = `e2e-open-a-${Date.now()}`
  const second = `e2e-open-b-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, first)
  await createPostgresConnector(page, second)

  await openConnector(page, first)
  await openConnector(page, second)

  // Both are open, and the one whose catalog is showing says so fully. See P7.
  await expect(connectorRow(page, first)).toHaveClass(/connector-list__row--open/)
  await expect(connectorRow(page, second)).toHaveClass(/connector-list__row--selected/)

  await page.locator('[data-testid^="workspace-tab-catalog:"]').filter({ hasText: first }).click()
  await expect(connectorRow(page, first)).toHaveClass(/connector-list__row--selected/)
  await expect(connectorRow(page, second)).not.toHaveClass(/connector-list__row--selected/)
  await expect(connectorRow(page, second)).toHaveClass(/connector-list__row--open/)

  for (const name of [first, second]) {
    await deleteConnector(page, name)
    await expect(connectorRow(page, name)).toHaveCount(0)
  }
})

test("a column torn in two leaves no empty half behind", async ({ page }) => {
  const name = `e2e-torn-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await openNode(page, "pg_namespace")
  await expect(rowsTabs(page)).toHaveCount(2)

  // One of the two tables is taken to the bottom of its own column, which
  // splits it: the pinned column keeps the other table.
  const tab = rowsTabs(page).filter({ hasText: "pg_class" })
  const work = page.getByTestId("workspace-leaf-work")
  const from = await tab.boundingBox()
  const onto = await work.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the column has no box")
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(onto.x + onto.width / 2, onto.y + onto.height * 0.9, { steps: 12 })
  await page.mouse.up()
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(4)

  // Closing what the pinned column still held leaves it empty - and its role
  // is being done by the section below it, so it goes off the screen rather
  // than offering to open what is already open.
  const closing = await rowsTabs(page).filter({ hasText: "pg_namespace" }).getAttribute("data-testid")
  if (closing === null) throw new Error("the data tab has no test id")
  await page.getByTestId(closing.replace("workspace-tab-", "workspace-close-")).click()

  await expect(page.getByTestId("workspace-leaf-work")).toHaveCount(0)
  await expect(page.getByTestId("workspace-scene")).toHaveCount(0)
  await expect(rowsTabs(page)).toHaveCount(1)
  await expect(page.getByTestId("row-grid")).toBeVisible()

  // And it comes back, with the scene in it, when the last table is closed.
  const last = await rowsTabs(page).getAttribute("data-testid")
  if (last === null) throw new Error("the data tab has no test id")
  await page.getByTestId(last.replace("workspace-tab-", "workspace-close-")).click()
  await expect(page.getByTestId("workspace-leaf-work")).toBeVisible()
  await expect(page.getByTestId("workspace-scene")).toBeVisible()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("what floats over a panel is drawn over the sticky heading in it", async ({ page }) => {
  const name = `e2e-layer-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await expect(page.getByTestId("row-grid")).toContainText("relname")
  await pinColumn(page, "relname")

  const layerOf = async (locator: Locator) =>
    Number(await locator.first().evaluate((node) => getComputedStyle(node).zIndex))
  const heading = await layerOf(page.getByTestId("grid-column-relname"))
  expect(heading).toBeGreaterThan(0)

  // The scale itself, as the browser resolves it. This is the one place it can
  // be read: a unit test sees an empty string where a `.css` file should be.
  const scale = await page.evaluate(() => {
    const style = getComputedStyle(document.documentElement)
    return ["sticky", "overlay", "popover", "window", "drag"].map((name) =>
      Number(style.getPropertyValue(`--dp-layer-${name}`).trim())
    )
  })
  expect(scale.every((value) => Number.isFinite(value) && value > 0)).toBe(true)
  expect([...scale].sort((a, b) => a - b)).toEqual(scale)

  // While a tab is being dragged. The heading of a grid declares a layer of
  // its own, so anything covering the panel has to declare a higher one or it
  // is painted over - which is what left the column names standing out of the
  // drop zone.
  const tab = rowsTabs(page).first()
  const work = page.getByTestId("workspace-leaf-work")
  const from = await tab.boundingBox()
  const onto = await work.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the column has no box")
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(onto.x + onto.width / 2, onto.y + onto.height / 2, { steps: 8 })
  expect(await layerOf(page.locator(".workspace-leaf__overlay"))).toBeGreaterThan(heading)
  await page.mouse.up()

  // And a floating window over the same grid, which is the same question
  // asked once before.
  await editConnector(page, name)
  expect(await layerOf(page.locator(".app-window"))).toBeGreaterThan(heading)

  await page.getByTestId("delete-connector").click()
  await page.getByTestId("confirm-accept").click()
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("the head of every column is one height, whatever is in it", async ({ page }) => {
  const name = `e2e-head-${Date.now()}`
  await login(page)
  await freshLayout(page)

  /** The strip of every section on screen, measured where it is drawn. */
  const heights = async () =>
    await page
      .locator(".workspace-leaf__strip")
      .evaluateAll((nodes) => nodes.map((node) => Math.round(node.getBoundingClientRect().height)))

  // A column with a tab beside one with none: the line under them is one line
  // across the screen, or it reads as a broken layout.
  await page.getByTestId("workspace-scene").waitFor()
  const columns = await heights()
  expect(columns).toHaveLength(2)
  expect(new Set(columns).size).toBe(1)

  await createPostgresConnector(page, name)
  await openConnector(page, name)
  expect(new Set(await heights()).size).toBe(1)

  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  expect(new Set(await heights()).size).toBe(1)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("workspace heads and grid commands share the same inset rhythm", async ({ page }) => {
  const name = `e2e-head-inset-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")

  const rhythm = await page.evaluate(() => {
    const strip = document.querySelector<HTMLElement>(".workspace-leaf__strip:not(.workspace-leaf__strip--head)")
    const gridBar = document.querySelector<HTMLElement>(".grid-header__bar")
    if (!strip || !gridBar) throw new Error("A workspace head or grid toolbar is missing")
    const stripStyle = getComputedStyle(strip)
    const gridStyle = getComputedStyle(gridBar)
    const standardInset = getComputedStyle(document.documentElement).getPropertyValue("--dp-space-2").trim()
    return {
      stripLeft: stripStyle.paddingLeft,
      standardInset,
      gridTop: gridStyle.paddingTop,
      gridBottom: gridStyle.paddingBottom,
    }
  })
  expect(rhythm.stripLeft).toBe(rhythm.standardInset)
  expect(rhythm.gridTop).toBe(rhythm.gridBottom)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("card heads separate the shell, tabs, and working surface in both themes", async ({ page }) => {
  const name = `e2e-card-tone-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")

  for (const theme of ["dark", "light"] as const) {
    await chooseTheme(page, theme)
    await expect(page.locator(".workspace-leaf__tab").first()).toBeVisible()
    const colors = await page.evaluate(() => {
      const shell = document.querySelector<HTMLElement>(".app-layout")
      const card = document.querySelector<HTMLElement>(".workspace-leaf")
      const head = document.querySelector<HTMLElement>(".workspace-leaf__strip")
      const tab = document.querySelector<HTMLElement>(".workspace-leaf__tab")
      if (!shell || !card || !head || !tab) throw new Error("Workspace surfaces are missing")
      return {
        shell: getComputedStyle(shell).backgroundColor,
        card: getComputedStyle(card).backgroundColor,
        head: getComputedStyle(head).backgroundColor,
        tab: getComputedStyle(tab).backgroundColor,
      }
    })
    expect(new Set(Object.values(colors)).size).toBe(4)
  }

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("a tab is carried out of its strip and dropped on another one", async ({ page }) => {
  const name = `e2e-carry-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await openNode(page, "pg_namespace")
  await expect(rowsTabs(page)).toHaveCount(2)

  const carried = rowsTabs(page).filter({ hasText: "pg_class" })
  const work = page.getByTestId("workspace-leaf-work")
  const ghost = page.getByTestId("workspace-drag-ghost")
  const from = await carried.boundingBox()
  const onto = await work.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the column has no box")

  // Pressed and not yet moved: nothing has happened, and the tab is where it
  // was. See G1.
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await expect(ghost).toHaveCount(0)
  await expect(carried).toHaveCount(1)

  // Moved: the tab is in the hand and gone from the strip. See G2.
  await page.mouse.move(onto.x + onto.width / 2, onto.y + onto.height * 0.6, { steps: 10 })
  await expect(ghost).toBeVisible()
  await expect(ghost).toContainText("pg_class")
  await expect(carried).toHaveCount(0)

  // The body of a section divides it, and the middle of the body is not
  // neutral: the nearest edge wins. See G4.
  await page.mouse.up()
  await expect(ghost).toHaveCount(0)
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(4)
  await expect(rowsTabs(page)).toHaveCount(2)

  // And back again by the strip: dropped on the head of the section it came
  // from, it joins the tabs there rather than dividing anything. See G3.
  const home = page.getByTestId("workspace-leaf-work")
  const back = rowsTabs(page).filter({ hasText: "pg_class" })
  const grab = await back.boundingBox()
  const strip = await home.boundingBox()
  if (grab === null || strip === null) throw new Error("no box")
  await page.mouse.move(grab.x + grab.width / 2, grab.y + grab.height / 2)
  await page.mouse.down()
  await page.mouse.move(strip.x + strip.width / 2, strip.y + 15, { steps: 10 })
  await page.mouse.up()

  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(3)
  await expect(home.locator('[data-testid^="workspace-tab-rows:"]')).toHaveCount(2)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("the column of connections takes no other tab", async ({ page }) => {
  const name = `e2e-drag-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  // The connections have no tab to carry anywhere, so the refusal is asked
  // the other way round: a catalog dragged onto their column.
  const tab = catalogTab(page)
  const sources = page.getByTestId("workspace-leaf-sources")
  const from = await tab.boundingBox()
  const onto = await sources.boundingBox()
  if (from === null || onto === null) throw new Error("the tab or the column has no box")

  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(onto.x + onto.width / 2, onto.y + onto.height / 2, { steps: 12 })
  // Nothing is offered, so nothing is promised before the button comes up.
  await expect(sources.locator(".workspace-leaf__zone")).toHaveCSS("display", "none")
  await page.mouse.up()

  // Still where it was, and the screen is still three columns. See P1 and P3.
  await expect(
    page.getByTestId("workspace-leaf-navigate").locator('[data-testid^="workspace-tab-catalog:"]')
  ).toBeVisible()
  await expect(sources.getByTestId("connectors-head")).toBeVisible()
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(3)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("tables stack as tabs in the right column and survive a reload", async ({ page }) => {
  const name = `e2e-cols-rows-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await expect(rowsTabs(page)).toHaveCount(1)
  await openNode(page, "pg_namespace")
  await expect(rowsTabs(page)).toHaveCount(2)
  await expect(page.getByTestId("workspace-scene")).toHaveCount(0)

  // A data tab is named after the node and nothing else. Whose it is used to
  // stand beside the title; it moved into the tooltip of the icon when that
  // icon started leading back to the catalog — see reveal.spec.ts.
  await expect(rowsTabs(page).first()).toContainText("pg_class")
  await expect(rowsTabs(page).first()).not.toContainText(name)

  // Three columns still, so the tables went beside each other and not on top
  // of the list that opened them.
  await expect(page.locator('[data-testid^="workspace-leaf-"]')).toHaveCount(3)

  await page.reload()
  await expect(rowsTabs(page)).toHaveCount(2)
  await expect(page.getByTestId("catalog-list")).toBeVisible()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

/** Where every icon of a column of connections stands, by connection name. */
async function iconsAt(scope: Page | Locator, prefix: string) {
  const found = await scope.locator(`[data-testid^="${prefix}"]`).evaluateAll((nodes, cut) =>
    nodes.map((node) => {
      const box = node.getBoundingClientRect()
      return { name: (node.getAttribute("data-testid") ?? "").slice(cut), x: box.x, y: box.y }
    }), prefix.length)
  return new Map(found.map((icon) => [icon.name, icon]))
}

/**
 * Every icon stands where it stood, not merely one: a pushed-aside column two
 * pixels shorter per row than the list put the thirteenth icon twenty-five
 * pixels above its place. A drift that builds up row by row needs rows to show
 * in, so the scenario brings two connections rather than the one an empty
 * database would leave it. A quarter of a pixel, because a column stepping at
 * the button's 31.97 rather than the row's 32 is off by 0.39 at the thirteenth.
 */
function expectSamePlaces(wide: Map<string, { x: number; y: number }>, narrow: typeof wide) {
  expect(wide.size).toBeGreaterThan(1)
  expect([...narrow.keys()].sort()).toEqual([...wide.keys()].sort())
  for (const [name, at] of wide) {
    const now = narrow.get(name)
    expect(Math.abs((now?.x ?? Infinity) - at.x), `${name} sideways`).toBeLessThan(0.25)
    expect(Math.abs((now?.y ?? Infinity) - at.y), `${name} up or down`).toBeLessThan(0.25)
  }
}

test("pushing the column of sources aside takes away the name and nothing else", async ({
  page,
}) => {
  const name = `e2e-rail-same-${Date.now()}`
  const second = `${name}-files`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await createFileConnector(page, second)

  const box = async (locator: ReturnType<typeof page.getByTestId>) => {
    const found = await locator.boundingBox()
    if (found === null) throw new Error("no box")
    return found
  }

  // Wide: the column's name first and the plus after it, as every head of a
  // list has them; the icon of the source below, the state dot on that icon,
  // and the name beside it.
  const plusWide = await box(page.getByTestId("add-connector"))
  const titleWide = await box(
    page.getByTestId("connectors-head").getByText("Connections", { exact: true })
  )
  expect(plusWide.x).toBeGreaterThan(titleWide.x + titleWide.width)
  const iconWide = await box(page.getByTestId(`connector-edit-${name}`))
  const dotWide = await box(page.getByTestId(`connector-state-${name}`))
  await expect(page.getByTestId(`connector-${name}`)).toContainText(name)
  const iconsWide = await iconsAt(page, "connector-edit-")

  // The dot sits on the icon rather than at the end of the row.
  expect(dotWide.x).toBeGreaterThan(iconWide.x)
  expect(dotWide.x + dotWide.width).toBeLessThan(iconWide.x + iconWide.width + 2)

  await page.getByTestId("app-toggle-first-panel").click()
  // Wait for the collapse to have happened before measuring anything: a box
  // read while the column is still wide is a race, and this assertion was
  // already at the end of the test doing nothing for it.
  await expect(page.getByTestId("connector-list")).toHaveCount(0)
  // The strip stands down with its chevron: only the rail remains.
  await expect(page.getByTestId("workspace-collapse-sources")).toHaveCount(0)

  const plusNarrow = await box(page.getByTestId("add-connector"))
  const iconNarrow = await box(page.getByTestId(`connector-rail-${name}`))
  const dotNarrow = await box(page.getByTestId(`connector-state-${name}`))

  // The same column: the list does not move and only the names are gone. The
  // plus stays in a head of the same height and comes to stand over the
  // icons, as the Dashboards rail's does.
  expectSamePlaces(iconsWide, await iconsAt(page, "connector-rail-"))
  expect(Math.abs(dotNarrow.x - dotWide.x)).toBeLessThan(0.5)
  expect(Math.abs(dotNarrow.y - dotWide.y)).toBeLessThan(0.5)
  expect(Math.abs(plusNarrow.y - plusWide.y)).toBeLessThan(0.5)
  expect(Math.abs((plusNarrow.x + plusNarrow.width / 2) - (iconNarrow.x + iconNarrow.width / 2))).toBeLessThan(1)

  // Pipelines draws the same column of its own, and pushes it aside the same.
  await page.getByTestId("app-toggle-first-panel").click()
  await expect(page.getByTestId("connector-list")).toBeVisible()
  await page.getByTestId("space-pipelines").click()
  const rail = page.getByTestId("pipelines-rail")
  await expect(rail.getByTestId("connector-list")).toBeVisible()
  const pipelinesWide = await iconsAt(rail, "connector-edit-")
  await page.getByTestId("app-toggle-first-panel").click()
  await expect(rail.getByTestId("connector-list")).toHaveCount(0)
  expectSamePlaces(pipelinesWide, await iconsAt(rail, "pipelines-rail-"))
  await page.getByTestId("app-toggle-first-panel").click()
  await expect(rail.getByTestId("connector-list")).toBeVisible()
  await page.getByTestId("space-data").click()

  await deleteConnector(page, second)
  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("a pushed-aside column of sources still opens one of them", async ({ page }) => {
  const name = `e2e-rail-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)

  await page.getByTestId("app-toggle-first-panel").click()
  expect((await page.getByTestId("workspace-leaf-sources").boundingBox())?.width ?? 0)
    .toBeLessThan(48)

  // What survives the width is the icon of the source and the state dot, and
  // pressing the icon does what the row does: it opens the catalog.
  const icon = page.getByTestId(`connector-rail-${name}`)
  await expect(icon).toBeVisible()
  await expect(page.getByTestId(`connector-state-${name}`)).toBeVisible()
  await icon.click()

  await expect(catalogTab(page)).toContainText(name)
  await expect(page.getByTestId("catalog-list")).toContainText("connector")

  // And a new connection can still be started from that width. The same test
  // id as the wide column carries, because it is the same action: the strip
  // and the panel stand under v-if/v-else and never exist together.
  await page.getByTestId("add-connector").click()
  await expect(page.getByTestId("adapter-catalog")).toBeVisible()
  await closeWindowDialog(page, "adapter-catalog")
  await expect(page.getByTestId("adapter-catalog")).toHaveCount(0)

  await page.getByTestId("app-toggle-first-panel").click()
  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("clears a strip of tabs down to the one being looked at", async ({ page }) => {
  const name = `e2e-close-others-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")
  await openNode(page, "pg_namespace")
  await expect(rowsTabs(page)).toHaveCount(2)

  // The command is a head button like any other, the size of the ones over
  // the connections.
  const closeOthers = page.getByTestId("workspace-close-others-work")
  // Not over the connections, whose head has no tabs to close.
  await expect(page.getByTestId("workspace-close-others-sources")).toHaveCount(0)
  const headButton = await connectionsHead(page).getByRole("button").first().boundingBox()
  const closeBox = await closeOthers.boundingBox()
  expect([closeBox?.width, closeBox?.height]).toEqual([headButton?.width, headButton?.height])
  await closeOthers.click()

  // The one that was showing is the one that stays: the rest go the way a
  // cross would have sent them, one at a time.
  await expect(rowsTabs(page)).toHaveCount(1)
  await expect(rowsTabs(page)).toContainText("pg_namespace")
  // Still there, off: nothing else to close, and nothing beside it moved.
  await expect(page.getByTestId("workspace-close-others-work")).toBeDisabled()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("every column goes away and comes back, and none of them scrolls the page", async ({
  page,
}) => {
  const name = `e2e-collapse-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  // A schema with a hundred and fifty relations in it: a short list would
  // prove nothing about where the scrolling happens.
  await pickSchema(page, "pg_catalog")
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")
  await openNode(page, "pg_class")
  await expect(page.getByTestId("row-grid")).toContainText("relname")

  // Nothing here is taller than the window: each column scrolls inside itself.
  const scrolls = await page.evaluate(
    () => document.documentElement.scrollHeight > document.documentElement.clientHeight
  )
  expect(scrolls).toBe(false)

  const rows = page.locator(".catalog-list__rows")
  const inner = await rows.evaluate((el) => el.scrollHeight > el.clientHeight)
  expect(inner).toBe(true)

  // The connections narrow to a strip of their own icons; the header button
  // brings them back, the strip keeping no chevron of its own.
  const narrow = page.getByTestId("app-toggle-first-panel")
  await narrow.click()
  expect((await page.getByTestId("workspace-leaf-sources").boundingBox())?.width ?? 0)
    .toBeLessThan(48)
  await expect(narrow).toBeVisible()
  await narrow.click()
  expect((await page.getByTestId("workspace-leaf-sources").boundingBox())?.width ?? 0)
    .toBeGreaterThan(50)

  // The other two have nothing to show at that width, so they leave the screen
  // for the bar at the foot of it and come back from there with what was in
  // them. The column of work leaves what can be opened in it standing in its
  // place; the catalog gives its room to the columns that are left.
  for (const id of ["navigate", "work"]) {
    const leaf = page.getByTestId(`workspace-leaf-${id}`)
    const wide = (await leaf.boundingBox())?.width ?? 0
    const aside = page.getByTestId(`workspace-aside-${id}`)
    const headButton = await connectionsHead(page).getByRole("button").first().boundingBox()
    const asideBox = await aside.boundingBox()
    expect([asideBox?.width, asideBox?.height]).toEqual([headButton?.width, headButton?.height])
    await aside.click()

    const onTheBar = page.getByTestId("workspace-taskbar").getByTestId(`workspace-aside-${id}`)
    await expect(onTheBar).toBeVisible()
    if (id === "navigate") await expect(leaf).toHaveCount(0)
    else await expect(page.getByTestId("workspace-scene")).toBeVisible()

    await onTheBar.click()
    await expect(onTheBar).toHaveCount(0)
    expect((await leaf.boundingBox())?.width ?? 0).toBeGreaterThan(wide - 40)
  }

  // And what was in them is still in them.
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")
  await expect(rowsTabs(page)).toContainText("pg_class")

  // Asking for something that is already in a column on the bar brings the
  // column back: the press used to mark a tab active inside a column nobody
  // could see, and nothing happened at all.
  await page.getByTestId("workspace-aside-navigate").click()
  await expect(page.getByTestId("workspace-leaf-navigate")).toHaveCount(0)
  await openConnector(page, name)
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")
  await expect(
    page.getByTestId("workspace-taskbar").getByTestId("workspace-aside-navigate")
  ).toHaveCount(0)

  // The same for the way back from a table to where it lives.
  await page.getByTestId("workspace-aside-navigate").click()
  await expect(page.getByTestId("workspace-leaf-navigate")).toHaveCount(0)
  await page.getByTestId("panel-reveal").click()
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})


test("the bar at the foot offers what hangs off nothing else", async ({ page }) => {
  const sql = `e2e-bar-pg-${Date.now()}`
  const files = `e2e-bar-file-${Date.now()}`
  await login(page)
  await freshLayout(page)
  await createPostgresConnector(page, sql)
  await createFileConnector(page, files)

  const queries = page.getByTestId("command-queries")

  // Nothing is being read, and the library is a person's own: it opens all
  // the same. What acts on a connection lives in that connection's own menu.
  await expect(queries).toBeEnabled()
  await expect(page.getByTestId("command-backups")).toHaveCount(0)

  // A source that runs queries: the tooltip names it (D69).
  await openConnector(page, sql)
  await expect(queries).toBeEnabled()
  await queries.hover()
  await expect(page.getByText(`Queries written against ${sql}`)).toBeVisible()

  // And whatever else is open, the library stays reachable.
  await openConnector(page, files)
  await expect(queries).toBeEnabled()

  // Pressed from the connection, the library opens in the panel at the foot,
  // beside Services and Terminals, filtered to it; pressed again, it hides
  // (D143).
  await openConnector(page, sql)
  await queries.click()
  await expect(page.getByTestId("bottom-panel")).toHaveAttribute("aria-label", "Queries")
  await expect(queries).toHaveAttribute("aria-pressed", "true")
  await expect(page.getByTestId("queries-connector")).toHaveValue(sql)
  await expect(page.locator('[data-testid^="workspace-tab-queries"]')).toHaveCount(0)
  await queries.click()
  await expect(page.getByTestId("bottom-panel")).toHaveCount(0)

  for (const name of [sql, files]) {
    await deleteConnector(page, name)
    await expect(connectorRow(page, name)).toHaveCount(0)
  }
})

test("every tab shows its own panel after a trip to Preferences and back", async ({ page }) => {
  const name = `e2e-return-${Date.now()}`
  await login(page)
  await createFileConnector(page, name)
  await openConnector(page, name)

  // A tab closed before leaving is what made the panels come back under keys
  // another panel had held: the workspace hands its keys out afresh when it is
  // mounted again, and the panels drawn under them were remembered by key.
  await openNode(page, "sample.csv")
  const sample = page.locator('[data-testid^="workspace-tab-rows:"]').filter({ hasText: "sample.csv" })
  await sample.locator('[data-testid^="workspace-close-"]').click()
  await expect(sample).toHaveCount(0)
  await openNode(page, "accounts.csv")
  await expect(page.getByTestId("row-grid")).toContainText("slug")
  await openNode(page, "notes.txt")
  await expect(page.getByTestId("content-editor")).toContainText("line 1")

  // Left and entered again within the application, as a person does: a reload
  // would have started everything afresh and hidden the fault.
  await page.getByTestId("user-menu").click()
  await page.getByTestId("menu-item-preferences").click()
  await page.getByTestId("back-to-workspace").click()

  await page.locator('[data-testid^="workspace-tab-rows:"]').filter({ hasText: "accounts.csv" }).click()
  await expect(page.getByTestId("row-grid")).toContainText("slug")
  await page.locator('[data-testid^="workspace-tab-content:"]').filter({ hasText: "notes.txt" }).click()
  await expect(page.getByTestId("content-editor")).toContainText("line 1")
  await page.locator('[data-testid^="workspace-tab-catalog:"]').filter({ hasText: name }).click()
  await expect(page.getByTestId("catalog-list")).toContainText("accounts.csv")

  await deleteConnector(page, name)
})
