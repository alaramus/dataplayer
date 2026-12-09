/**
 * What a date-and-time field writes, and what its picker is fed.
 *
 * `instant` and `clock` are the UTC spellings schema forms use
 * (`2026-01-15T00:00:00Z`, `03:00`): the picker is fed the text as it stands.
 *
 * `date`, `time` and `timestamp` edit a moment in the spelling it arrived
 * in — a date alone (`2026-01-15`), a time with its seconds and zone
 * (`03:00:00+03:00`), a timestamp with a space or a `T`, an offset or a
 * fraction. Quasar's pickers only speak one mask each, so the value is
 * normalised for them and a pick is written back around the parts they
 * cannot express: the separator, the presence of seconds, and everything
 * after them stays exactly as written. Turning a naive timestamp into a
 * UTC one — or a date into a moment — because a day was picked would
 * save a different value than the one on screen.
 */
export type DateTimeInputMode = "instant" | "clock" | "date" | "time" | "timestamp"

interface TimeParts {
  hour: string
  minute: string
  second: string | undefined
  suffix: string
}

interface TimestampParts extends TimeParts {
  day: string
  separator: string
}

const TIME = /^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(.*)$/
const TIMESTAMP = /^(\d{4}-\d{2}-\d{2})([T ])(\d{2}):(\d{2})(?::(\d{2}))?(.*)$/

function timeParts(value: string): TimeParts | null {
  const found = TIME.exec(value)
  if (found === null) return null
  return { hour: found[1]!, minute: found[2]!, second: found[3], suffix: found[4]! }
}

function timestampParts(value: string): TimestampParts | null {
  const found = TIMESTAMP.exec(value)
  if (found === null) return null
  return {
    day: found[1]!,
    separator: found[2]!,
    hour: found[3]!,
    minute: found[4]!,
    second: found[5],
    suffix: found[6]!,
  }
}

function clockText(parts: TimeParts, written: TimeParts | null): string {
  // Seconds the value arrived without stay absent, unless a pick chose
  // some; a value with none to begin with (empty, half-typed) is written
  // whole, as the picker's own mask spells it.
  const seconds =
    written === null ||
    written.second !== undefined ||
    (parts.second !== undefined && parts.second !== "00")
      ? `:${parts.second ?? "00"}`
      : ""
  return `${parts.hour}:${parts.minute}${seconds}${written?.suffix ?? ""}`
}

/** The text the picker reads: the value itself, normalised where its mask needs it. */
export function pickerValue(mode: DateTimeInputMode, value: string): string {
  if (mode === "time") {
    const parts = timeParts(value)
    return parts === null ? value : `${parts.hour}:${parts.minute}:${parts.second ?? "00"}`
  }
  if (mode === "timestamp") {
    const parts = timestampParts(value)
    return parts === null
      ? value
      : `${parts.day}T${parts.hour}:${parts.minute}:${parts.second ?? "00"}`
  }
  return value
}

/** What a pick writes back: the picked parts, in the current value's spelling. */
export function pickedValue(mode: DateTimeInputMode, current: string, picked: string): string {
  if (mode === "time") {
    const parts = timeParts(picked)
    return parts === null ? picked : clockText(parts, timeParts(current))
  }
  if (mode === "timestamp") {
    const parts = timestampParts(picked)
    if (parts === null) return picked
    const written = timestampParts(current)
    const separator = written?.separator ?? "T"
    return `${parts.day}${separator}${clockText(parts, written)}`
  }
  return picked
}
