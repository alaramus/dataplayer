"""A person's translation history: kept, continued, capped, deleted (D556)."""

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.users import translations
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

TRANSLATIONS = f"{settings.API_V1_STR}/translations/"


async def person(client: AsyncClient, db: AsyncSession) -> dict[str, str]:
    return await authentication_token_from_email(client=client, email=random_email(), db=db)


async def keep(
    client: AsyncClient,
    headers: dict[str, str],
    text: str,
    source_language: str = "en",
    **body: object,
) -> dict[str, object]:
    response = await client.post(
        TRANSLATIONS,
        headers=headers,
        json={"text": text, "source_language": source_language, **body},
    )
    assert response.status_code == 200, response.text
    kept: dict[str, object] = response.json()
    return kept


async def listed(client: AsyncClient, headers: dict[str, str]) -> dict[str, object]:
    response = await client.get(TRANSLATIONS, headers=headers)
    assert response.status_code == 200, response.text
    page: dict[str, object] = response.json()
    return page


def previews(page: dict[str, object]) -> list[str]:
    items = page["items"]
    assert isinstance(items, list)
    return [str(item["preview"]) for item in items]


async def test_translations_are_listed_newest_first_and_only_to_their_owner(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner = await person(client, db)
    stranger = await person(client, db)
    await keep(client, owner, "first")
    second = await keep(client, owner, "second", "ru")

    page = await listed(client, owner)
    assert previews(page) == ["second", "first"]
    assert page["total"] == 2
    assert second["source_language"] == "ru"
    assert (await listed(client, stranger))["items"] == []

    foreign = await client.get(f"{TRANSLATIONS}{second['id']}", headers=stranger)
    assert foreign.status_code == 404
    assert foreign.json()["detail"]["code"] == "translations.not_found"
    own = await client.get(f"{TRANSLATIONS}{second['id']}", headers=owner)
    assert own.json()["text"] == "second"


async def test_recording_with_an_id_continues_that_entry(
    client: AsyncClient, db: AsyncSession
) -> None:
    """One session of typing is one entry, updated in place, not one per pause."""
    headers = await person(client, db)
    begun = await keep(client, headers, "Hello")
    continued = await keep(client, headers, "Hello, world", id=begun["id"])

    assert continued["id"] == begun["id"]
    assert previews(await listed(client, headers)) == ["Hello, world"]
    whole = (await client.get(f"{TRANSLATIONS}{begun['id']}", headers=headers)).json()
    assert whole["text"] == "Hello, world"


async def test_the_same_text_and_source_is_never_kept_twice(
    client: AsyncClient, db: AsyncSession
) -> None:
    headers = await person(client, db)
    first = await keep(client, headers, "again")
    await keep(client, headers, "between")
    moved = await keep(client, headers, "again")
    other_source = await keep(client, headers, "again", "de")

    assert moved["id"] == first["id"]
    assert previews(await listed(client, headers)) == ["again", "again", "between"]
    assert other_source["id"] != first["id"]


async def test_an_id_of_anothers_entry_starts_a_new_one(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner = await person(client, db)
    stranger = await person(client, db)
    theirs = await keep(client, stranger, "theirs")

    mine = await keep(client, owner, "mine", id=theirs["id"])

    assert mine["id"] != theirs["id"]
    assert previews(await listed(client, owner)) == ["mine"]
    assert previews(await listed(client, stranger)) == ["theirs"]


async def test_only_the_newest_translations_are_kept(
    client: AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(translations, "KEEP", 3)
    headers = await person(client, db)
    for text in ("a", "b", "c", "d", "e"):
        await keep(client, headers, text)

    page = await listed(client, headers)
    assert previews(page) == ["e", "d", "c"]
    assert page["total"] == 3


async def test_a_bad_source_language_and_an_empty_text_are_refused(
    client: AsyncClient, db: AsyncSession
) -> None:
    headers = await person(client, db)
    wait = await keep(client, headers, "wait, this is in Japanese", "ja")
    assert wait["source_language"] == "ja"
    for body in (
        {"text": "x", "source_language": "not a language!"},
        {"text": "", "source_language": "en"},
        {"text": "x"},
    ):
        response = await client.post(TRANSLATIONS, headers=headers, json=body)
        assert response.status_code == 422, body


async def test_translations_are_deleted_one_several_or_all_and_never_anothers(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner = await person(client, db)
    stranger = await person(client, db)
    one = await keep(client, owner, "one")
    two = await keep(client, owner, "two")
    await keep(client, owner, "three")
    theirs = await keep(client, stranger, "theirs")

    response = await client.post(
        f"{TRANSLATIONS}delete", headers=owner, json={"ids": [one["id"], theirs["id"]]}
    )
    assert response.json() == {"deleted": 1}
    response = await client.post(f"{TRANSLATIONS}delete", headers=owner, json={"ids": [two["id"]]})
    assert response.json() == {"deleted": 1}
    assert previews(await listed(client, owner)) == ["three"]

    assert (await client.delete(TRANSLATIONS, headers=owner)).json() == {"deleted": 1}
    assert (await listed(client, owner))["items"] == []
    assert previews(await listed(client, stranger)) == ["theirs"]

    empty = await client.post(f"{TRANSLATIONS}delete", headers=owner, json={"ids": []})
    assert empty.status_code == 422
