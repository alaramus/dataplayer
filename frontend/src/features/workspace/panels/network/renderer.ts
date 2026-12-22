type Node = {
  x: number
  y: number
  z: number
  phase: number
  color: number
}
type Edge = { from: number; to: number; bend: number; phase: number; speed: number }
type ScreenNode = { x: number; y: number; depth: number; scale: number }
type Curve = { start: ScreenNode; end: ScreenNode; cx: number; cy: number }

function makeNetwork(): { nodes: Node[]; edges: Edge[] } {
  let seed = 0x51a7cafe
  const random = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return seed / 0x100000000
  }
  const nodes: Node[] = Array.from({ length: 110 }, () => {
    const x = random() * 2 - 1
    const z = random() * 1.2 - 0.6
    return {
      x,
      y: (random() * 2 - 1) * 0.65 + Math.sin(x * 4 + z * 3) * 0.14,
      z,
      phase: random() * Math.PI * 2,
      color: random() < 0.76 ? 0 : 1,
    }
  })
  const edges: Edge[] = []
  const connected = new Set<string>()
  function add(from: number, to: number): void {
    const key = from < to ? `${from}:${to}` : `${to}:${from}`
    if (connected.has(key)) return
    connected.add(key)
    edges.push({ from, to, bend: random() * 2 - 1, phase: random(), speed: 0.08 + random() * 0.13 })
  }
  function distance(a: Node, b: Node): number {
    return (a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2
  }
  nodes.forEach((node, index) => {
    const nearest = nodes
      .map((other, i) => ({ i, distance: distance(node, other) }))
      .filter(other => other.i !== index)
      .sort((a, b) => a.distance - b.distance)
    for (const other of nearest.slice(0, 3)) add(index, other.i)
  })
  return { nodes, edges }
}

function pointOnCurve(curve: Curve, t: number): { x: number; y: number } {
  const a = 1 - t
  return {
    x: a * a * curve.start.x + 2 * a * t * curve.cx + t * t * curve.end.x,
    y: a * a * curve.start.y + 2 * a * t * curve.cy + t * t * curve.end.y,
  }
}

export function attachNetwork(canvas: HTMLCanvasElement): () => void {
  const context = canvas.getContext("2d")
  const glow = document.createElement("canvas")
  const ink = glow.getContext("2d")
  if (!context || !ink) return () => {}

  const { nodes, edges } = makeNetwork()
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)")
  const screen: ScreenNode[] = []
  const colors: string[] = []
  let textColor = ""
  let font = "monospace"
  let width = 0
  let height = 0
  let ratio = 1
  let frame = 0
  let last = -Infinity
  let started: number | undefined
  let visible = true
  let disposed = false

  function prepareGlow(): void {
    if (!ink) return
    const style = getComputedStyle(canvas)
    colors[0] = style.color
    colors[1] = style.getPropertyValue("--dp-chart-2").trim() || style.color
    textColor = style.getPropertyValue("--dp-text").trim() || style.color
    font = style.fontFamily
    glow.width = Math.ceil(64 * colors.length * ratio)
    glow.height = Math.ceil(64 * ratio)
    ink.setTransform(ratio, 0, 0, ratio, 0, 0)
    colors.forEach((color, index) => {
      const x = index * 64 + 32
      const gradient = ink.createRadialGradient(x, 32, 0, x, 32, 30)
      gradient.addColorStop(0, color)
      gradient.addColorStop(0.12, color)
      gradient.addColorStop(0.25, `color-mix(in srgb, ${color} 50%, transparent)`)
      gradient.addColorStop(1, "transparent")
      ink.fillStyle = gradient
      ink.fillRect(index * 64, 0, 64, 64)
    })
  }

  function draw(time: number): void {
    if (!context || !width || !height) return
    context.clearRect(0, 0, width, height)
    const scale = Math.min(width / 2.5, height / 1.8)
    const yaw = Math.sin(time * 0.22) * 0.22
    const pitch = Math.cos(time * 0.18) * 0.12
    const cosY = Math.cos(yaw), sinY = Math.sin(yaw)
    const cosX = Math.cos(pitch), sinX = Math.sin(pitch)
    screen.length = 0
    for (const node of nodes) {
      const x = node.x + Math.sin(time * 0.55 + node.phase) * 0.025
      const y = node.y + Math.cos(time * 0.48 + node.phase) * 0.035
      const z = node.z + Math.sin(time * 0.4 + node.phase) * 0.025
      const rx = x * cosY + z * sinY
      const rz = -x * sinY + z * cosY
      const ry = y * cosX - rz * sinX
      const depth = y * sinX + rz * cosX
      const perspective = 4 / (4 - depth)
      screen.push({
        x: width / 2 + rx * scale * perspective,
        y: height / 2 + ry * scale * perspective,
        depth,
        scale: perspective,
      })
    }
    const curves: Curve[] = []
    for (const edge of edges) {
      const start = screen[edge.from]!
      const end = screen[edge.to]!
      const dx = end.x - start.x, dy = end.y - start.y
      const curve = {
        start, end,
        cx: (start.x + end.x) / 2 - dy * edge.bend * 0.15,
        cy: (start.y + end.y) / 2 + dx * edge.bend * 0.15,
      }
      curves.push(curve)
      const depth = Math.max(0, Math.min(1, ((start.depth + end.depth) / 2 + 0.7) / 1.4))
      context.globalAlpha = 0.12 + depth * 0.32
      context.strokeStyle = colors[nodes[edge.from]!.color]!
      context.lineWidth = 0.7 + depth * 0.5
      context.beginPath()
      context.moveTo(start.x, start.y)
      context.quadraticCurveTo(curve.cx, curve.cy, end.x, end.y)
      context.stroke()
    }
    edges.forEach((edge, index) => {
      if (index % 3 !== 0) return
      const curve = curves[index]!
      const t = (time * edge.speed + edge.phase) % 1
      const head = pointOnCurve(curve, t)
      const tail = pointOnCurve(curve, Math.max(0, t - 0.16))
      const mid = pointOnCurve(curve, Math.max(0, t - 0.07))
      context.globalAlpha = Math.min(0.95, t * 12, (1 - t) * 12)
      context.strokeStyle = colors[1]!
      context.lineWidth = 1.7
      context.beginPath()
      context.moveTo(tail.x, tail.y)
      context.quadraticCurveTo(mid.x, mid.y, head.x, head.y)
      context.stroke()
      context.fillStyle = textColor
      context.beginPath()
      context.arc(head.x, head.y, 2, 0, Math.PI * 2)
      context.fill()
    })
    screen.forEach((point, index) => {
      const node = nodes[index]!
      const depth = Math.max(0, Math.min(1, (point.depth + 0.7) / 1.4))
      const pulse = 0.9 + Math.sin(time * 1.5 + node.phase) * 0.1
      const size = (12 + depth * 15) * point.scale * pulse
      context.globalAlpha = 0.4 + depth * 0.55
      context.drawImage(glow, node.color * 64 * ratio, 0, 64 * ratio, 64 * ratio,
        point.x - size / 2, point.y - size / 2, size, size)
      if (index % 9 === 0) {
        context.globalAlpha = 0.45 + depth * 0.35
        context.fillStyle = textColor
        context.font = `10px ${font}`
        context.fillText(String(index + 1).padStart(3, "0"), point.x + size / 3, point.y - size / 4)
      }
    })
    context.globalAlpha = 1
  }

  function tick(now: number): void {
    frame = 0
    if (disposed || !visible || document.hidden) return
    started ??= now
    if (now - last >= 1000 / 24) {
      draw((now - started) / 1000)
      last = now
    }
    frame = requestAnimationFrame(tick)
  }

  function resume(): void {
    cancelAnimationFrame(frame)
    frame = 0
    last = -Infinity
    if (disposed || !visible || document.hidden) return
    if (motion.matches) draw(0)
    else frame = requestAnimationFrame(tick)
  }

  function resize(): void {
    if (!context) return
    width = canvas.clientWidth
    height = canvas.clientHeight
    ratio = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(width * ratio)
    canvas.height = Math.round(height * ratio)
    context.setTransform(ratio, 0, 0, ratio, 0, 0)
    prepareGlow()
    resume()
  }

  const size = new ResizeObserver(resize)
  const visibility = new IntersectionObserver(([entry]) => {
    visible = entry?.isIntersecting ?? false
    resume()
  })
  const theme = new MutationObserver(resize)
  size.observe(canvas)
  visibility.observe(canvas)
  theme.observe(document.body, { attributes: true, attributeFilter: ["class", "style"] })
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style"] })
  document.addEventListener("visibilitychange", resume)
  motion.addEventListener("change", resume)
  resize()

  return () => {
    disposed = true
    cancelAnimationFrame(frame)
    size.disconnect()
    visibility.disconnect()
    theme.disconnect()
    document.removeEventListener("visibilitychange", resume)
    motion.removeEventListener("change", resume)
    glow.width = glow.height = 0
  }
}
