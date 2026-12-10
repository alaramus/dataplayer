import { expect, test } from "@playwright/test"

import type { Page } from "@playwright/test"

import {
  addFilter,
  catalogAction,
  catalogCheck,
  catalogRow,
  hideSchema,
  pickSchema,
  shownSchemas,
} from "./utils/catalog"
import { createFileConnector, createPostgresConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { toast } from "./utils/notices"
import { signedApi } from "./utils/search"
import { requireE2EService } from "./utils/services"
import { connectorRow, deleteConnector, editConnector, openConnector } from "./utils/workspace"

test("browses a database as a list filtered by schema", async ({ page }) => {
  const name = `e2e-catalog-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)

  await openConnector(page, name)

  const filter = page.getByTestId("catalog-filter")
  const field = page.locator(".catalog-panel__filter .q-field__control")
  const idleLine = await field.evaluate((element) => getComputedStyle(element).boxShadow)
  expect(idleLine).not.toBe("none")
  await filter.focus()
  const focusedLine = await field.evaluate((element) => getComputedStyle(element).boxShadow)
  expect(focusedLine).not.toBe(idleLine)

  // Schemas are a grouping, not a level: the list shows the relations of the
  // first real schema straight away, without a step through `public`.
  const list = page.getByTestId("catalog-list")
  await expect(list).toContainText("connector")
  expect(await shownSchemas(page)).toContain("public")

  // A database is one level deep — schemas are a grouping, not a place — so
  // there is no path, and a pill holding nothing but a home button would be
  // one more thing to read on a line that has none to spare.
  await expect(page.getByTestId("catalog-path")).toHaveCount(0)

  // A column is not a row of the catalog: the grid on the right has them.
  await expect(catalogRow(page, "adapter_type")).toHaveCount(0)

  await pickSchema(page, "pg_catalog")
  await expect(list).toContainText("pg_class")
  // Two groupings are on, so each row says which one it came from.
  await expect(catalogRow(page, "pg_class")).toContainText("pg_catalog")

  await page.getByTestId("catalog-filter").fill("pg_class")
  await expect(catalogRow(page, "connector")).toHaveCount(0)
  await expect(catalogRow(page, "pg_class")).toBeVisible()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

/**
 * U05 and U06: every row was announced by the copy button inside it - "Copy
 * pg_class pg_class" - the tick boxes had no name at all, and a row that took
 * focus showed nothing, its outline being transparent.
 */
test("a catalog row says what it is and shows where the keyboard is", async ({ page }) => {
  const name = `e2e-catalog-keyboard-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await expect(catalogRow(page, "pg_class")).toBeVisible()

  // Named by what each control does, so opening, ticking and copying are
  // three different sentences.
  await expect(page.getByRole("button", { name: "Open pg_class", exact: true })).toBeVisible()
  await expect(
    page.getByRole("checkbox", { name: "Select pg_class", exact: true })
  ).toBeVisible()
  await expect(
    page.getByRole("checkbox", { name: "Select everything here", exact: true })
  ).toBeVisible()

  // And the row shows that it has the keyboard. The outline is the one every
  // row carries for the reveal mark, so this asks for its colour.
  const row = catalogRow(page, "pg_class")
  await row.focus()
  const outline = await row.evaluate((node) => getComputedStyle(node).outlineColor)
  expect(outline).not.toBe("rgba(0, 0, 0, 0)")
  expect(outline).not.toBe("transparent")

  await deleteConnector(page, name)
})

test("opens on the schemas chosen last time, not on the default set", async ({
  page,
}) => {
  // The default rule — every real schema while there are few — is for a
  // connection nobody has an opinion about yet. Turning one off and finding it
  // back after a reload is the application overruling the person.
  const name = `e2e-catalog-groups-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  expect(await shownSchemas(page)).toContain("demo_lab")
  await hideSchema(page, "demo_lab")
  expect(await shownSchemas(page)).not.toContain("demo_lab")

  await page.reload()
  await expect(page.getByTestId("catalog-list")).toContainText("connector")
  const afterReload = await shownSchemas(page)
  expect(afterReload).toContain("public")
  expect(afterReload).not.toContain("demo_lab")

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("keeps the catalog's measured column clear of its scrollbar", async ({ page }) => {
  const name = `e2e-catalog-scrollbar-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")

  const list = page.getByTestId("catalog-list")
  await expect(list).toContainText("pg_namespace")
  // The system schema always has enough relations to exercise real scrolling.
  await expect.poll(() => list.evaluate((element) => element.scrollHeight > element.clientHeight))
    .toBe(true)

  const countEdges: number[] = []
  for (const label of ["pg_class", "pg_namespace"]) {
    const row = catalogRow(page, label)
    await row.scrollIntoViewIfNeeded()
    const rowBox = await row.boundingBox()
    if (rowBox === null) throw new Error(`${label} has no catalog row box`)
    const viewportRight = await list.evaluate((element) =>
      element.getBoundingClientRect().left + element.clientLeft + element.clientWidth
    )
    const inset = await list.evaluate((element) =>
      Number.parseFloat(getComputedStyle(element).paddingInlineEnd)
    )
    // clientWidth excludes a classic scrollbar, and the list's own inset
    // stands between the rows and it. Read rather than written here: the
    // inset is a choice of look, kept small on purpose, and a number in the
    // test would only repeat it.
    expect(inset).toBeGreaterThan(0)
    expect(viewportRight - (rowBox.x + rowBox.width)).toBeGreaterThanOrEqual(inset - 0.5)

    const count = row.getByText(/ rows$|^N\/A$/)
    await expect(count).toBeVisible()
    const countBox = await count.boundingBox()
    if (countBox === null) throw new Error(`${label} has no row count box`)
    expect(countBox.x + countBox.width).toBeLessThanOrEqual(rowBox.x + rowBox.width)
    expect(await count.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)
    countEdges.push(countBox.x + countBox.width)
  }
  expect(Math.max(...countEdges) - Math.min(...countEdges)).toBeLessThan(1)

  await deleteConnector(page, name)
})

test("says what a relation is, from the same line a file uses", async ({ page }) => {
  const name = `e2e-relation-details-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  // A table of the server's own: it always exists, and it has columns and
  // indexes, where a nearly empty one would let every line below pass at zero.
  await pickSchema(page, "pg_catalog")
  await catalogCheck(page, "pg_class").click()
  await catalogAction(page, "client:details")

  const details = page.getByTestId("summary-view")
  await expect(details).toContainText("pg_class")
  await expect(details).toContainText("Table")
  await expect(details).toContainText("pg_catalog")
  await expect(details).toContainText("Columns")
  await expect(details).toContainText("Indexes")
  // The source's own wording for what opening it would show, not this
  // screen's, exactly as a file's summary carries it.
  await expect(details).toContainText("View as table")
  await expect(details).toContainText("View DDL")
  // An ordinary table is a table on the line above, so it is not said twice.
  await expect(details).not.toContainText("Stored as")

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("detects a framework and toggles its table filter from the catalog", async ({ page }) => {
  const name = `e2e-framework-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  const badge = page.getByTestId("catalog-framework-alembic")
  const filter = page.getByTestId("catalog-filter")
  await expect(badge).toBeVisible()
  await expect(badge).toHaveAttribute("aria-pressed", "false")
  await badge.click()
  await expect(filter).toHaveValue("alembic_version")
  await expect(badge).toHaveAttribute("aria-pressed", "true")
  await expect(catalogRow(page, "alembic_version")).toBeVisible()
  await expect(catalogRow(page, "connector")).toHaveCount(0)

  // The detector remains visible while its filter narrows the table list.
  await badge.click()
  await expect(filter).toHaveValue("")
  await expect(catalogRow(page, "connector")).toBeVisible()
  await filter.fill("connector")
  await filter.press("Escape")
  await expect(badge).toHaveAttribute("aria-pressed", "false")
  await badge.focus()
  await badge.press("Enter")
  await expect(filter).toHaveValue("alembic_version")
  await badge.click()

  // A marker in an unselected schema must not label the remaining schemas.
  await hideSchema(page, "public")
  await expect(badge).toHaveCount(0)
  await pickSchema(page, "public")
  await expect(badge).toBeVisible()
  await deleteConnector(page, name)
})

test("keeps filter history per connector and remembers deletions after reload", async ({ page }) => {
  const first = `e2e-history-first-${Date.now()}`
  const second = `e2e-history-second-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, first)
  await createPostgresConnector(page, second)
  await openConnector(page, first)

  const filter = page.getByTestId("catalog-filter")
  const history = page.getByTestId("catalog-search-history")
  await filter.fill("pg_class")
  await filter.press("Enter")
  await filter.fill("connector")
  // Leaving the field remembers ordinary filtering too, without Enter. The
  // click lands on the connections head's title: its centre is a command
  // button there now, and Tab never leaves the field's own controls to blur.
  await page.getByText("Connections", { exact: true }).click()
  await filter.click()
  await expect(history).toBeVisible()
  await expect(filter).toBeFocused()
  // Clicking an already focused field keeps its history open and typing stays possible.
  await filter.click()
  await filter.fill("still typing")
  await expect(filter).toBeFocused()
  await expect(history).toBeVisible()
  await filter.fill("connector")
  await expect(page.getByTestId("menu-item-connector")).toBeVisible()
  await page.getByTestId("menu-item-pg_class").click()
  await expect(filter).toHaveValue("pg_class")
  await expect(filter).toBeFocused()
  await expect(history).toHaveCount(0)

  await filter.click()
  await page.getByRole("button", { name: "Remove “pg_class” from history", exact: true }).click()
  await expect(page.getByTestId("menu-item-pg_class")).toHaveCount(0)
  await expect(page.getByTestId("menu-item-connector")).toBeVisible()
  await expect(filter).toHaveValue("pg_class")
  await page.keyboard.press("Escape")
  await expect(history).toHaveCount(0)
  await filter.click()
  await expect(history).toBeVisible()
  await page.getByText("Connections", { exact: true }).click()
  await expect(history).toHaveCount(0)

  await openConnector(page, second)
  await filter.click()
  await expect(history).toHaveCount(0)
  await filter.fill("other connector")
  await filter.press("Enter")

  await page.reload()
  await openConnector(page, first)
  await filter.click()
  await expect(page.getByTestId("menu-item-connector")).toBeVisible()
  await expect(page.getByTestId("menu-item-pg_class")).toHaveCount(0)
  await expect(page.getByTestId("menu-item-other connector")).toHaveCount(0)
  await page.getByRole("button", { name: "Remove “connector” from history", exact: true })
    .press("Enter")
  await expect(page.getByTestId("menu-item-connector")).toHaveCount(0)
  await expect(history).toHaveCount(0)

  for (const name of [first, second]) await deleteConnector(page, name)
})

test("catalog tabs that do not fit give up their names, the one opened longest ago first", async ({ page }) => {
  const stamp = Date.now()
  const names = [1, 2, 3, 4, 5].map((n) => `e2e-fit-${stamp}-catalog-${n}`)
  const tab = (name: string) => page.getByRole("tab", { name, exact: true })
  const iconOnly = /workspace-leaf__tab--icon/
  await page.setViewportSize({ width: 1280, height: 800 })
  await login(page)
  for (const name of names) {
    await createPostgresConnector(page, name)
    await openConnector(page, name)
    await expect(tab(name)).toHaveAttribute("aria-selected", "true")
  }
  const [first, second, , , last] = names as [string, string, string, string, string]

  // Five long names do not fit the column: the active tab keeps its name.
  await expect(tab(last)).not.toHaveClass(iconOnly)
  await expect(tab(first)).toHaveClass(iconOnly)

  // Chosen again, the first is the newest, and the second is now the oldest.
  await tab(first).click()
  await expect(tab(first)).not.toHaveClass(iconOnly)
  await expect(tab(second)).toHaveClass(iconOnly)

  // The name it no longer shows is in the hover text; the icon is no button.
  await page.getByTestId(`workspace-tab-icon-${await tabPanelId(page, second)}`).hover()
  await expect(page.locator(".app-tooltip")).toHaveText(second)

  // The order is kept with the layout.
  await page.reload()
  await expect(tab(first)).toHaveAttribute("aria-selected", "true")
  await expect(tab(first)).not.toHaveClass(iconOnly)
  await expect(tab(second)).toHaveClass(iconOnly)

  for (const name of names) await deleteConnector(page, name)
})

async function tabPanelId(page: import("@playwright/test").Page, name: string): Promise<string> {
  const id = await page.getByRole("tab", { name, exact: true }).getAttribute("data-testid")
  return (id ?? "").replace(/^workspace-tab-/, "")
}

test("deleting a connection asks whether its open tabs go with it", async ({ page }) => {
  const closed = `e2e-tabs-closed-${Date.now()}`
  const kept = `e2e-tabs-kept-${Date.now()}`
  const catalogTabs = page.locator('[data-testid^="workspace-tab-icon-catalog:"]')
  await login(page)

  // Ticked, as it starts: the tab closes with the connection.
  await createPostgresConnector(page, closed)
  await openConnector(page, closed)
  await expect(catalogTabs).toHaveCount(1)
  await editConnector(page, closed)
  await page.getByTestId("delete-connector").click()
  await expect(page.getByTestId("confirm-also")).toContainText("(1)")
  await page.getByTestId("confirm-accept").click()
  await expect(connectorRow(page, closed)).toHaveCount(0)
  await expect(catalogTabs).toHaveCount(0)

  // Unticked: the tab stays, to say its connection is gone.
  await createPostgresConnector(page, kept)
  await openConnector(page, kept)
  await editConnector(page, kept)
  await page.getByTestId("delete-connector").click()
  await page.getByTestId("confirm-also").click()
  await page.getByTestId("confirm-accept").click()
  await expect(connectorRow(page, kept)).toHaveCount(0)
  await expect(catalogTabs).toHaveCount(1)
  await page.locator('[data-testid^="workspace-close-catalog:"]').click()
  await expect(catalogTabs).toHaveCount(0)
})

test("a tree says where it stands, keeps its branches over a reload and shuts them at once", async ({ page, request }) => {
  await requireE2EService("zookeeper")
  const name = `e2e-tree-${Date.now()}`
  await login(page)
  const api = await signedApi(page)
  const made = await request.post(`${api.base}/connectors/`, {
    headers: api.headers,
    data: {
      name,
      adapter_type: "zookeeper",
      options: { host: "zookeeper", port: 2181, auth_method: "anonymous" },
    },
  })
  expect(made.ok(), await made.text()).toBe(true)
  const id = (await made.json() as { id: string }).id
  try {
    await page.reload()
    await openConnector(page, name)
    const place = page.getByTestId("catalog-place")
    await expect(place).toContainText("Whole tree")
    await expect(page.getByTestId("catalog-path")).toHaveCount(0)
    await page.getByTestId("catalog-panel").screenshot({ path: "test-results/catalog-tree-place.png" })

    // Collapse all stands beside the menu and shuts every open branch.
    const panel = page.getByTestId("catalog-panel")
    const row = (name: string) =>
      panel.getByRole("treeitem", { name: new RegExp(`^${name}( |$)`) })
    // By its arrow: a znode holds data, so a click on its name opens that.
    await row("zookeeper").locator(".q-tree__arrow").first().click()
    await expect(row("quota")).toBeVisible()
    // The tab keeps what is open, so a reload opens it again.
    await page.reload()
    await expect(row("quota")).toBeVisible()
    await page.getByTestId("catalog-collapse-all").click()
    await expect(row("quota")).toBeHidden()
    await page.reload()
    await expect(row("zookeeper")).toBeVisible()
    await expect(row("quota")).toBeHidden()
  } finally {
    await request.delete(`${api.base}/connectors/${id}`, { headers: api.headers })
  }
})

/**
 * The head of a catalog is the same height whatever the source is.
 *
 * Moving between two connections must not move the list under them, and the
 * head holds different things for different sources: a path for a directory,
 * a choice of schemas for a database, and a menu only where the source has
 * actions. Asserted rather than looked at once, because the next source type
 * is what would break it.
 */
async function headHeight(page: Page): Promise<number> {
  const box = await page.locator(".catalog-panel__head").boundingBox()
  if (box === null) throw new Error("the head of the catalog has no box")
  return Math.round(box.height)
}

test("the head of a catalog is one height across source types", async ({ page }) => {
  const database = `e2e-sym-db-${Date.now()}`
  const files = `e2e-sym-files-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, database)
  await createFileConnector(page, files)

  // A database: a choice of schemas and no menu — postgres declares no
  // actions. The icon of the source lives on the tab, not in the head.
  await openConnector(page, database)
  await expect(page.getByTestId("catalog-list")).toContainText("connector")
  const withGroups = await headHeight(page)

  await pickSchema(page, "pg_catalog")
  await expect(page.getByTestId("catalog-list")).toContainText("pg_class")
  expect(await headHeight(page)).toBe(withGroups)

  // Personal storage at its root: a menu and a path with only the
  // home button — the strip stays visible even at the top so it does
  // not appear and disappear when walking in and out.
  await openConnector(page, files)
  await expect(page.getByTestId("catalog-path")).toBeVisible()
  await expect(page.getByTestId("catalog-actions")).toBeVisible()
  expect(await headHeight(page)).toBe(withGroups)

  // And inside a folder, where the path appears and the head must not grow.
  await catalogRow(page, "reports").click()
  await expect(page.getByTestId("catalog-path")).toBeVisible()
  expect(await headHeight(page)).toBe(withGroups)

  for (const name of [database, files]) {
    await deleteConnector(page, name)
    await expect(connectorRow(page, name)).toHaveCount(0)
  }
})

test("opens a report the connection publishes about itself", async ({ page }) => {
  const name = `e2e-reports-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  // The line the source wrote about the section is an aside, so it ends with
  // the rows' own measurements rather than running on from the name. Not to
  // the pixel: a measurement sits in a shared column and this row lays itself
  // out, so the two differ by the empty track between them at most.
  const section = (await page.getByTestId("catalog-caption-System").boundingBox())!
  const counted = (await page.getByTestId("catalog-caption-connector").boundingBox())!
  expect(Math.abs(section.x + section.width - (counted.x + counted.width))).toBeLessThan(8)

  // The section sits at the root beside the schemas and is walked into, so
  // eight rows about the server never sit above the reader's own tables.
  await catalogRow(page, "System").click()
  await expect(page.getByTestId("catalog-list")).toContainText("Tablespaces")
  // The source's own line about each report, not a caption the list invents.
  await expect(catalogRow(page, "Tablespaces")).toContainText("size")

  // A report opens as cards (D543) and as the ordinary grid on request, and
  // carries the columns no relation holds: this is the whole reason a report
  // is a statement (D55).
  await catalogRow(page, "Tablespaces").click()
  await expect(page.getByTestId("row-card").first()).toContainText("pg_default")
  await page.getByTestId("row-cards-table").click()
  await expect(page.getByTestId("grid-cell-0-name")).toContainText("pg_default")
  await expect(page.getByTestId("grid-cell-0-objects")).toBeVisible()

  // Read-only: nothing about a subquery names a row to write back to.
  await expect(page.getByTestId("grid-insert-row")).toHaveCount(0)

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})

test("opens a relation's source-issued DDL without making it editable", async ({ page }) => {
  const name = `e2e-ddl-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  await catalogRow(page, "connector").click()
  await expect(page.getByTestId("grid-content")).toBeVisible()
  await page.getByTestId("grid-content").click()

  const ddl = page.getByTestId("sql-editor")
  await expect(ddl).toBeVisible()
  await expect(ddl).toContainText("CREATE TABLE")
  await expect(ddl).toContainText("connector")
  // Focusable, so the keyboard reaches the text rather than the page: only
  // changes are blocked, not reading and copying.
  await expect(ddl.locator(".cm-content")).toHaveAttribute("contenteditable", "true")

  // Select-all lands in the DDL rather than across the application.
  await ddl.locator(".cm-content").click()
  await page.keyboard.press("ControlOrMeta+a")
  const selected = await ddl.locator(".cm-content").evaluate((content) => {
    const anchor = window.getSelection()?.anchorNode ?? null
    return anchor !== null && content.contains(anchor)
  })
  expect(selected).toBe(true)

  await page.getByTestId("sql-view-table").click()
  await expect(page.getByTestId("grid-header")).toBeVisible()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})


test("the processes report is a task manager, not just a table", async ({ page }) => {
  const name = `e2e-processes-${Date.now()}`
  await login(page)
  await createPostgresConnector(page, name)
  await openConnector(page, name)

  await catalogRow(page, "System").click()
  await catalogRow(page, "Processes").click()

  // Nobody chose this: the source said the report is about what is happening
  // this second, and the grid started there (D70).
  const refresh = page.getByTestId("grid-auto-refresh")
  await expect(refresh).toHaveAttribute("data-refresh", "5")

  // A page of a report is still a page: it is downloaded, shared, charted and
  // opened as a query. The one command withdrawn is the copy — a table made
  // out of a report is a moment nobody can refresh (D72). Greyed rather than
  // gone: a command keeps its place and says why it cannot be used, so the
  // row does not change shape as somebody walks between a table and a report.
  await expect(page.getByTestId("grid-create-table")).toBeDisabled()
  for (const kept of ["grid-download", "grid-share", "grid-charts", "grid-query"]) {
    await expect(page.getByTestId(kept)).toBeVisible()
  }
  await expect(page.getByTestId("grid-filter")).toBeVisible()

  // The commands are the source's own, offered on this report and on no
  // other — in the corner of the row each one is about rather than in the row
  // of buttons, because the pid they act on is on screen already (D70).
  await expect(page.getByTestId("grid-row-command-run-cancel_query")).toHaveCount(0)

  // An idle client backend: cancelling one has nothing to cancel, which is
  // what makes this safe to run against the database the suite is using.
  await addFilter(page, "state", "equals", "idle")
  await page.getByTestId("grid-row-0").hover()
  await expect(page.getByTestId("grid-row-command-terminate_backend-0")).toBeVisible()
  // And the corner holds no way to read the row downwards: a report is a
  // statement's answer, with no model and no key to show beside it (D111).
  await expect(page.getByTestId("grid-open-row-0")).toHaveCount(0)

  await page.getByTestId("grid-row-command-cancel_query-0").click()
  await page.getByTestId("confirm-accept").click()
  await expect(
    toast(page, "asked to stop")
  ).toBeVisible()

  // Another report in the same section offers none of it: the commands
  // belong to one node, not to the source.
  await catalogRow(page, "Settings").click()
  await expect(page.getByTestId("grid-cell-0-name")).toBeVisible()
  await page.getByTestId("grid-row-0").hover()
  await expect(page.getByTestId("grid-row-command-cancel_query-0")).toHaveCount(0)
  await expect(page.getByTestId("grid-open-row-0")).toHaveCount(0)
  await expect(page.getByTestId("grid-auto-refresh")).toHaveAttribute(
    "data-refresh",
    "off"
  )
  // Settings is a report too, so it withdraws the same one and keeps the rest.
  await expect(page.getByTestId("grid-create-table")).toBeDisabled()
  await expect(page.getByTestId("grid-charts")).toBeVisible()

  await deleteConnector(page, name)
  await expect(connectorRow(page, name)).toHaveCount(0)
})
