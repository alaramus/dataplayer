import re
from collections.abc import AsyncGenerator

import pytest
from pydantic import SecretStr
from sqlmodel import delete
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core import installation
from app.core.config import Settings, settings
from app.core.installation import InstallationSetting

# Names that sound like a secret and are not one. Anything else matching the
# pattern below must be hidden, or editable as a secret.
HARMLESS = {
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "EMAIL_RESET_TOKEN_EXPIRE_HOURS",
    "AI_MAX_OUTPUT_TOKENS",
    "SEARCH_CHEAP_KEYS",
}
SOUNDS_SECRET = re.compile(r"KEY|PASSWORD|SECRET|TOKEN|URL|DSN")


@pytest.fixture
async def clean(db: AsyncSession) -> AsyncGenerator[AsyncSession]:
    await db.exec(delete(InstallationSetting))
    await db.commit()
    yield db
    await db.exec(delete(InstallationSetting))
    await db.commit()
    await installation.load(db, starting=False)


def test_every_editable_and_hidden_name_is_a_setting() -> None:
    assert set(installation.EDITABLE) <= set(Settings.model_fields)
    assert set(installation.HIDDEN) <= set(Settings.model_fields)
    assert not set(installation.EDITABLE) & set(installation.HIDDEN)


def test_a_setting_that_sounds_secret_is_never_shown() -> None:
    for name in Settings.model_fields:
        if not SOUNDS_SECRET.search(name) or name in HARMLESS:
            continue
        entry = installation.EDITABLE.get(name)
        if entry is not None:
            assert entry.secret, name
        else:
            assert installation.kind_of(name) == "hidden", name


def test_a_secret_type_is_hidden_without_being_listed() -> None:
    for name, field in Settings.model_fields.items():
        if installation._holds(field.annotation, SecretStr):
            assert installation.kind_of(name) == "hidden", name


def test_the_keys_and_the_database_are_hidden_and_compose_bound_ones_shown() -> None:
    assert installation.kind_of("CONNECTOR_SECRET_KEY") == "hidden"
    assert installation.kind_of("DATABASE_URL") == "hidden"
    assert installation.kind_of("DOCKER_SOCKET") == "shown"
    assert installation.kind_of("USER_STORAGE_ROOT") == "shown"


def test_a_value_is_read_as_the_settings_own_type() -> None:
    assert installation.parse("TRANSFER_MAX_ACTIVE", "7") == 7
    assert installation.parse("MCP_CLIENT_ALLOW_PRIVATE", True) is True
    assert installation.parse("SMTP_HOST", "") is None


def test_a_value_past_the_fields_or_the_entrys_bounds_is_refused() -> None:
    # The field's own bound: INVITATION_EXPIRE_HOURS is at most 720.
    with pytest.raises(installation.Refused):
        installation.parse("INVITATION_EXPIRE_HOURS", 721)
    # The entry's: TRANSFER_MAX_ACTIVE at least 1.
    with pytest.raises(installation.Refused):
        installation.parse("TRANSFER_MAX_ACTIVE", 0)
    with pytest.raises(installation.Refused):
        installation.parse("EMAILS_FROM_EMAIL", "not an address")
    with pytest.raises(installation.Refused):
        installation.parse("TRANSFER_MAX_ACTIVE", "many")


def test_a_setting_not_listed_cannot_be_parsed() -> None:
    with pytest.raises(installation.NotEditable):
        installation.parse("SECRET_KEY", "x")


async def test_an_override_applies_at_once_and_clearing_it_returns_to_the_base(
    clean: AsyncSession,
) -> None:
    before = settings.TRANSFER_MAX_ACTIVE
    await installation.put(clean, "TRANSFER_MAX_ACTIVE", before + 4, by="admin@example.com")
    assert settings.TRANSFER_MAX_ACTIVE == before + 4
    state = next(s for s in installation.describe() if s.name == "TRANSFER_MAX_ACTIVE")
    assert state.source == "override"
    assert state.value == before + 4
    assert state.base_value == before
    assert state.updated_by == "admin@example.com"

    await installation.clear(clean, "TRANSFER_MAX_ACTIVE")
    assert settings.TRANSFER_MAX_ACTIVE == before
    state = next(s for s in installation.describe() if s.name == "TRANSFER_MAX_ACTIVE")
    assert state.source != "override"


async def test_a_process_starting_reads_the_overrides(clean: AsyncSession) -> None:
    before = settings.QUERY_MAX_ACTIVE_RUNS
    clean.add(
        InstallationSetting(
            name="QUERY_MAX_ACTIVE_RUNS",
            value=before + 2,
            updated_at=installation.datetime.now(installation.UTC),
        )
    )
    await clean.commit()
    await installation.load(clean, starting=False)
    assert settings.QUERY_MAX_ACTIVE_RUNS == before + 2


async def test_a_stored_value_that_no_longer_reads_falls_back(clean: AsyncSession) -> None:
    before = settings.TRANSFER_MAX_ACTIVE
    clean.add(
        InstallationSetting(
            name="TRANSFER_MAX_ACTIVE",
            value="many",
            updated_at=installation.datetime.now(installation.UTC),
        )
    )
    await clean.commit()
    await installation.load(clean, starting=False)
    assert settings.TRANSFER_MAX_ACTIVE == before


async def test_a_restart_setting_waits_and_says_so(clean: AsyncSession) -> None:
    in_effect = settings.QUERY_RESULT_TTL_SECONDS
    installation._IN_EFFECT["QUERY_RESULT_TTL_SECONDS"] = in_effect
    await installation.put(clean, "QUERY_RESULT_TTL_SECONDS", in_effect + 60, by="a@example.com")

    assert settings.QUERY_RESULT_TTL_SECONDS == in_effect
    state = next(s for s in installation.describe() if s.name == "QUERY_RESULT_TTL_SECONDS")
    assert state.value == in_effect + 60
    assert state.waiting_for_restart

    await installation.clear(clean, "QUERY_RESULT_TTL_SECONDS")
    state = next(s for s in installation.describe() if s.name == "QUERY_RESULT_TTL_SECONDS")
    assert not state.waiting_for_restart


async def test_a_secret_is_sealed_and_never_described(clean: AsyncSession) -> None:
    before = settings.SMTP_PASSWORD
    try:
        await installation.put(clean, "SMTP_PASSWORD", "hunter2-secret", by="a@example.com")
        row = await clean.get(InstallationSetting, "SMTP_PASSWORD")
        assert row is not None
        assert row.value is None
        assert row.sealed is not None and b"hunter2-secret" not in row.sealed
        assert settings.SMTP_PASSWORD == "hunter2-secret"
        state = next(s for s in installation.describe() if s.name == "SMTP_PASSWORD")
        assert state.value is None and state.base_value is None
        assert state.is_set
        assert state.type == "secret"
        assert "hunter2-secret" not in str([s.model_dump() for s in installation.describe()])
    finally:
        await installation.clear(clean, "SMTP_PASSWORD")
    assert settings.SMTP_PASSWORD == before


def test_hidden_settings_say_only_whether_they_are_set() -> None:
    state = next(s for s in installation.describe() if s.name == "CONNECTOR_SECRET_KEY")
    assert state.kind == "hidden"
    assert state.value is None and state.base_value is None
    assert state.is_set


def test_the_mail_sender_name_falls_back_to_the_project_name() -> None:
    before = settings.EMAILS_FROM_NAME
    try:
        installation._apply("EMAILS_FROM_NAME", None)
        assert settings.EMAILS_FROM_NAME == settings.PROJECT_NAME
    finally:
        installation._apply("EMAILS_FROM_NAME", before)
