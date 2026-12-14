import { SETTING_PARTS } from "@/features/admin/settings"
import { t } from "@/shared/i18n"
import type { PageSection } from "@/shared/ui"
import { appIcons } from "@/shared/ui/icons"

/** What Administration offers, in order; the page maps each id onto its body.
    Words are getters, read in the language current when they are shown. */
export const ADMIN_SECTIONS = [
  {
    id: "users",
    get title() { return t("admin.sections.users") },
    get summary() { return t("admin.sections.users_summary") },
    icon: appIcons.group,
  },
  {
    id: "settings",
    get title() { return t("admin.sections.settings") },
    get summary() { return t("admin.sections.settings_summary") },
    icon: appIcons.settings,
    // A screen per group: forty settings on one page were too many to read.
    get children() {
      return SETTING_PARTS.map((id) => ({ id, title: t(`admin.settings.groups.${id}`) }))
    },
  },
  {
    // Beside the settings rather than inside them (D553): what a section of
    // its own is for is found at a glance, where a screen among forty
    // settings was not.
    id: "update",
    get title() { return t("admin.sections.update") },
    get summary() { return t("admin.sections.update_summary") },
    icon: appIcons.refresh,
  },
] as const satisfies readonly [PageSection, ...PageSection[]]

export type AdminSectionId = (typeof ADMIN_SECTIONS)[number]["id"]
