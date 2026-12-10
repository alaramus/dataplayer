import type { UserPublic } from "@/client"
import { t } from "@/shared/i18n"

/**
 * Who the user menu belongs to, as plain functions so the name and the role
 * are tested without mounting the layout. The role reads the administrator
 * first and then the superuser, as the accounts table does: the
 * administrator is a superuser too, and says which of the two they are.
 */
export function displayNameOf(user: UserPublic | undefined): string | undefined {
  const name = user?.full_name?.trim()
  return name ? name : undefined
}

export function roleWordOf(user: UserPublic): string {
  if (user.is_admin === true) return t("kit.layout.role_administrator")
  if (user.is_superuser === true) return t("kit.layout.role_superuser")
  return t("kit.layout.role_user")
}
