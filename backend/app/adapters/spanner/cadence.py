"""How often a backup schedule runs, said as a person says it and as Spanner's crontab (D542).

The form asks "every day at 03:00" and Spanner takes `0 3 * * *`; both
directions are here, so the form to change a schedule opens on the words it
was made with and the view says them. A crontab none of these words covers is
kept as the crontab it is.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.core.translation import N_, say

Repeat = Literal["daily", "twice_daily", "weekly", "monthly", "crontab"]
REPEATS: dict[Repeat, str] = {
    "daily": N_("Every day"),
    "twice_daily": N_("Twice a day, twelve hours apart"),
    "weekly": N_("Once a week"),
    "monthly": N_("Once a month"),
    "crontab": N_("By a crontab"),
}

# In cron's order, Sunday first: its number is the index.
Weekday = Literal["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
WEEKDAYS: dict[Weekday, str] = {
    "sun": N_("Sunday"),
    "mon": N_("Monday"),
    "tue": N_("Tuesday"),
    "wed": N_("Wednesday"),
    "thu": N_("Thursday"),
    "fri": N_("Friday"),
    "sat": N_("Saturday"),
}
_WEEKDAY_ORDER: tuple[Weekday, ...] = tuple(WEEKDAYS)

# The last day every month has; a 31st would skip the months without one.
LAST_DAY = 28

CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_NUMBER = re.compile(r"^\d{1,2}$")


@dataclass(frozen=True)
class Cadence:
    repeat: Repeat
    at: str = "03:00"
    weekday: Weekday = "sun"
    day: int = 1
    cron: str = ""


def crontab_of(cadence: Cadence) -> str:
    """The crontab Spanner is sent; the clock is UTC, which is all Spanner reads."""
    if cadence.repeat == "crontab":
        return cadence.cron
    found = CLOCK.fullmatch(cadence.at)
    if found is None:
        raise ValueError(say("A time is written as hours and minutes, 03:00"))
    hour, minute = int(found.group(1)), int(found.group(2))
    if cadence.repeat == "daily":
        return f"{minute} {hour} * * *"
    if cadence.repeat == "twice_daily":
        first, second = sorted((hour, (hour + 12) % 24))
        return f"{minute} {first},{second} * * *"
    if cadence.repeat == "weekly":
        return f"{minute} {hour} * * {_WEEKDAY_ORDER.index(cadence.weekday)}"
    return f"{minute} {hour} {cadence.day} * *"


def _number(text: str, most: int) -> int | None:
    return int(text) if _NUMBER.fullmatch(text) and int(text) <= most else None


def cadence_of(cron: str) -> Cadence:
    """The words a crontab says, or the crontab itself when no words say it."""
    fields = cron.split()
    kept = Cadence("crontab", cron=cron)
    if len(fields) != 5 or fields[3] != "*":
        return kept
    minute_text, hours, day_text, _, weekday_text = fields
    minute = _number(minute_text, 59)
    if minute is None:
        return kept
    parts = [_number(part, 23) for part in hours.split(",")]
    if None in parts or len(parts) > 2:
        return kept
    numbers = sorted(part for part in parts if part is not None)
    at = f"{numbers[0]:02d}:{minute:02d}"
    if len(numbers) == 2:
        if numbers[1] - numbers[0] != 12 or day_text != "*" or weekday_text != "*":
            return kept
        return Cadence("twice_daily", at=at)
    if day_text == "*" and weekday_text == "*":
        return Cadence("daily", at=at)
    if day_text == "*":
        weekday = _number(weekday_text, 7)
        return kept if weekday is None else Cadence("weekly", at=at, weekday=_WEEKDAY_ORDER[weekday % 7])
    day = _number(day_text, LAST_DAY)
    if weekday_text != "*" or day is None or day == 0:
        return kept
    return Cadence("monthly", at=at, day=day)


def described(cron: str) -> str:
    """What a crontab means, in the reader's words and in UTC."""
    cadence = cadence_of(cron)
    if cadence.repeat == "daily":
        return say("Every day at {time} UTC", time=cadence.at)
    if cadence.repeat == "twice_daily":
        hour, minute = cadence.at.split(":")
        later = f"{(int(hour) + 12) % 24:02d}:{minute}"
        return say("Every day at {time} and {later} UTC", time=cadence.at, later=later)
    if cadence.repeat == "weekly":
        return say("Weekly, {weekday}, at {time} UTC", weekday=say(WEEKDAYS[cadence.weekday]), time=cadence.at)
    if cadence.repeat == "monthly":
        return say("On day {day} of every month at {time} UTC", day=cadence.day, time=cadence.at)
    return say("{cron}, in UTC", cron=cron)
