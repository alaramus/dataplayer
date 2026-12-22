interface RowActionsGeometry {
  cellLeft: number
  cellWidth: number
  numberLeft: number
  numberWidth: number
  y: number
  width: number
  height: number
  viewportHeight: number
}

export function rowActionsPosition({
  cellLeft,
  cellWidth,
  numberLeft,
  numberWidth,
  y,
  width,
  height,
  viewportHeight,
}: RowActionsGeometry) {
  const right = Math.min(cellLeft + cellWidth * 0.15 - 6, numberLeft - 6)
  const side = right - width >= 4 ? "left" : "right"
  const left = side === "left" ? right - width : numberLeft + numberWidth + 6
  const top = Math.max(4, Math.min(y - height / 2, viewportHeight - height - 4))
  const pointerY = Math.max(8, Math.min(height - 8, y - top))
  return { side, left, top, pointerY }
}
