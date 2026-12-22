"""Personal notes persist, respect revisions and belong to their author."""

import uuid

from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

NOTES = f"{settings.API_V1_STR}/notes"


async def person(client: AsyncClient, db: AsyncSession) -> dict[str, str]:
    return await authentication_token_from_email(client=client, email=random_email(), db=db)


async def test_notes_save_list_and_resolve_repeated_or_conflicting_writes(
    client: AsyncClient, db: AsyncSession
) -> None:
    headers = await person(client, db)
    note_id = str(uuid.uuid4())
    url = f"{NOTES}/{note_id}"
    body = {"title": "Meeting", "body": "First line", "revision": 0}

    created = await client.put(url, headers=headers, json=body)
    assert created.status_code == 200, created.text
    assert created.json()["revision"] == 1
    repeated = await client.put(url, headers=headers, json=body)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["revision"] == 1

    updated = await client.put(url, headers=headers, json={**body, "body": "Edited", "revision": 1})
    assert updated.status_code == 200, updated.text
    assert updated.json()["revision"] == 2
    conflict = await client.put(url, headers=headers, json={**body, "body": "Other", "revision": 1})
    assert conflict.status_code == 409
    listed = await client.get(f"{NOTES}/", headers=headers)
    assert listed.status_code == 200
    assert [note["body"] for note in listed.json()["items"]] == ["Edited"]


async def test_notes_are_private_and_delete_in_batches(
    client: AsyncClient, db: AsyncSession
) -> None:
    owner = await person(client, db)
    other = await person(client, db)
    ids = [str(uuid.uuid4()) for _ in range(3)]
    for note_id, headers in zip(ids, [owner, owner, other], strict=True):
        response = await client.put(
            f"{NOTES}/{note_id}", headers=headers, json={"title": note_id, "revision": 0}
        )
        assert response.status_code == 200, response.text

    assert len((await client.get(f"{NOTES}/", headers=owner)).json()["items"]) == 2
    refused = await client.put(
        f"{NOTES}/{ids[2]}", headers=owner, json={"title": "Changed", "revision": 1}
    )
    assert refused.status_code == 404
    deleted = await client.post(f"{NOTES}/delete", headers=owner, json={"ids": ids})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 2
    assert (await client.get(f"{NOTES}/", headers=owner)).json()["items"] == []
    assert len((await client.get(f"{NOTES}/", headers=other)).json()["items"]) == 1


async def test_note_limits_are_validated(client: AsyncClient, db: AsyncSession) -> None:
    headers = await person(client, db)
    response = await client.put(
        f"{NOTES}/{uuid.uuid4()}", headers=headers, json={"title": "x" * 256, "revision": 0}
    )
    assert response.status_code == 422
