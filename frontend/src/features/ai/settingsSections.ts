import { t } from "@/shared/i18n"
import type { PageSectionPart } from "@/shared/ui"

/**
 * The parts of the AI agent section in Preferences, in order; AiSettings
 * maps each id onto its body (D141). Words are getters, read in the
 * language current when they are shown, at the head of the body each part
 * opens. The reading voice is not one of them: Preferences' General
 * section already offers it.
 */
export const AI_SETTINGS_PARTS = [
  {
    id: "models",
    get title() { return t("ai.settings.models") },
    get summary() { return t("ai.settings.models_summary") },
  },
  {
    id: "confirmations",
    get title() { return t("ai.settings.confirmations") },
    get summary() { return t("ai.settings.confirmations_summary") },
  },
  {
    id: "mcp-access",
    get title() { return t("preferences.sections.mcp") },
    get summary() { return t("preferences.sections.mcp_summary") },
  },
  {
    id: "mcp-servers",
    get title() { return t("ai.mcp_servers.title") },
    get summary() { return t("ai.settings.mcp_summary") },
  },
  {
    id: "archive",
    get title() { return t("ai.settings.archive") },
    get summary() { return t("ai.settings.archive_empty") },
  },
] as const satisfies readonly [PageSectionPart, ...PageSectionPart[]]

export type AiSettingsPartId = (typeof AI_SETTINGS_PARTS)[number]["id"]
