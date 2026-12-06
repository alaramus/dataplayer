import { expect, test } from "@playwright/test"

import type { Page } from "@playwright/test"

import { catalogRow, openNode } from "./utils/catalog"
import { createPostgresConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { canvasRow, drawLink, runOnce, pipelineMenu } from "./utils/pipelines"
import { signedApi } from "./utils/search"
import { deleteConnector, openConnector } from "./utils/workspace"

type Api = { base: string; headers: Record<string, string> }

/**
 * Something in the grid's last columns, scrolled to: only the columns in
 * view are drawn (D24), and a feed is wider than the window.
 */
async function atRightEdge(page: Page, testId: string) {
  const target = page.getByTestId(testId)
  await expect(async () => {
    await page.getByTestId("grid-focus").evaluate((el) => { el.scrollLeft = el.scrollWidth })
    await expect(target).toBeAttached({ timeout: 1000 })
  }).toPass()
  return target
}

/** A Binance connection, or the scenario skipped where the server cannot reach Binance. */
async function binanceConnection(page: Page, api: Api, name: string): Promise<string> {
  const made = await page.request.post(`${api.base}/connectors/`, {
    headers: api.headers,
    data: { name, adapter_type: "binance", options: { endpoint: "binance" } },
  })
  expect(made.ok(), await made.text()).toBeTruthy()
  const id = ((await made.json()) as { id: string }).id
  const checked = await page.request.post(`${api.base}/connectors/${id}/check`, {
    headers: api.headers,
    data: {},
  })
  const reachable = checked.ok() && ((await checked.json()) as { ok: boolean }).ok
  if (!reachable) {
    await page.request.delete(`${api.base}/connectors/${id}`, { headers: api.headers })
    test.skip(true, "Binance does not answer from this server")
  }
  return id
}

async function latestSpotTradeId(page: Page, api: Api, connectorId: string): Promise<number> {
  const response = await page.request.post(
    `${api.base}/connectors/${connectorId}/fetch?refresh=true`,
    {
      headers: api.headers,
      data: { node_id: "spot:symbol:BTCUSDT:trades", limit: 1 },
    },
  )
  if (!response.ok()) {
    throw new Error(
      `Could not read the latest BTCUSDT trade: ${await response.text()}`,
    )
  }
  const result = (await response.json()) as {
    columns: { name: string }[]
    rows: (string | null)[][]
  }
  const idColumn = result.columns.findIndex((column) => column.name === "id")
  const id = idColumn < 0 ? null : result.rows[0]?.[idColumn]
  if (id === null || id === undefined) throw new Error("Binance returned no BTCUSDT trade id")
  return Number(id)
}

/**
 * Binance's public market data in the catalog and the grid (D316–D318): a
 * market holds its lists and quote assets, a symbol its feeds, and a feed
 * opens as rows. It reads the real Binance, so it is skipped where the
 * server cannot reach it.
 */
test("walks from a market to a symbol and reads its feeds as rows", async ({ page }) => {
  const name = `e2e-binance-${Date.now()}`
  await login(page)
  const api = await signedApi(page)
  await binanceConnection(page, api, name)

  await page.reload()
  await openConnector(page, name)
  // The connection's own section first, its reports opening as rows (D320),
  // a report of names and values read as one card until the table is asked for (D543).
  await openNode(page, "Exchange")
  await openNode(page, "Rate limit")
  await expect(page.getByRole("term").first()).toHaveText("Spot: limit a minute")
  await page.getByTestId("row-cards-table").click()
  await expect(page.getByTestId("grid-cell-0-Setting")).toHaveText("Spot: limit a minute")
  await page.getByTestId("catalog-home").click()
  await expect(catalogRow(page, "Spot")).toBeVisible()
  await expect(catalogRow(page, "USDⓈ-M futures")).toBeVisible()
  await openNode(page, "Spot")
  await expect(catalogRow(page, "Tickers")).toBeVisible()
  await expect(catalogRow(page, "USDT")).toBeVisible()
  // Nothing in the menu acts on market data, so no row carries a box.
  await expect(page.getByTestId("catalog-check-USDT")).toHaveCount(0)
  await expect(page.getByTestId("catalog-check-all")).toHaveCount(0)
  await expect(page.locator(".catalog-list__tick-space")).toHaveCount(0)

  // Tickers open as a page of rows, the busiest first.
  await openNode(page, "Tickers")
  await expect(page.getByTestId("grid-cell-0-symbol")).not.toBeEmpty()
  await expect(await atRightEdge(page, "grid-column-quote_volume")).toBeVisible()
  await page.getByTestId("grid-focus").evaluate((el) => { el.scrollLeft = 0 })

  await openNode(page, "USDT")
  await openNode(page, "BTCUSDT")
  await expect(catalogRow(page, "Candles")).toBeVisible()
  await expect(catalogRow(page, "Trades")).toBeVisible()

  await openNode(page, "Order book")
  await expect(page.getByTestId("grid-column-cumulative_quantity")).toBeVisible()
  await expect(page.getByTestId("grid-cell-0-side")).toHaveText("bid")

  await openNode(page, "Candles")
  await openNode(page, "1h")
  await expect(page.getByTestId("grid-column-open_time")).toBeVisible()
  await expect(await atRightEdge(page, "grid-cell-0-closed")).toBeVisible()

  await deleteConnector(page, name)
})

/**
 * A symbol's market watched live (D323): its day, candles, book and trades
 * arrive over a socket of their own, and keep arriving.
 */
test("watches a symbol's market live", async ({ page }) => {
  const name = `e2e-binance-market-${Date.now()}`
  await login(page)
  const api = await signedApi(page)
  await binanceConnection(page, api, name)

  await page.reload()
  await openConnector(page, name)
  await openNode(page, "Spot")
  await openNode(page, "USDT")
  await openNode(page, "BTCUSDT")
  await openNode(page, "Market")

  const panel = page.getByTestId("market-panel")
  await expect(panel.getByTestId("market-status")).toHaveText("Live", { timeout: 20_000 })
  await expect(panel.getByTestId("market-price")).not.toHaveText("—")
  await expect(panel.getByTestId("market-chart").locator("svg")).toBeVisible()
  await expect(panel.getByTestId("market-bid")).toHaveCount(12)
  await expect(panel.getByTestId("market-ask")).toHaveCount(12)
  // A trade the snapshot did not hold arrives over the stream.
  const first = await panel.getByTestId("market-trade").count()
  await expect.poll(() => panel.getByTestId("market-trade").count(), { timeout: 20_000 }).toBeGreaterThan(first)

  await deleteConnector(page, name)
})

/**
 * A symbol's trades read on by a pipeline's link into a table it makes, keyed
 * by the trade id, the bookmark kept by DataPlayer (D319).
 */
test("reads a symbol's trades into a table its link makes, each trade once", async ({ page }) => {
  test.setTimeout(120_000)
  const stamp = Date.now()
  const name = `e2e-binance-pipe-${stamp}`
  const database = `e2e-binance-db-${stamp}`
  const table = `e2e_trades_${stamp}`
  await login(page)
  const api = await signedApi(page)
  const connectorId = await binanceConnection(page, api, name)
  await createPostgresConnector(page, database)

  await page.getByTestId("space-pipelines").click()
  const first = page.getByTestId("pipeline-create-first")
  await expect(first.or(page.getByTestId("pipeline-new"))).toBeVisible()
  if (await first.isVisible()) await first.click()
  else await page.getByTestId("pipeline-new").click()
  await expect(page.getByTestId("pipeline-view")).toBeVisible()

  const rail = page.getByTestId("pipelines-rail")
  const picker = page.getByTestId("card-picker")
  await rail.getByTestId(`connector-${name}`).click()
  await picker.getByTestId("catalog-node-Spot").click()
  await picker.getByTestId("catalog-node-USDT").click()
  await picker.getByTestId("catalog-node-BTCUSDT").click()
  await picker.getByTestId("catalog-check-Trades").click()
  await picker.getByTestId("card-picker-done").click()
  await rail.getByTestId(`connector-${database}`).click()
  await picker.getByTestId("catalog-check-public").click()
  await picker.getByTestId("card-picker-done").click()

  await drawLink(page, canvasRow(page, "Trades"), canvasRow(page, "public"))
  const panel = page.getByTestId("link-panel")
  await expect(panel.getByTestId("link-panel-sentence")).toContainText("Add new messages to a new table")
  // Drawn ready with a table named after its source (D364); renamed here.
  const window = page.getByTestId("grid-create-table-dialog")
  await expect(window).toHaveCount(0)
  await panel.getByTestId("link-panel-choose-columns").click()
  await expect(window).toBeVisible()
  await window.getByTestId("grid-create-table-name").fill(table)
  await window.getByTestId("grid-create-table-run").click()
  await expect(window).toHaveCount(0)

  // From now on: the last hour of BTCUSDT is over a hundred thousand trades.
  await page.getByTestId("link-panel-start").click()
  await page.getByRole("option", { name: "Only what is new", exact: true }).click()
  await runOnce(page)
  const result = panel.getByTestId("link-panel-result")
  await expect(result).toContainText("the table was made with a key on id", { timeout: 60_000 })
  await expect(panel.getByTestId("link-panel-reader")).toContainText("dataplayer-link-")
  await page.screenshot({ path: "test-results/binance-pipeline.png" })

  // The first run bookmarks the current line. Wait until Binance advances it
  // so the next run has a real trade to add, rather than correctly reporting
  // that nothing changed between two fast requests.
  const firstLine = await latestSpotTradeId(page, api, connectorId)
  await expect.poll(
    () => latestSpotTradeId(page, api, connectorId),
    { timeout: 60_000, intervals: [1_000, 2_000, 5_000] },
  ).toBeGreaterThan(firstLine)

  await runOnce(page)
  await expect(result).toContainText("new messages added", { timeout: 60_000 })
  await expect(result).not.toContainText("the table was made")

  await pipelineMenu(page, "delete")
  await page.getByTestId("confirm-accept").click()
  await page.getByTestId("space-data").click()
  await deleteConnector(page, database)
  await deleteConnector(page, name)
})
