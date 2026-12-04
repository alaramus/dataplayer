/**
 * Open a browser tab at the press and point it where `address` says once that
 * is known (D537).
 *
 * Two reasons for the order. A tab opened after an await is one a browser
 * takes for a pop-up and blocks; and the tab appearing is the sign that the
 * press was taken, where waiting for the answer first left the screen still.
 * `null` from `address` means there is nowhere to go: the tab closes again
 * and the caller says why. Returns whether the tab was pointed somewhere.
 */
export async function openTabAt(address: Promise<string | null>): Promise<boolean> {
  const tab = window.open("", "_blank")
  try {
    const target = await address
    if (target === null) {
      tab?.close()
      return false
    }
    if (tab === null) {
      window.open(target, "_blank", "noopener,noreferrer")
      return true
    }
    tab.opener = null
    tab.location.href = target
    return true
  } catch (cause) {
    tab?.close()
    throw cause
  }
}
