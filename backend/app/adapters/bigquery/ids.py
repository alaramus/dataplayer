"""A node id made of a project, a dataset and a table (D481).

A project's id may hold a dot and a colon (`example.com:project`), so it is
escaped as D229's database part is; a dataset's name and a table's hold no
dot, so the rest splits on the next one.
"""

from dataclasses import dataclass

from app.adapters.database_ids import database_id, parse


@dataclass(frozen=True)
class Named:
    project: str
    dataset: str | None = None
    table: str | None = None


def project_id(project: str) -> str:
    return database_id(project)


def dataset_id(project: str, dataset: str) -> str:
    return f"{database_id(project)}.{dataset}"


def table_id(project: str, dataset: str, table: str) -> str:
    return f"{database_id(project)}.{dataset}.{table}"


def named(node_id: str) -> Named:
    project, rest = parse(node_id)
    if rest is None:
        return Named(project)
    dataset, _, table = rest.partition(".")
    return Named(project, dataset, table or None)
