import { expect, test } from "@playwright/test"

import { openNode, pickSchema } from "./utils/catalog"
import { login } from "./utils/login"
import { signedApi } from "./utils/search"
import { openConnector } from "./utils/workspace"

// The development MongoDB of compose.override.yml, as the backend reaches it.
const MONGODB = {
  host: "mongodb",
  port: 27017,
  tls_mode: "disabled",
  auth_method: "user_password",
  user: "root",
  password: "dataplayer",
  auth_source: "admin",
}
const DATABASE = "e2e_cards"

test.use({ actionTimeout: 15_000, navigationTimeout: 20_000 })

const FILMS = [
  {
    title: "The Great Train Robbery",
    plot: "A group of bandits stage a brazen train hold-up.",
    year: 1903,
    genres: ["Short", "Western"],
    poster: "https://example.com/posters/robbery.jpg",
    imdb: { rating: 7.4, votes: 9847 },
    released: { $date: { $numberLong: "-2085523200000" } },
  },
  {
    year: 1914,
    title: "Gertie the Dinosaur",
    genres: ["Animation"],
    plot: "The cartoonist Winsor McCay brings the Dinosaurus back to life.",
    poster: "https://example.com/posters/gertie.jpg",
    imdb: { rating: 7.3, votes: 1837 },
  },
]

/**
 * A collection's documents read as cards (D525) and a picture loaded only on
 * asking (D526): the switch in the documents panel's head, kept for the
 * collection, a card under the document's own commands, and Edit opening the
 * same editor as a tree's.
 */
test("reads a collection's documents as cards and back as trees", async ({ page }) => {
  test.setTimeout(90_000)
  const name = `e2e-cards-${Date.now()}`
  const collection = `films_${Date.now()}`
  await login(page)
  const api = await signedApi(page)

  const made = await page.request.post(`${api.base}/connectors/`, {
    headers: api.headers,
    data: { name, adapter_type: "mongodb", options: MONGODB },
  })
  expect(made.ok(), await made.text()).toBeTruthy()
  const id = ((await made.json()) as { id: string }).id
  const checked = await page.request.post(`${api.base}/connectors/${id}/check`, { headers: api.headers, data: {} })
  if (!(checked.ok() && ((await checked.json()) as { ok: boolean }).ok)) {
    await page.request.delete(`${api.base}/connectors/${id}`, { headers: api.headers })
    test.skip(true, "MongoDB does not answer; start it with `docker compose up -d mongodb`")
  }
  // A collection is made before a document goes in; the database is made
  // with its first collection the first time.
  const database = await page.request.post(`${api.base}/connectors/${id}/actions/create_database`, {
    headers: api.headers,
    data: { node_id: null, params: { name: DATABASE, collection } },
  })
  if (!database.ok()) {
    const made = await page.request.post(`${api.base}/connectors/${id}/actions/create_collection`, {
      headers: api.headers,
      data: { node_id: DATABASE, params: { name: collection } },
    })
    expect(made.ok(), await made.text()).toBeTruthy()
  }
  for (const film of FILMS) {
    const added = await page.request.post(`${api.base}/connectors/${id}/documents/new`, {
      headers: api.headers,
      data: { node_id: `${DATABASE}.${collection}`, text: JSON.stringify(film) },
    })
    expect(added.ok(), await added.text()).toBeTruthy()
  }

  try {
    await page.reload()
    await openConnector(page, name)
    await pickSchema(page, DATABASE)
    await openNode(page, collection)
    await page.getByTestId("grid-documents").click()

    const documents = page.getByTestId("document")
    await expect(documents).toHaveCount(2)
    await expect(page.getByTestId("document-card")).toHaveCount(0)

    const layout = page.getByTestId("documents-layout")
    await expect(layout).toHaveAccessibleName("Read as cards")
    await layout.click()
    await expect(layout).toHaveAccessibleName("Read as trees")
    const cards = page.getByTestId("document-card")
    await expect(cards).toHaveCount(2)
    // Planned once for the page: both films are titled by their title, though
    // the second was written with its year first.
    await expect(page.getByTestId("document-title")).toHaveText(["The Great Train Robbery", "Gertie the Dinosaur"])
    const first = cards.first()
    await expect(first).toContainText("A group of bandits")
    await expect(first.getByTestId("view-section").filter({ hasText: "Imdb" })).toContainText("Rating")

    // The picture names its host and is not loaded until asked for.
    await expect(first.locator("img")).toHaveCount(0)
    await first.getByTestId("view-image-show").click()
    await expect(first.locator("img")).toHaveAttribute("referrerpolicy", "no-referrer")

    // A card keeps the document's commands, and Edit opens the same editor.
    await documents.first().getByTestId("document-edit").click()
    await expect(documents.first().getByTestId("document-save")).toBeVisible()
    await documents.first().getByTestId("document-cancel").click()

    // Kept for the collection: opened again, it reads as cards.
    await page.getByTestId("documents-layout").click()
    await expect(page.getByTestId("document-card")).toHaveCount(0)
    await page.getByTestId("documents-layout").click()
    await page.reload()
    await expect(page.getByTestId("document-card")).toHaveCount(2)
  } finally {
    await page.request.post(`${api.base}/connectors/${id}/actions/drop_relation`, {
      headers: api.headers,
      data: { node_id: `${DATABASE}.${collection}`, params: {} },
    })
    await page.request.delete(`${api.base}/connectors/${id}`, { headers: api.headers })
  }
})
