import { expect, test } from "@playwright/test"

import { login } from "./utils/login"
import { openAdmin } from "./utils/people"
import { chooseTheme } from "./utils/theme"

test("scrollbars share the AppScrollArea thumb and transparent track in both themes", async ({ page }) => {
  await login(page)
  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    await page.getByTestId("space-ai").click()
    await page.getByTestId("ai-new-chat").click()
    await expect(page.getByTestId("ai-messages")).toBeVisible()

    const tokenColor = await page.evaluate(() => {
      const probe = document.createElement("div")
      probe.style.background = "var(--dp-scrollbar-thumb)"
      document.body.append(probe)
      const color = getComputedStyle(probe).backgroundColor
      probe.remove()
      return color
    })
    const scrollbarSize = await page.locator("body").evaluate((element) =>
      getComputedStyle(element).getPropertyValue("--dp-scrollbar-size").trim()
    )

    for (const scroller of [page.getByTestId("ai-history"), page.getByTestId("ai-messages")]) {
      const styles = await scroller.evaluate((element) => ({
        scrollbarWidth: getComputedStyle(element, "::-webkit-scrollbar").width,
        trackColor: getComputedStyle(element, "::-webkit-scrollbar-track").backgroundColor,
        cornerColor: getComputedStyle(element, "::-webkit-scrollbar-corner").backgroundColor,
        thumbColor: getComputedStyle(element, "::-webkit-scrollbar-thumb").backgroundColor,
      }))
      expect(styles.scrollbarWidth).toBe(scrollbarSize)
      expect(styles.trackColor).toMatch(/rgba\(0, 0, 0, 0\)|transparent/)
      expect(styles.cornerColor).toMatch(/rgba\(0, 0, 0, 0\)|transparent/)
      expect(styles.thumbColor).toBe(tokenColor)
    }
  }
})

test("the head of a card in any space is written as the head of a column in Data, in both themes", async ({ page }) => {
  await login(page)
  const colourOf = (locator: ReturnType<typeof page.getByTestId>) =>
    locator.first().evaluate((element) => getComputedStyle(element).color)
  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    await page.getByTestId("space-data").click()
    // The connections column's head is the workspace's strip there.
    const column = await colourOf(page.getByTestId("connectors-head"))

    await page.getByTestId("space-pipelines").click()
    expect(await colourOf(page.getByTestId("connectors-head"))).toBe(column)
    await page.getByTestId("space-ai").click()
    expect(await colourOf(page.getByTestId("ai-rail").getByText("Chats", { exact: true }))).toBe(column)
    expect(await colourOf(page.getByTestId("ai-new-chat"))).toBe(column)
    await page.getByTestId("space-dashboards").click()
    await expect(page.getByTestId("dashboards-rail").or(page.getByTestId("store-setup"))).toBeVisible()
    if (await page.getByTestId("dashboards-rail").isVisible()) {
      expect(await colourOf(page.getByTestId("dashboard-new"))).toBe(column)
    }
  }
})

test("the buttons at the head and the foot of the screen are drawn as the rails' are, in both themes", async ({ page }) => {
  await login(page)
  const colourOf = (testId: string) =>
    page.getByTestId(testId).evaluate((element) => getComputedStyle(element).color)
  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    await page.getByTestId("space-data").click()
    const rail = await colourOf("command-terminals")
    for (const button of ["app-toggle-first-panel", "fullscreen-toggle", "user-menu", "server-switcher", "activity-indicator"]) {
      expect(await colourOf(button), button).toBe(rail)
    }
  }
})

test("administration and preferences keep the workspace fill shell and footer height", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await login(page)

  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    const footer = page.getByTestId("app-footer")
    const workspaceHeight = (await footer.boundingBox())!.height
    const railWidth = (await page.getByTestId("tool-rail-left-top").boundingBox())!.width

    await openAdmin(page)
    for (const route of ["admin", "preferences"] as const) {
      const content = page.getByTestId("app-page")
      const surface = page.getByTestId(`${route}-page-surface`)
      const header = page.getByTestId("app-header")
      const body = await content.boundingBox()
      const surfaceBox = await surface.boundingBox()
      const top = await header.boundingBox()
      const bottom = await footer.boundingBox()
      expect(body).not.toBeNull()
      expect(surfaceBox).not.toBeNull()
      expect(top).not.toBeNull()
      expect(bottom).not.toBeNull()
      expect(Math.abs(body!.x)).toBeLessThan(1)
      expect(Math.abs(body!.width - 1280)).toBeLessThan(1)
      expect(Math.abs(surfaceBox!.x - body!.x - railWidth)).toBeLessThan(1)
      expect(Math.abs(surfaceBox!.width - body!.width + 2 * railWidth)).toBeLessThan(1)
      expect(Math.abs(surfaceBox!.height - body!.height)).toBeLessThan(1)
      expect(Math.abs(body!.y - top!.y - top!.height)).toBeLessThan(1)
      expect(Math.abs(body!.y + body!.height - bottom!.y)).toBeLessThan(1)
      expect(Math.abs(bottom!.height - workspaceHeight)).toBeLessThanOrEqual(1)
      await expect(content).toHaveCSS("border-top-width", "0px")
      await expect(content).toHaveCSS("border-top-left-radius", "0px")
      await expect(surface).toHaveCSS("border-top-width", "1px")
      await expect(surface).toHaveCSS("border-top-left-radius", "8px")
      expect(await surface.evaluate((node) => getComputedStyle(node).backgroundColor)).toBe(
        await surface.evaluate((node) => {
          const probe = document.createElement("div")
          probe.style.background = "var(--dp-surface)"
          node.append(probe)
          const color = getComputedStyle(probe).backgroundColor
          probe.remove()
          return color
        })
      )

      if (route === "admin") {
        await page.getByTestId("new-user").click()
        await expect(page.getByRole("dialog", { name: "New user" })).toBeVisible()
        expect(Math.abs((await footer.boundingBox())!.height - workspaceHeight)).toBeLessThanOrEqual(1)
        await page.getByTestId("user-cancel").click()
        expect(Math.abs((await footer.boundingBox())!.height - workspaceHeight)).toBeLessThanOrEqual(1)
        await page.getByTestId("user-menu").click()
        await page.getByTestId("menu-item-preferences").click()
        await page.waitForURL("/preferences")
      }
    }
    await page.getByTestId("back-to-workspace").click()
    await page.waitForURL("/")
  }
})

test("the workspace meets the shell without an enclosing frame or inset", async ({ page }) => {
  await login(page)
  const content = page.getByTestId("app-page")
  const header = page.getByTestId("app-header")
  const footer = page.getByTestId("app-footer")

  for (const width of [1280, 768]) {
    await page.setViewportSize({ width, height: 800 })
    for (const theme of ["light", "dark"] as const) {
      await chooseTheme(page, theme)
      const chrome = await header.evaluate((node) => getComputedStyle(node).backgroundColor)
      await expect(footer).toHaveCSS("background-color", chrome)
      await expect(content).toHaveCSS("border-top-width", "0px")
      await expect(content).toHaveCSS("border-top-left-radius", "0px")
      await expect(content).toHaveCSS("background-color", chrome)

      // The filling page goes edge to edge: the side rails stand flush
      // against the window, and the sections take everything between them.
      await expect.poll(async () => {
        const bodyBox = await content.boundingBox()
        const headerBox = await header.boundingBox()
        const footerBox = await footer.boundingBox()
        const workspaceBox = await page.getByTestId("workspace").boundingBox()
        const rails: Record<string, { x: number; y: number; width: number; height: number } | null> = {}
        for (const zone of ["left-top", "left-bottom", "right-top", "right-bottom"]) {
          rails[zone] = await page.getByTestId(`tool-rail-${zone}`).boundingBox()
        }
        const leftTop = rails["left-top"]
        const leftBottom = rails["left-bottom"]
        const rightTop = rails["right-top"]
        const rightBottom = rails["right-bottom"]
        if (!bodyBox || !headerBox || !footerBox || !workspaceBox
          || !leftTop || !leftBottom || !rightTop || !rightBottom) return false
        const leftEdge = Math.max(leftTop.x + leftTop.width, leftBottom.x + leftBottom.width)
        const rightEdge = Math.min(rightTop.x, rightBottom.x)
        return Math.abs(bodyBox.x) < 1
          && Math.abs(bodyBox.width - width) < 1
          && Math.abs(workspaceBox.x - leftEdge) < 1
          && Math.abs(workspaceBox.x + workspaceBox.width - rightEdge) < 1
          && Math.abs(workspaceBox.y - bodyBox.y) < 1
          && Math.abs(workspaceBox.height - bodyBox.height) < 1
          && Math.abs(bodyBox.y - headerBox.y - headerBox.height) < 1
          && Math.abs(bodyBox.y + bodyBox.height - footerBox.y) < 1
          && Math.abs(leftTop.height - leftBottom.height) < 2
          && Math.abs(rightTop.height - rightBottom.height) < 2
      }).toBe(true)

      // The four tool rails flank the sections: two equal halves a side,
      // transparent, the chrome showing through.
      for (const zone of ["left-top", "left-bottom", "right-top", "right-bottom"]) {
        const rail = page.getByTestId(`tool-rail-${zone}`)
        await expect(rail).toBeVisible()
        await expect(rail).toHaveCSS("background-color", "rgba(0, 0, 0, 0)")
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    }
  }
})

test("the space you are in is the one of its row that stands out, in both themes", async ({ page }) => {
  // It was drawn as a secondary button, a grey that in the dark theme is
  // dimmer than the quiet ones beside it: the space you were in stood out least.
  await login(page)
  const spaces = ["data", "dashboards", "ai", "pipelines"] as const
  const ground = (id: string) =>
    page.getByTestId(`space-${id}`).evaluate((element) => getComputedStyle(element).backgroundColor)
  const unfilled = /rgba\(0, 0, 0, 0\)|transparent/

  for (const theme of ["light", "dark"] as const) {
    await chooseTheme(page, theme)
    for (const here of ["dashboards", "data"] as const) {
      await page.getByTestId(`space-${here}`).click()
      await expect(page.getByTestId(`space-${here}`)).toHaveAttribute("aria-pressed", "true")
      expect(await ground(here), `${here} in ${theme}`).not.toMatch(unfilled)
      for (const other of spaces.filter((space) => space !== here)) {
        expect(await ground(other), `${other} beside ${here} in ${theme}`).toMatch(unfilled)
      }
    }
    await page.screenshot({ path: `test-results/space-switch-${theme}.png` })
  }
})

// A control's icon is the medium size of D185: 20px in a 32px button.
test("rail and footer icons fill their existing button slots", async ({ page }) => {
  await login(page)

  for (const zone of ["left-top", "left-bottom", "right-top"]) {
    const rail = page.getByTestId(`tool-rail-${zone}`)
    expect((await rail.boundingBox())!.width).toBe(36)
    await expect(rail.locator(".q-btn .q-icon").first()).toHaveCSS("font-size", "20px")
  }

  for (const id of ["server-switcher", "activity-indicator"]) {
    const button = page.getByTestId(id)
    await expect(button.locator(".q-icon")).toHaveCSS("font-size", "20px")
    expect((await button.boundingBox())!.height).toBe(32)
  }
})

test("a tooltip over the bar at the foot of the screen draws no scrollbar at a zoom that is not a whole number", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await login(page)
  // Measured on 2026-09-14: at 110 % to 133 % Quasar capped the tooltip of
  // Data at 43 px over 42 px of text, and a scrollbar showed.
  for (const zoom of [1.1, 1.25]) {
    await page.evaluate((value) => { document.documentElement.style.zoom = String(value) }, zoom)
    await page.mouse.move(600, 300)
    await page.getByTestId("space-data").hover()
    const tip = page.locator(".app-tooltip")
    await expect(tip).toContainText("Connections, catalogs")
    await expect(tip).toHaveCSS("font-size", "12px")
    await expect(tip).toHaveCSS("border-top-style", "solid")
    await expect(tip).toHaveCSS("overflow-y", "hidden")
    // The position engine caps a flipped tooltip at its measured integer
    // height, which at a fractional zoom stands a pixel short of the text and
    // cut the descenders off. The tooltip must fit its own text.
    expect(await tip.evaluate((el) => el.scrollHeight - el.clientHeight)).toBe(0)
    // And at the rounded measured width it wrapped one-liners ("The server's"
    // / "log"). The kit's own cap must stand, not the engine's pixel value.
    expect(await tip.evaluate((el) => getComputedStyle(el).maxWidth)).toBe("240px")
    await page.mouse.move(600, 300)
    await expect(tip).toBeHidden()
  }
})

test("the user menu tooltip says who it belongs to: name, email and role", async ({ page }) => {
  await login(page)
  await page.route("**/api/v1/users/me", (route) =>
    route.fulfill({
      json: {
        id: "0a1b2c3d-0000-0000-0000-000000000001",
        email: "ada@example.com",
        full_name: "Ada Lovelace",
        is_active: true,
        is_admin: true,
        is_superuser: true,
      },
    })
  )
  await page.reload()
  await expect(page.getByTestId("user-menu")).toBeVisible()
  await page.getByTestId("user-menu").hover()
  const tip = page.getByTestId("user-menu-tooltip")
  await expect(tip).toContainText("Ada Lovelace")
  await expect(tip).toContainText("ada@example.com")
  await expect(tip).toContainText("Administrator")
})
