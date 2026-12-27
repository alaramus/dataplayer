/**
 * One entry of a page made of sections, Administration and Preferences: what
 * the list beside the body offers. Nothing here knows what a section shows;
 * the page maps an id onto a component.
 */
export interface PageSection {
  /** The last part of the address: `/preferences/connections`. */
  id: string
  title: string
  /** What it is for, under the title at the head of the body it opens. */
  summary: string
  icon: string
  /**
   * Parts of a section too long for one screen, listed under it while it is
   * open: `/admin/settings/mail`. A section without them is one screen.
   */
  children?: readonly PageSectionPart[]
}

export interface PageSectionPart {
  /** The part of the address after the section's own. */
  id: string
  title: string
  /** What it is for, under its title at the head of the body; a part
      without one shows its title alone there. */
  summary?: string
}

/**
 * The section an address names, or the first one when it names none of them.
 *
 * Never null: an address that names nothing is a person who typed the page's
 * own address, and the answer to that is the first section rather than an
 * empty screen.
 */
export function sectionOf<L extends readonly [PageSection, ...PageSection[]]>(
  sections: L,
  id: string | undefined
): L[number] {
  return sections.find((section) => section.id === id) ?? sections[0]
}

/**
 * The part of a section an address names, the first when it names none of
 * them, and undefined for a section that has no parts.
 */
export function partOf(section: PageSection, id: string | undefined): string | undefined {
  const parts = section.children
  if (parts === undefined || parts.length === 0) return undefined
  return (parts.find((part) => part.id === id) ?? parts[0])?.id
}
