import { expect, test } from "@playwright/test"

import { historyRows } from "./utils/ai"
import { login } from "./utils/login"
import { toast } from "./utils/notices"

test("opening and closing a quick chat leaves history unchanged", async ({ page }) => {
  await login(page)
  await page.getByTestId("space-ai").click()
  const rows = await historyRows(page)
  const before = await rows.count()
  await page.getByTestId("quick-chat-rail").click()
  await expect(page.getByTestId("quick-chat-window")).toBeVisible()
  // Laid out as the agent's chat is: the composer stands inside the scroller,
  // which the transcript passes under.
  await expect(page.getByTestId("quick-chat-messages").getByTestId("quick-chat-input")).toBeVisible()
  await page.getByRole("button", { name: "Close window" }).click()
  await expect(rows).toHaveCount(before)
})

test("quick chat lives in its own window's history, not the agent's", async ({ page }) => {
  await login(page)
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  expect(token).toBeTruthy()
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  const created = await page.request.post(`${server.url}/api/v1/ai/quick-chats`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(created.ok(), await created.text()).toBe(true)
  const id = (await created.json()).id as string
  const titled = await page.request.patch(`${server.url}/api/v1/ai/quick-chats/${id}`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { title: "A question apart from the agent" },
  })
  expect(titled.ok(), await titled.text()).toBe(true)

  // The agent's history does not show it, whatever its title.
  await page.getByTestId("space-ai").click()
  await expect(page.getByTestId(`ai-chat-row-${id}`)).toHaveCount(0)
  await expect(page.getByTestId("ai-history")).not.toContainText("A question apart from the agent")

  // The quick window's own panel does, with an archive button of its own and no pin.
  await page.getByTestId("quick-chat-rail").click()
  await expect(page.getByTestId("quick-chat-window")).toBeVisible()
  await page.getByTestId("quick-chat-history-toggle").click()
  const panel = page.getByTestId("quick-chat-history")
  await expect(panel).toBeVisible()
  // Open, the History button is the link blue a pinned agent chat is drawn in,
  // not the green AppIconButton's active state gives it.
  const toggleLinkBlue = await page.getByTestId("quick-chat-history-toggle").evaluate((toggle) => {
    const probe = document.createElement("span")
    probe.style.color = "var(--dp-link)"
    toggle.ownerDocument.body.append(probe)
    const linked = getComputedStyle(probe).color
    probe.remove()
    return getComputedStyle(toggle).color === linked
  })
  expect(toggleLinkBlue).toBe(true)
  // The new-chat button says its name on hover, as the agent rail's plus does.
  await panel.getByTestId("quick-chat-history-new").hover()
  await expect(page.getByRole("tooltip").filter({ hasText: "New chat" })).toBeVisible()
  // The panel stands in the transcript's place: no chat behind it, the composer below.
  await expect(page.getByTestId("quick-chat-transcript")).toBeHidden()
  await expect(page.getByTestId("quick-chat-input")).toBeVisible()
  const open = panel.getByTestId(`quick-chat-history-open-${id}`)
  await expect(open).toBeVisible()
  await expect(open).toContainText("A question apart from the agent")
  await expect(panel.getByTestId(`quick-chat-history-delete-${id}`)).toHaveCount(0)
  await expect(panel.getByTestId(`quick-chat-history-pin-${id}`)).toHaveCount(0)
  // Pointed at, the whole row is washed — archive button included — as an
  // agent chat's row is, not the title alone.
  const archive = panel.getByTestId(`quick-chat-history-archive-${id}`)
  await archive.hover()
  const rowWashed = await archive.evaluate((button) => {
    const probe = document.createElement("span")
    probe.style.backgroundColor = "var(--dp-hover)"
    button.ownerDocument.body.append(probe)
    const hovered = getComputedStyle(probe).backgroundColor
    probe.remove()
    return getComputedStyle(button.parentElement as HTMLElement).backgroundColor === hovered
  })
  expect(rowWashed).toBe(true)
  await archive.click()
  await expect(panel.getByTestId(`quick-chat-history-open-${id}`)).toHaveCount(0)
  await page.getByRole("button", { name: "Close window" }).click()

  // The settings archive restores or deletes it, as an agent chat's.
  await page.getByTestId("ai-open-settings").click()
  await page.waitForURL("/preferences/ai/models")
  await page.getByTestId("preferences-part-ai-archive").click()
  const archived = page.getByTestId(`ai-archived-${id}`)
  await expect(archived).toBeVisible()
  // Marked by its kind: the quick chat's bubble, where an agent chat wears the robot.
  await expect(page.getByTestId(`ai-archived-kind-${id}`)).toContainText("add_comment")
  await page.getByTestId(`ai-restore-${id}`).click()
  await page.getByTestId("back-to-workspace").click()
  await page.waitForURL("/")

  // Restored, it is back in the quick window's panel — and opening it there
  // opens it in the quick window, never in the agent's space.
  await page.getByTestId("quick-chat-rail").click()
  await page.getByTestId("quick-chat-history-toggle").click()
  await page.getByTestId(`quick-chat-history-open-${id}`).click()
  await expect(page.getByTestId("quick-chat-window")).toBeVisible()
  await page.getByTestId("quick-chat-history-toggle").click()
  await page.getByTestId(`quick-chat-history-archive-${id}`).click()
  await expect(page.getByTestId(`quick-chat-history-open-${id}`)).toHaveCount(0)
  await page.getByRole("button", { name: "Close window" }).click()
  await page.getByTestId("space-ai").click()
  await page.getByTestId("ai-open-settings").click()
  await page.getByTestId("preferences-part-ai-archive").click()
  await page.getByTestId(`ai-delete-${id}`).click()
  await page.getByRole("dialog", { name: "Delete chat?" }).getByRole("button", { name: "Delete" }).click()
  await expect(page.getByTestId(`ai-archived-${id}`)).toHaveCount(0)
})

test("More details asks about a selection once, and names the chat by it", async ({ page }) => {
  await login(page)
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  const api = `${server.url}/api/v1/ai`
  const headers = { Authorization: `Bearer ${token ?? ""}` }
  const created = await page.request.post(`${api}/conversations`, { headers })
  expect(created.ok(), await created.text()).toBe(true)
  const conversationId = (await created.json()).id as string
  const selection = "MVCC (Multi-Version Concurrency Control)"

  // A message to select, without a model having written it.
  await page.route(`**/api/v1/ai/conversations/${conversationId}`, async (route) => {
    if (route.request().method() !== "GET") return route.continue()
    const real = await (await route.fetch()).json()
    await route.fulfill({ json: {
      ...real,
      messages: [{ id: "m1", role: "user", content: selection, attachments: [], run_id: null, created_at: null }],
    } })
  })
  // And an answer without a provider: what matters is what is asked.
  let asked: string | null = null
  let quickChatId: string | null = null
  let answered: object | null = null
  await page.route(/\/api\/v1\/ai\/quick-chats\/[^/]+\/messages$/, async (route) => {
    asked = (route.request().postDataJSON() as { text: string }).text
    quickChatId = route.request().url().split("/").at(-2) ?? null
    answered = {
      id: quickChatId, title: selection, model_key: null, updated_at: null,
      pinned: false, archived: false, project_id: null,
      messages: [
        { id: "u1", role: "user", content: asked, created_at: null },
        { id: "a1", role: "assistant", content: "An answer.", created_at: null },
      ],
    }
    await route.fulfill({ json: answered })
  })
  // Read again after the send, it is the same answer.
  await page.route(/\/api\/v1\/ai\/quick-chats\/[^/?]+$/, async (route) => {
    const id = route.request().url().split("/").at(-1)
    if (route.request().method() === "GET" && answered !== null && id === quickChatId) {
      await route.fulfill({ json: answered })
    } else {
      await route.continue()
    }
  })

  await page.getByTestId("space-ai").click()
  await page.getByTestId(`ai-chat-${conversationId}`).click()
  const message = page.getByTestId("ai-messages").getByText(selection, { exact: true })
  // Exactly the words, as a drag across them selects them; a triple click
  // takes the paragraph break after them too.
  await message.evaluate((element) => {
    const range = document.createRange()
    range.selectNodeContents(element)
    const chosen = window.getSelection()
    chosen?.removeAllRanges()
    chosen?.addRange(range)
  })
  await message.dispatchEvent("pointerup")
  await page.getByTestId("ai-selection-menu").getByRole("button", { name: "More details" }).click()

  await expect.poll(() => asked).toBe(`Explain in more detail:\n\n> ${selection}`)
  await expect.poll(async () => {
    const chats = await (await page.request.get(`${api}/quick-chats`, { headers })).json() as { id: string; title: string }[]
    return chats.find((chat) => chat.id === quickChatId)?.title
  }).toBe(selection)

  // Copy and read aloud under each message, as in the agent's chat.
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"])
  const answer = page.getByTestId("quick-chat-messages").locator("article").filter({ hasText: "An answer." })
  await answer.hover()
  await expect(answer.getByTestId("ai-message-listen")).toBeVisible()
  await answer.getByTestId("ai-message-copy").click()
  await expect(toast(page, "Answer copied")).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("An answer.")

  await page.request.delete(`${api}/quick-chats/${quickChatId ?? ""}`, { headers })
  await page.request.delete(`${api}/conversations/${conversationId}`, { headers })
})

test("a server-model quick chat can continue in the agent, its turns as the unsent draft", async ({ page }) => {
  await login(page)
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  const api = `${server.url}/api/v1/ai`
  const headers = { Authorization: `Bearer ${token ?? ""}` }
  // An answer without a provider, as in the More details scenario above.
  let quickChatId: string | null = null
  let answered: object | null = null
  await page.route(/\/api\/v1\/ai\/quick-chats\/[^/]+\/messages$/, async (route) => {
    const asked = (route.request().postDataJSON() as { text: string }).text
    quickChatId = route.request().url().split("/").at(-2) ?? null
    answered = {
      id: quickChatId, title: asked, model_key: null, updated_at: null,
      pinned: false, archived: false, project_id: null,
      messages: [
        { id: "u1", role: "user", content: asked, created_at: null },
        { id: "a1", role: "assistant", content: "An answer to carry over.", created_at: null },
      ],
    }
    await route.fulfill({ json: answered })
  })
  await page.route(/\/api\/v1\/ai\/quick-chats\/[^/?]+$/, async (route) => {
    const id = route.request().url().split("/").at(-1)
    if (route.request().method() === "GET" && answered !== null && id === quickChatId) {
      await route.fulfill({ json: answered })
    } else {
      await route.continue()
    }
  })

  await page.getByTestId("quick-chat-rail").click()
  // Always there, and disabled while there is nothing to hand over.
  await expect(page.getByTestId("quick-chat-to-agent")).toBeDisabled()
  await page.getByTestId("quick-chat-input").fill("A question worth the agent")
  await page.getByTestId("quick-chat-send").click()
  await expect(page.getByTestId("quick-chat-messages")).toContainText("An answer to carry over.")

  const handOff = page.getByTestId("quick-chat-to-agent")
  await expect(handOff).toBeEnabled()
  await handOff.click()

  await expect(page.getByTestId("ai-space")).toBeVisible()
  const composer = page.getByTestId("ai-message-input")
  await expect(composer).toBeVisible()
  await expect(composer).toHaveValue(/Continue this conversation with the agent/)
  await expect(composer).toHaveValue(/You: A question worth the agent/)
  await expect(composer).toHaveValue(/Assistant: An answer to carry over\./)

  await page.request.delete(`${api}/quick-chats/${quickChatId ?? ""}`, { headers })
})

test("a long chat title ends in an ellipsis rather than a letter cut through", async ({ page }) => {
  await login(page)
  const token = await page.evaluate(() => Object.entries(localStorage)
    .find(([key]) => key.endsWith("access_token"))?.[1])
  const server = await page.evaluate(() => JSON.parse(
    sessionStorage.getItem("dataplayer:active-server:v1") ?? "null"
  ) as { url: string })
  const api = `${server.url}/api/v1/ai`
  const headers = { Authorization: `Bearer ${token ?? ""}` }
  const id = (await (await page.request.post(`${api}/quick-chats`, { headers })).json()).id as string
  const title = "A title far longer than the history panel has room for, whatever its width, and longer still so that it cannot fit beside the archive button either"
  await page.request.patch(`${api}/quick-chats/${id}`, { headers, data: { title } })

  await page.getByTestId("quick-chat-rail").click()
  await page.getByTestId("quick-chat-history-toggle").click()
  const button = page.getByTestId(`quick-chat-history-open-${id}`)
  await expect(button).toBeVisible()
  // Whichever element holds the words is the one that must say it is cut:
  // an ellipsis on a box around it never reaches them.
  const holder = await button.evaluate((element, words) => {
    const found = [...element.querySelectorAll("*")].find((one) =>
      [...one.childNodes].some((node) => node.nodeType === Node.TEXT_NODE && node.textContent === words))
    if (!(found instanceof HTMLElement)) return null
    return { overflowing: found.scrollWidth > found.clientWidth, ellipsis: getComputedStyle(found).textOverflow }
  }, title)
  expect(holder).toEqual({ overflowing: true, ellipsis: "ellipsis" })

  await page.request.delete(`${api}/quick-chats/${id}`, { headers })
})
