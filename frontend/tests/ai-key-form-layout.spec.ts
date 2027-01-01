import { expect, test } from "@playwright/test"

import { expectFieldActionAligned } from "./utils/layout"
import { login } from "./utils/login"

for (const theme of ["light", "dark"] as const) {
  test(`AI key form keeps its label, reveal action and footer in ${theme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme })
    await login(page)
    // Every provider reads as keyed, so the window shows its fullest footer
    // without a key being stored.
    await page.route("**/api/v1/ai/settings", async (route) => {
      if (route.request().method() !== "GET") return route.fallback()
      const response = await route.fetch()
      const json = await response.json() as { keys: { provider: string; set: boolean }[] }
      await route.fulfill({ response, json: { ...json, keys: json.keys.map((key) => ({ ...key, set: true })) } })
    })
    await page.route("**/api/v1/ai/keys/*/check", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        json: { ok: false, message: "This key was refused" },
      })
    })
    await page.getByTestId("space-ai").click()
    await page.getByTestId("ai-open-settings").click()
    await page.getByTestId("ai-model").click()
    await page.getByRole("listbox")
      .getByRole("button", { name: "Manage Anthropic API key" }).click()
    const content = page.getByTestId("ai-key-dialog")
    const frame = page.getByRole("dialog").filter({ has: content })
    // The provider is named once, by the title, rather than on a line of its own.
    // Anthropic is also reached through an AWS account (D509), so the title
    // offers a way in rather than naming the key.
    const subtitle = await content.locator(".window-dialog__subtitle").textContent()
    const provider = /every (.+) model/.exec(subtitle ?? "")?.[1]
    expect(provider, "the subtitle names the provider").toBeTruthy()
    await expect(frame).toHaveAccessibleName(`Sign in to ${provider ?? ""}`)
    await expect(content.getByText(provider ?? "", { exact: true })).toHaveCount(0)
    const keyPage = page.getByTestId("ai-key-page")
    await expect(keyPage).toHaveAttribute("href", "https://console.anthropic.com/settings/keys")
    await expect(keyPage).toHaveAttribute("target", "_blank")
    await expect(keyPage).toHaveAccessibleName("console.anthropic.com")

    const key = page.getByTestId("ai-provider-key")
    await expect(key).toHaveAccessibleName("API key")
    await expect(key).toHaveAttribute("type", "password")
    await expect(key).toHaveAttribute("autocomplete", "new-password")
    await expect(key).toHaveAttribute("placeholder", "A key is already set")
    // The way-in switch above the field names its first choice "API key" too.
    const keyLabel = frame.getByText("API key", { exact: true })
      .and(frame.locator(":not([role=radiogroup] *)"))
    const label = await keyLabel.boundingBox()
    const field = await key.boundingBox()
    if (!label || !field) throw new Error("Missing key field or label")
    expect(label.x + label.width).toBeLessThan(field.x)
    expect(field.height).toBeLessThanOrEqual(36)

    const reveal = frame.getByRole("button", { name: "Show key", exact: true })
    await expectFieldActionAligned(key, reveal)
    const before = await frame.boundingBox()
    await reveal.click()
    await expect(key).toHaveAttribute("type", "text")
    await expect(frame.getByRole("button", { name: "Hide key", exact: true })).toBeVisible()
    expect(await frame.boundingBox()).toEqual(before)

    await expect(page.getByTestId("ai-key-save")).toBeDisabled()
    await key.fill("example-key")
    await expect(page.getByTestId("ai-key-save")).toBeEnabled()
    for (const name of ["Clear", "Check", "Close", "Save"]) {
      await expect(frame.getByRole("button", { name, exact: true })).toBeVisible()
    }

    // The check's answer stands in the form, and the window is stable under
    // the answer, under editing it away and under the other way in (an AWS
    // account, whose fields arrive after the window opens).
    await frame.getByRole("button", { name: "Check", exact: true }).click()
    await expect(page.getByTestId("ai-key-check-result")).toContainText("This key was refused")
    expect(await frame.boundingBox()).toEqual(before)
    await key.fill("another-key")
    await expect(page.getByTestId("ai-key-check-result")).toHaveCount(0)
    await page.getByTestId("ai-key-way").getByText("AWS account (Bedrock)", { exact: true }).click()
    await expect(page.getByTestId("ai-key-location")).toBeVisible()
    expect(await frame.boundingBox()).toEqual(before)
    await page.getByTestId("ai-key-way").getByText("API key", { exact: true }).click()
    await expect(key).toBeVisible()
    expect(await frame.boundingBox()).toEqual(before)

    const body = content.locator(".window-dialog__content")
    expect(await body.evaluate((el) => el.scrollHeight <= el.clientHeight)).toBe(true)
    await frame.screenshot({ path: `test-results/ai-key-form-${theme}.png` })

    await page.setViewportSize({ width: 390, height: 600 })
    await expect.poll(async () => {
      const narrowLabel = await keyLabel.boundingBox()
      const narrowField = await key.boundingBox()
      return narrowLabel && narrowField ? narrowField.y - narrowLabel.y - narrowLabel.height : -1
    }).toBeGreaterThanOrEqual(0)
    await expectFieldActionAligned(key, frame.getByRole("button", { name: "Hide key", exact: true }))
    await expect.poll(() => content.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true)
    await expect(page.getByTestId("ai-key-save")).toBeInViewport()
    await frame.screenshot({ path: `test-results/ai-key-form-${theme}-narrow.png` })
    await frame.getByRole("button", { name: "Close", exact: true }).click()
    await expect(content).toHaveCount(0)
  })
}
