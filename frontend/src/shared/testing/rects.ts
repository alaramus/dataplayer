/**
 * Places for the drawn headings and rows of a grid under jsdom, which lays
 * nothing out: columns span 100 units across in DOM order, rows 20 down.
 *
 * A drag is aimed by where the pointer is against these places, so a test
 * that drags has to give the headings and rows some. Returns the restore.
 */
export function stubDrawnRects(root: ParentNode): () => void {
  const original = HTMLElement.prototype.getBoundingClientRect
  const columns = [...root.querySelectorAll<HTMLElement>('th[data-testid^="grid-column-"]')]
  const rows = [...root.querySelectorAll<HTMLElement>('tr[data-testid^="grid-row-"]')]

  const rect = (x: number, y: number, width: number, height: number): DOMRect =>
    ({
      x,
      y,
      width,
      height,
      left: x,
      top: y,
      right: x + width,
      bottom: y + height,
      toJSON: () => ({}),
    }) as unknown as DOMRect

  HTMLElement.prototype.getBoundingClientRect = function (this: HTMLElement): DOMRect {
    const column = columns.indexOf(this)
    if (column >= 0) return rect(column * 100, 0, 100, 20)
    const row = rows.indexOf(this)
    if (row >= 0) return rect(0, row * 20, 100, 20)
    return original.call(this)
  }
  return () => {
    HTMLElement.prototype.getBoundingClientRect = original
  }
}

/** One pointer event at a place, for the window a drag is listened on. */
export function pointerAt(type: string, clientX: number, clientY: number): PointerEvent {
  return new PointerEvent(type, {
    bubbles: true,
    cancelable: true,
    button: 0,
    clientX,
    clientY,
  })
}
