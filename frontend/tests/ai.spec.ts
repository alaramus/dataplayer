import { expect, test } from "@playwright/test"
import type { Locator } from "@playwright/test"

import { historyRows } from "./utils/ai"
import { openNode, pickSchema } from "./utils/catalog"
import { createPostgresConnector } from "./utils/connectors"
import { login } from "./utils/login"
import { chooseTheme } from "./utils/theme"
import { deleteConnector, openConnector } from "./utils/workspace"

test("opens the composer automatically when the agent history is empty", async ({ page }) => {
  await page.route("**/api/v1/ai/conversations", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { data: [], count: 0 } })
    } else {
      await route.fallback()
    }
  })
  await page.route("**/api/v1/ai/quick-chats", async (route) => {
    if (route.request().method() === "GET") await route.fulfill({ json: [] })
    else await route.fallback()
  })

  await login(page)
  await page.getByTestId("space-ai").click()

  await expect(page.getByTestId("ai-history")).toHaveAttribute("aria-busy", "false")
  await expect(page.getByTestId("ai-message-input")).toBeVisible()
  await expect(page.getByTestId("ai-draft-head")).toContainText("New chat")
})

test("the transcript runs under the composer to the foot of the card, however short the card", async ({ page }) => {
  // Nothing running, so the panel at the foot is the same whatever the
  // development server has left behind.
  await page.route(/\/api\/v1\/services\/(\?.*)?$/, (route) => route.request().method() === "GET"
    ? route.fulfill({ json: [] })
    : route.fallback())
  await page.setViewportSize({ width: 1280, height: 720 })
  await login(page)
  await page.getByTestId("space-ai").click()
  await page.getByTestId("ai-new-chat").click()

  const card = page.getByTestId("ai-conversation-card")
  const messages = page.getByTestId("ai-messages")
  const composer = page.getByTestId("ai-composer")
  const examples = page.getByTestId("ai-examples")
  await expect(examples).toBeVisible()
  const boxOf = async (locator: Locator) => {
    const box = await locator.boundingBox()
    if (box === null) throw new Error("the element has no box")
    return box
  }
  const footOf = (box: { y: number; height: number }) => box.y + box.height

  // The scroller reaches the foot of the card, its border aside, and the
  // composer stands inside it.
  expect(footOf(await boxOf(card)) - footOf(await boxOf(messages))).toBeLessThanOrEqual(1.5)
  expect(footOf(await boxOf(composer))).toBeLessThan(footOf(await boxOf(messages)))

  // The panel at the foot dragged up as far as it goes leaves the chat a card
  // shorter than its examples.
  await page.getByTestId("command-services").click()
  await expect(page.getByTestId("bottom-panel")).toBeVisible()
  const gap = await boxOf(page.getByTestId("workspace-separator").last())
  await page.mouse.move(gap.x + gap.width / 2, gap.y + gap.height / 2)
  await page.mouse.down()
  await page.mouse.move(gap.x + gap.width / 2, 4, { steps: 10 })
  await page.mouse.up()
  expect(await messages.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(true)

  // Nothing in the transcript is painted over the composer, which is what an
  // example did when the card was this short.
  const box = await boxOf(composer)
  for (const y of [box.y + box.height / 4, box.y + box.height / 2]) {
    const onComposer = await page.evaluate(
      (point) =>
        (document.elementFromPoint(point.x, point.y)?.closest('[data-testid="ai-composer"]') ??
          null) !== null,
      { x: box.x + box.width / 2, y }
    )
    expect(onComposer).toBe(true)
  }

  // Scrolled to the end, the last example stops above the composer.
  await messages.evaluate((element) => { element.scrollTop = element.scrollHeight })
  const last = await boxOf(examples.getByRole("button").last())
  expect(footOf(last)).toBeLessThanOrEqual((await boxOf(composer)).y)
})

test("keeps unsent text when leaving and returning to the AI space", async ({ page }) => {
  await login(page)
  await page.getByTestId("space-ai").click()
  const rows = await historyRows(page)
  const before = await rows.count()
  await page.getByTestId("ai-new-chat").click()
  const input = page.getByTestId("ai-message-input")
  await expect(input).toBeVisible()
  // The model's field, the first of the two the wrapper holds (model, then effort).
  await expect(page.getByTestId("ai-chat-model").locator(".q-field__control").first()).toHaveCSS("height", "32px")
  await expect(page.getByTestId("ai-chat-model").locator(".q-field__control").nth(1)).toHaveCSS("height", "32px")
  await input.fill("A question I have not sent")

  await page.getByTestId("space-data").click()
  await page.getByTestId("space-ai").click()

  await expect(page.getByTestId("ai-message-input")).toHaveValue("A question I have not sent")
  await expect(rows).toHaveCount(before)
  await page.getByTestId("space-data").click()
  await page.getByTestId("space-ai").click()
  await expect(rows).toHaveCount(before)
})

test("starts a chat from an example question", async ({ page }) => {
  await login(page)
  await page.getByTestId("space-ai").click()
  await page.getByTestId("ai-new-chat").click()
  const examples = page.getByTestId("ai-examples")
  await expect(examples.getByRole("button")).toHaveCount(4)
  // Somebody typing is asking their own question: the examples step aside.
  const input = page.getByTestId("ai-message-input")
  await input.fill("My own question")
  await expect(examples).toHaveCount(0)
  await input.fill("")
  await expect(examples).toBeVisible()

  // The answer is not the point, so the message is taken without a model.
  const messages = /\/api\/v1\/ai\/conversations\/[^/]+\/messages$/
  await page.route(messages, (route) => route.fulfill({
    status: 202,
    json: { conversation_id: /conversations\/([^/]+)\/messages/.exec(route.request().url())?.[1] },
  }))
  const sent = page.waitForRequest(messages)
  await examples.getByRole("button", { name: "Show my connections" }).click()
  expect((await sent).postData()).toContain("Show my connections")
  const active = page.locator('[data-testid^="ai-chat-row-"][data-active="true"]')
  await expect(active).toHaveCount(1)
  await expect(input).toHaveValue("")

  const id = ((await active.getAttribute("data-testid")) ?? "").replace("ai-chat-row-", "")
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  await page.request.delete(`${server.url}/api/v1/ai/conversations/${id}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
})

test("attaches named workspace tabs without overflowing a narrow composer", async ({ page }) => {
  const name = `e2e-ai-context-${Date.now()}`
  await login(page)
  await chooseTheme(page, "dark")
  await createPostgresConnector(page, name)
  await openConnector(page, name)
  await pickSchema(page, "pg_catalog")
  await openNode(page, "pg_class")

  await page.getByTestId("space-ai").click()
  // Open a draft explicitly so this scenario does not depend on which chat is
  // selected from the existing history.
  await page.getByTestId("ai-new-chat").click()
  await expect(page.getByTestId("ai-new-chat")).toBeEnabled()
  await page.getByTestId("ai-attach").click()
  await page.getByTestId("menu-item-tabs").click()
  const dialog = page.getByTestId("ai-context-dialog")
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole("checkbox", { name: `${name} · Catalog`, exact: true })).toBeVisible()
  await expect(dialog.getByRole("checkbox", { name: `${name} · pg_class · Rows`, exact: true })).toBeVisible()

  await page.setViewportSize({ width: 420, height: 760 })
  const dialogBox = await dialog.boundingBox()
  expect(dialogBox).not.toBeNull()
  expect(dialogBox!.x).toBeGreaterThanOrEqual(0)
  expect(dialogBox!.x + dialogBox!.width).toBeLessThanOrEqual(420)
  expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)

  await dialog.getByRole("checkbox", { name: `${name} · Catalog`, exact: true }).click()
  await dialog.getByRole("checkbox", { name: `${name} · pg_class · Rows`, exact: true }).click()
  await dialog.getByRole("button", { name: "Done", exact: true }).click()
  const contexts = page.getByLabel("Tabs attached to the next message")
  await expect(contexts).toContainText(`${name} · Catalog`)
  await expect(contexts).toContainText(`${name} · pg_class · Rows`)
  expect(await contexts.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)

  await page.getByRole("button", { name: `Remove ${name} · Catalog`, exact: true }).click()
  await expect(contexts).not.toContainText(`${name} · Catalog`)
  await page.getByTestId("space-data").click()
  await page.setViewportSize({ width: 1280, height: 720 })
  await deleteConnector(page, name)
})

test("opens, restores and manages the application agent space", async ({ page }) => {
  await login(page)

  await page.getByTestId("space-ai").click()
  await expect(page.getByTestId("space-ai")).toHaveAttribute("aria-pressed", "true")
  await expect(page.getByTestId("ai-space")).toBeVisible()
  await expect(page.getByTestId("ai-space").getByTestId("workspace-separator")).toBeVisible()
  await expect(page.getByTestId("ai-rail")).toBeVisible()
  await expect(page.getByTestId("ai-conversation-card")).toBeVisible()
  const railBackground = await page.getByTestId("ai-rail").evaluate((element) => getComputedStyle(element).backgroundColor)
  await expect(page.getByTestId("ai-conversation-card")).toHaveCSS("background-color", railBackground)
  await page.getByTestId("ai-new-chat").click()
  await expect(page.getByTestId("ai-message-input")).toBeVisible()
  const composerBox = await page.getByTestId("ai-composer").boundingBox()
  const conversationBox = await page.getByTestId("ai-conversation-card").boundingBox()
  expect(composerBox).not.toBeNull()
  expect(conversationBox).not.toBeNull()
  expect(composerBox!.width).toBeLessThan(conversationBox!.width)
  expect(composerBox!.x).toBeGreaterThan(conversationBox!.x)
  await expect(page.getByTestId("ai-send")).toHaveAttribute("aria-label", "Send")

  const active = page.locator('[data-testid^="ai-chat-row-"][data-active="true"]')
  const chatCount = await (await historyRows(page)).count()
  await page.getByTestId("ai-new-chat").click()
  await expect(page.getByTestId("ai-new-chat")).toBeEnabled()
  await expect(active).toHaveCount(0)
  await expect(page.locator('[data-testid^="ai-chat-row-"]')).toHaveCount(chatCount)
  await page.getByTestId("ai-new-chat").click()
  await expect(page.locator('[data-testid^="ai-chat-row-"]')).toHaveCount(chatCount)
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  const created = await page.request.post(`${server.url}/api/v1/ai/conversations`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(created.ok(), await created.text()).toBe(true)
  const conversationId = (await created.json()).id as string
  await page.reload()
  await page.getByTestId(`ai-chat-${conversationId}`).click()
  await expect(active).toHaveAttribute("data-testid", `ai-chat-row-${conversationId}`)

  // Collapsed, the rail keeps a head with the plus alone in it, on the strip
  // the open chat's head stands on.
  await page.getByTestId("app-toggle-first-panel").click()
  await expect(page.getByTestId("ai-history")).toHaveCount(0)
  const railHead = page.getByTestId("ai-rail-head")
  const chatHead = page.getByTestId("ai-chat-head")
  await expect(railHead.getByRole("button")).toHaveCount(1)
  await expect(railHead.getByTestId("ai-new-chat")).toHaveAttribute("aria-label", "New chat")
  await expect(page.getByTestId("ai-new-project")).toHaveCount(0)
  await expect(railHead).toHaveCSS(
    "background-color",
    await chatHead.evaluate((element) => getComputedStyle(element).backgroundColor)
  )
  const bottomOf = async (testId: string) => {
    const box = await page.getByTestId(testId).boundingBox()
    return Math.round((box?.y ?? 0) + (box?.height ?? 0))
  }
  expect(await bottomOf("ai-rail-head")).toBe(await bottomOf("ai-chat-head"))
  await page.getByTestId("app-toggle-first-panel").click()
  await expect(page.getByTestId("ai-history")).toBeVisible()
  // Expanded, the settings gear stands in the head, after the filter and
  // before the new project.
  await expect(page.getByTestId("ai-open-settings")).toHaveAttribute("aria-label", "Settings")
  const gear = (await page.getByTestId("ai-open-settings").boundingBox())!
  const filter = (await page.getByTestId("ai-filter-open").boundingBox())!
  const project = (await page.getByTestId("ai-new-project").boundingBox())!
  expect(gear.x).toBeGreaterThan(filter.x + filter.width)
  expect(project.x).toBeGreaterThan(gear.x + gear.width)

  // The open chat is named above the conversation and renamed from the pencil
  // beside the name, in a window, as a dashboard is.
  const heading = page.getByTestId("ai-chat-heading")
  const pencil = page.getByTestId("ai-chat-rename")
  expect((await pencil.boundingBox())!.x).toBeGreaterThan((await heading.boundingBox())!.x)
  await pencil.click()
  const field = page.getByTestId("ai-rename-input")
  await expect(page.getByRole("dialog", { name: "Rename chat" })).toBeVisible()
  await expect(field).toBeFocused()
  // The old title is selected, so typing replaces it.
  await page.keyboard.type("Playwright agent chat")
  await expect(field).toHaveValue("Playwright agent chat")
  await field.fill("")
  await expect(page.getByTestId("ai-rename-save")).toBeDisabled()
  await field.fill("Playwright agent chat")
  await field.press("Enter")
  await expect(page.getByRole("dialog", { name: "Rename chat" })).toHaveCount(0)
  await expect(heading).toHaveText("Playwright agent chat")
  await expect(active).toContainText("Playwright agent chat")

  await page.getByTestId("ai-filter-open").click()
  const chatFilter = page.getByTestId("ai-name-filter")
  await expect(chatFilter).toBeFocused()
  await expect(page.getByTestId("ai-new-chat")).toHaveCount(0)
  await chatFilter.fill("PLAYWRIGHT AGENT CHAT")
  await expect(active).toBeVisible()
  await chatFilter.fill("no chat has this name")
  await expect(active).toHaveCount(0)
  await expect(page.getByTestId("ai-history")).toContainText("No matching chats or projects")
  await chatFilter.press("Escape")
  await expect(page.getByTestId("ai-new-chat")).toBeVisible()
  await expect(active).toBeVisible()

  // The composer follows what is typed and then stops: no corner grip to drag,
  // and a long draft never squeezes the transcript off the card.
  const composer = page.getByTestId("ai-message-input")
  await expect(composer).toHaveCSS("resize", "none")
  await composer.fill("word ".repeat(400))
  expect((await composer.boundingBox())?.height).toBeLessThanOrEqual(150)
  await expect(page.getByTestId("ai-messages")).toBeVisible()
  await composer.fill("")

  // The model is chosen in the chat itself and stays with it, and it is what
  // the next chat starts with: the settings show it too.
  await page.getByTestId("ai-chat-model").click()
  await page.getByRole("option", { name: /^Claude Sonnet 5\.6/ }).click()
  await expect(page.getByTestId("ai-chat-model")).toContainText("Claude Sonnet 5.6")
  await page.reload()
  await expect(page.getByTestId("ai-chat-model")).toContainText("Claude Sonnet 5.6")

  // The key on the provider heading opens the same key window the settings do.
  await page.getByTestId("ai-chat-model").click()
  await page.getByRole("listbox")
    .getByRole("button", { name: "Manage Anthropic API key" }).click()
  await expect(page.getByTestId("ai-key-dialog")).toBeVisible()
  await page.getByTestId("ai-key-dialog").getByRole("button", { name: "Close" }).click()

  // Files travel with a message beside the tabs (D142). An image shows itself,
  // and one the chosen model cannot read holds the message back until it goes.
  await page.getByTestId("ai-attach").click()
  await expect(page.getByTestId("menu-item-files")).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByTestId("ai-file-input").setInputFiles([
    { name: "notes.md", mimeType: "text/markdown", buffer: Buffer.from("Order 42 shipped late.\n") },
    {
      name: "dot.png",
      mimeType: "image/png",
      buffer: Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
        "base64"
      ),
    },
  ])
  const files = page.getByTestId("ai-file-chip")
  await expect(files).toHaveCount(2)
  await expect(files.nth(1).locator("img")).toBeVisible()
  await expect(page.getByTestId("ai-send")).toBeEnabled()
  await page.getByTestId("ai-chat-model").click()
  await page.getByRole("option", { name: /DeepSeek V4 Pro/ }).click()
  await expect(files.nth(1)).toContainText("DeepSeek V4 Pro does not read images")
  await expect(page.getByTestId("ai-send")).toBeDisabled()
  await page.getByRole("button", { name: "Remove dot.png" }).click()
  await expect(page.getByTestId("ai-send")).toBeEnabled()
  await page.getByRole("button", { name: "Remove notes.md" }).click()
  await expect(files).toHaveCount(0)
  await page.getByTestId("ai-chat-model").click()
  await page.getByRole("option", { name: /^Claude Sonnet 5\.6/ }).click()
  await expect(page.getByTestId("ai-chat-model")).toContainText("Claude Sonnet 5.6")

  // What the agent may change belongs to the chat too, and read only is the
  // narrow end of the three.
  await page.getByTestId("ai-chat-policy").click()
  await page.getByRole("option", { name: /Read only/ }).click()
  await expect(page.getByTestId("ai-chat-policy")).toHaveValue("Read only")
  // The settings' switch for every chat is offered there too, and choosing it
  // is turning that switch on.
  await page.getByTestId("ai-chat-policy").click()
  // The select shows the choice before the server keeps it (D537), so the
  // reload below waits for the setting itself.
  const everyChatKept = page.waitForResponse(
    (response) => response.url().endsWith("/api/v1/ai/settings") && response.request().method() === "PATCH"
  )
  await page.getByRole("option", { name: /Allow all changes in every chat/ }).click()
  await expect(page.getByTestId("ai-chat-policy")).toHaveValue(/Allow all changes in every chat/)
  await everyChatKept
  // Speaking the message is offered beside it; whether this browser can listen
  // is its own answer, and the tooltip carries it either way.
  await expect(page.getByTestId("ai-dictate")).toBeVisible()

  await page.reload()
  await expect(page.getByTestId("space-ai")).toHaveAttribute("aria-pressed", "true")
  await expect(page.getByTestId("ai-space")).toBeVisible()
  await expect(page.getByTestId(`ai-chat-row-${conversationId ?? ""}`)).toHaveAttribute("data-active", "true")

  await page.getByTestId("space-data").click()
  await expect(page.getByTestId("ai-space")).toHaveCount(0)
  await page.getByTestId("space-ai").click()
  await expect(page.getByTestId(`ai-chat-row-${conversationId ?? ""}`)).toHaveAttribute("data-active", "true")

  // The gear opens the agent's section of Preferences, Models first.
  await page.getByTestId("ai-open-settings").click()
  await page.waitForURL("/preferences/ai/models")
  await expect(page.getByTestId("ai-settings")).toBeVisible()
  await expect(page.getByTestId("ai-model")).toContainText("Claude Sonnet 5.6")
  await page.getByTestId("preferences-part-ai-confirmations").click()
  await expect(page.getByTestId("ai-allow-all")).toHaveAttribute("aria-checked", "true")
  await page.getByTestId("ai-allow-all").click()
  await expect(page.getByTestId("ai-allow-all")).toHaveAttribute("aria-checked", "false")
  await page.getByTestId("preferences-part-ai-models").click()

  await page.getByTestId("ai-model").click()
  // A heading of the list, not one of its options: the arrows pass over it.
  const providerKey = page.getByRole("listbox")
    .getByRole("button", { name: "Manage Anthropic API key" })
  await expect(providerKey).toBeVisible()
  await providerKey.click()
  await expect(page.getByTestId("ai-key-dialog")).toBeVisible()
  await expect(page.getByTestId("ai-provider-key")).toBeVisible()
  await page.getByTestId("ai-key-dialog").getByRole("button", { name: "Close" }).click()

  // Back to the workspace comes back to the chat it left.
  await page.getByTestId("back-to-workspace").click()
  await page.waitForURL("/")
  await expect(page.getByTestId("ai-messages")).toBeVisible()
  // Read only gave way when every chat was allowed from here.
  await expect(page.getByTestId("ai-chat-policy")).toHaveValue("Ask before changes")
  await expect(page.getByTestId(`ai-chat-row-${conversationId ?? ""}`)).toHaveAttribute(
    "data-active", "true"
  )

  // A chat is pinned above the rest and archived out of the history from its
  // row; it is deleted only from the archive, in the settings.
  const id = conversationId ?? ""
  const row = page.getByTestId(`ai-chat-row-${id}`)
  // Its buttons are the pointer's: a chat clicked and left carries none.
  await page.getByTestId(`ai-chat-${id}`).click()
  await page.getByTestId("ai-messages").hover()
  await expect(page.getByTestId(`ai-pin-${id}`)).toBeHidden()
  await row.hover()
  await expect(page.getByTestId(`ai-pin-${id}`)).toHaveAttribute("aria-pressed", "false")
  await page.getByTestId(`ai-pin-${id}`).click()
  // Into the Pinned folder at the top, which folds as a project does.
  const pinnedChats = page.getByTestId("ai-pinned-chats")
  await expect(pinnedChats.getByTestId(`ai-chat-row-${id}`)).toBeVisible()
  await expect(page.locator('[data-testid="ai-pinned-chats"], [data-testid^="ai-project-"], [data-testid="ai-loose-chats"]').first())
    .toHaveAttribute("data-testid", "ai-pinned-chats")
  await page.getByTestId("ai-pinned-toggle").click()
  await expect(row).toHaveCount(0)
  await page.getByTestId("ai-pinned-toggle").click()
  await expect(row).toBeVisible()
  await row.hover()
  await expect(page.getByTestId(`ai-pin-${id}`)).toHaveAttribute("aria-pressed", "true")
  // A project is a folder and nothing else: the chat moves into it, hides with
  // it, and outlives it.
  await page.getByTestId("ai-new-project").click()
  // Offered a name, focused, so Create alone makes a project.
  await expect(page.getByTestId("ai-project-name")).toHaveValue(/^New project( \d+)?$/)
  await expect(page.getByTestId("ai-project-name")).toBeFocused()
  await page.getByTestId("ai-project-name").fill("Playwright project")
  await page.getByTestId("ai-project-save").click()
  const toggle = page
    .locator('[data-testid^="ai-project-toggle-"]')
    .filter({ hasText: "Playwright project" })
  await expect(toggle).toBeVisible()
  const projectId = ((await toggle.getAttribute("data-testid")) ?? "").replace(
    "ai-project-toggle-", ""
  )
  // A folder counts its chats in brackets, and an empty one counts nothing.
  await expect(toggle).not.toContainText("(")
  // A line under the pinned folder and one under the last project, none
  // between two projects and none above the first group.
  const rules = page.getByTestId("ai-history").getByRole("separator")
  const looseGroups = await page.getByTestId("ai-loose-chats").count()
  await expect(rules).toHaveCount(1 + looseGroups)
  await expect(pinnedChats.getByRole("separator")).toHaveCount(0)
  await expect(page.getByTestId("ai-loose-chats").getByRole("separator")).toHaveCount(looseGroups)
  for (const rule of await rules.all()) await expect(rule).toBeVisible()

  // A chat begun from a project's row is made in it. The answer is not the
  // point, so the message is taken without a model being asked.
  await toggle.click()
  await toggle.hover()
  await page.getByTestId(`ai-project-new-chat-${projectId}`).click()
  await expect(page.getByTestId("ai-draft-head")).toContainText("New chat in “Playwright project”")
  await page.route(/\/api\/v1\/ai\/conversations\/[^/]+\/messages$/, (route) => route.fulfill({
    status: 202,
    json: { conversation_id: /conversations\/([^/]+)\/messages/.exec(route.request().url())?.[1] },
  }))
  await page.getByTestId("ai-message-input").fill("Made in a project")
  await page.getByTestId("ai-send").click()
  const projectChats = page.getByTestId(`ai-project-${projectId}`).locator('[data-testid^="ai-chat-row-"]')
  await expect(projectChats).toHaveCount(1)
  await expect(projectChats).toHaveAttribute("data-active", "true")
  const madeId = ((await projectChats.getAttribute("data-testid")) ?? "").replace("ai-chat-row-", "")
  await page.unroute(/\/api\/v1\/ai\/conversations\/[^/]+\/messages$/)
  await expect(toggle).toContainText("(1)")

  await row.hover()
  await page.getByTestId(`ai-move-${id}`).click()
  await page.locator('[data-testid^="menu-item-"]').filter({ hasText: "Playwright project" }).click()
  await expect(page.getByTestId(`ai-project-${projectId}`).getByTestId(`ai-chat-row-${id}`)).toBeVisible()
  await expect(toggle).toContainText("(2)")
  // Moved into a project it is no longer pinned, and cannot be pinned there.
  await expect(pinnedChats.getByTestId(`ai-chat-row-${id}`)).toHaveCount(0)
  await row.hover()
  await expect(page.getByTestId(`ai-pin-${id}`)).toHaveCount(0)

  await toggle.click()
  await expect(row).toHaveCount(0)
  await toggle.click()
  await expect(row).toBeVisible()

  // Deleting it asks where its chats go: the list by default, or the archive.
  await toggle.hover()
  await page.getByTestId(`ai-project-delete-${projectId}`).click()
  const question = page.getByRole("dialog", { name: "Delete project?" })
  await expect(question).toContainText("Where do its 2 chats go?")
  await expect(question.getByRole("radio", { name: "Move them to the chat list" })).toBeChecked()
  await question.getByRole("radio", { name: "Archive them" }).click()
  await question.getByRole("button", { name: "Delete" }).click()
  await expect(toggle).toHaveCount(0)
  await expect(row).toHaveCount(0)

  await page.getByTestId("ai-open-settings").click()
  await page.waitForURL("/preferences/ai/models")
  await page.getByTestId("preferences-part-ai-archive").click()
  const archived = page.getByTestId(`ai-archived-${id}`)
  await expect(archived).toContainText("Playwright agent chat")
  await expect(page.getByTestId(`ai-archived-${madeId}`)).toBeVisible()
  await page.getByTestId(`ai-restore-${id}`).click()
  await expect(archived).toHaveCount(0)
  await page.getByTestId("back-to-workspace").click()
  await page.waitForURL("/")
  await expect(row).toBeVisible()

  await row.hover()
  await page.getByTestId(`ai-archive-${id}`).click()
  await page.getByTestId("ai-open-settings").click()
  await page.getByTestId("preferences-part-ai-archive").click()
  await expect(archived).toBeVisible()
  await page.getByTestId(`ai-delete-${id}`).click()
  await page.getByRole("dialog", { name: "Delete chat?" }).getByRole("button", { name: "Delete" }).click()
  await expect(archived).toHaveCount(0)
})

test("marks each chat in the history by what its agent is doing, in both themes", async ({ page }) => {
  // The states come from the server's flags, so the list is answered here:
  // a real run cannot be held failed, paused and working at once.
  const chats = [
    { title: "Quiet chat", state: "idle", flags: {} },
    { title: "Working chat", state: "working", flags: { active: true } },
    { title: "Waiting chat", state: "waiting", flags: { active: true, waiting: true } },
    { title: "Failed chat", state: "failed", flags: { failed: true } },
  ].map((chat, index) => ({ ...chat, id: `00000000-0000-4000-8000-00000000000${String(index + 1)}` }))
  await page.route(/\/api\/v1\/ai\/conversations(\?[^/]*)?$/, (route) => {
    const request = route.request()
    if (request.method() !== "GET" || request.url().includes("archived=true")) return route.fallback()
    return route.fulfill({
      json: {
        data: chats.map((chat) => ({
          id: chat.id, title: chat.title, updated_at: new Date().toISOString(),
          active: false, waiting: false, failed: false, pinned: false, archived: false,
          project_id: null, ...chat.flags,
        })),
        count: chats.length,
      },
    })
  })
  await login(page)

  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    await page.getByTestId("space-ai").click()
    await historyRows(page)
    // The AI button's own tooltip, left by the click, would stand beside a chat's.
    await page.mouse.move(0, 0)
    await expect(page.locator(".app-tooltip")).toHaveCount(0)
    const fill = (tone: string) => page.evaluate((name) => {
      const probe = document.createElement("span")
      probe.className = `dp-tone-fill-${name}`
      document.body.append(probe)
      const colour = getComputedStyle(probe).backgroundColor
      probe.remove()
      return colour
    }, tone)
    const look = (id: string) => page.getByTestId(`ai-chat-state-${id}`).evaluate((dot) => {
      const style = getComputedStyle(dot)
      return { border: style.borderTopWidth, background: style.backgroundColor, animation: style.animationName }
    })
    const [quiet, working, waiting, failed] = chats

    // An empty ring, a pulsing grey dot, the warning's yellow and the error's red.
    for (const chat of chats) {
      await expect(page.getByTestId(`ai-chat-state-${chat.id}`)).toHaveAttribute("data-state", chat.state)
    }
    expect(await look(quiet?.id ?? "")).toMatchObject({ border: "1px", background: "rgba(0, 0, 0, 0)", animation: "none" })
    expect((await look(working?.id ?? "")).animation).not.toBe("none")
    expect((await look(waiting?.id ?? "")).background).toBe(await fill("warning"))
    expect((await look(failed?.id ?? "")).background).toBe(await fill("error"))
    // What the dot means is said on hover, under the name, and to a screen reader.
    await expect(page.getByTestId(`ai-chat-${waiting?.id ?? ""}`))
      .toHaveAttribute("aria-description", "The agent waits for your answer")
    await page.getByTestId(`ai-chat-${waiting?.id ?? ""}`).hover()
    await expect(page.locator(".app-tooltip")).toHaveText(/Waiting chat\s*The agent waits for your answer/)
    await page.getByTestId(`ai-chat-${quiet?.id ?? ""}`).hover()
    await expect(page.locator(".app-tooltip")).toHaveText("Quiet chat")
    await page.mouse.move(0, 0)
    await expect(page.locator(".app-tooltip")).toHaveCount(0)
    await page.getByTestId("ai-history").screenshot({ path: `test-results/ai-chat-states-${theme}.png` })
  }

  // Nothing pulses for somebody who asked for less motion.
  await page.emulateMedia({ reducedMotion: "reduce" })
  expect(await page.getByTestId(`ai-chat-state-${chats[1]?.id ?? ""}`)
    .evaluate((dot) => getComputedStyle(dot).animationName)).toBe("none")
  await chooseTheme(page, "light")
})
