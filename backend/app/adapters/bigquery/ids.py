"""A node id made of a project, a dataset and a table (D481).

A project's id may hold a dot and a colon (`example.com:project`), so it is
escaped as D229's database part is; a dataset's name and a table's hold no
dot, so the rest splits on the next one.

A dataset's routines and models are folders whose part begins with `@`, which
no table name may hold (D486): `p.d.@routines` and `p.d.@routines.add_one`.
"""

from dataclasses import dataclass
from typing import Literal

from app.adapters.database_ids import database_id, parse

type Folder = Literal["routines", "models"]

FOLDERS: tuple[Folder, ...] = ("routines", "models")


@dataclass(frozen=True)
class Named:
    project: str
    dataset: str | None = None
    table: str | None = None
    # A dataset's Routines or Models folder, and one member of it.
    folder: Folder | None = None
    member: str | None = None


def project_id(project: str) -> str:
    return database_id(project)


def dataset_id(project: str, dataset: str) -> str:
    return f"{database_id(project)}.{dataset}"


def table_id(project: str, dataset: str, table: str) -> str:
    return f"{database_id(project)}.{dataset}.{table}"


def folder_id(project: str, dataset: str, folder: Folder) -> str:
    return f"{dataset_id(project, dataset)}.@{folder}"


def member_id(project: str, dataset: str, folder: Folder, name: str) -> str:
    return f"{folder_id(project, dataset, folder)}.{name}"


def named(node_id: str) -> Named:
    project, rest = parse(node_id)
    if rest is None:
        return Named(project)
    dataset, _, table = rest.partition(".")
    if table.startswith("@"):
        folder, _, member = table[1:].partition(".")
        for known in FOLDERS:
            if folder == known:
                return Named(project, dataset, folder=known, member=member or None)
    return Named(project, dataset, table or None)
