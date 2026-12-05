"""A schedule's cadence in words and as Spanner's crontab, both ways (D542)."""

import pytest

from app.adapters.spanner.cadence import Cadence, cadence_of, crontab_of, described


@pytest.mark.parametrize(
    ("cadence", "cron"),
    [
        (Cadence("daily", at="04:30"), "30 4 * * *"),
        (Cadence("twice_daily", at="03:05"), "5 3,15 * * *"),
        (Cadence("weekly", at="01:00", weekday="mon"), "0 1 * * 1"),
        (Cadence("monthly", at="02:15", day=28), "15 2 28 * *"),
    ],
)
def test_words_become_a_crontab_and_come_back(cadence: Cadence, cron: str) -> None:
    assert crontab_of(cadence) == cron
    assert cadence_of(cron) == cadence


def test_a_second_run_before_midnight_is_written_in_order() -> None:
    assert crontab_of(Cadence("twice_daily", at="15:05")) == "5 3,15 * * *"


def test_sunday_may_be_written_seven() -> None:
    assert cadence_of("0 1 * * 7") == Cadence("weekly", at="01:00", weekday="sun")


@pytest.mark.parametrize(
    "cron",
    ["*/5 * * * *", "0 1 31 * *", "0 1 1 * 1", "0 1,9 * * *", "0 1 * 2 *", "0 1,13,20 * * *", "0 25 * * *", "nonsense"],
)
def test_a_crontab_no_words_say_stays_a_crontab(cron: str) -> None:
    assert cadence_of(cron) == Cadence("crontab", cron=cron)
    assert described(cron) == f"{cron}, in UTC"


def test_a_crontab_is_said_in_words() -> None:
    assert described("41 16 * * *") == "Every day at 16:41 UTC"
    assert described("5 3,15 * * *") == "Every day at 03:05 and 15:05 UTC"
    assert described("0 1 * * 1") == "Weekly, Monday, at 01:00 UTC"
    assert described("0 1 15 * *") == "On day 15 of every month at 01:00 UTC"


def test_a_time_out_of_the_clock_is_refused() -> None:
    with pytest.raises(ValueError):
        crontab_of(Cadence("daily", at="24:00"))
