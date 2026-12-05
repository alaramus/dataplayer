"""A node id made of an instance, a database, a schema and a table (D528).

None of the four may hold a dot (an instance and a database by Spanner's own
rule, a schema and a table by being identifiers), so an id is the parts joined
by dots. A table's schema is always written, the database's own included:
`""` in GoogleSQL makes `lab.g..Singers`, `public` in PostgreSQL makes
`lab.pg.public.singers`. A database's named schema is three parts.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Named:
    instance: str
    database: str | None = None
    schema: str | None = None
    table: str | None = None


def instance_id(instance: str) -> str:
    return instance


def database_id(instance: str, database: str) -> str:
    return f"{instance}.{database}"


def schema_id(instance: str, database: str, schema: str) -> str:
    return f"{instance}.{database}.{schema}"


def table_id(instance: str, database: str, schema: str, table: str) -> str:
    return f"{instance}.{database}.{schema}.{table}"


def named(node_id: str) -> Named:
    parts = node_id.split(".")
    if len(parts) > 4 or not parts[0] or "/" in node_id:
        raise ValueError(node_id)
    if len(parts) == 1:
        return Named(parts[0])
    if len(parts) == 2:
        return Named(parts[0], parts[1])
    if len(parts) == 3:
        return Named(parts[0], parts[1], parts[2])
    return Named(parts[0], parts[1], parts[2], parts[3])


# An instance's backups (D540) are named with a slash, which no instance,
# database, schema or table id holds: `inst/backups` and `inst/backups/b1`.
BACKUPS = "backups"


@dataclass(frozen=True)
class InBackups:
    instance: str
    backup: str | None = None


def backups_id(instance: str) -> str:
    return f"{instance}/{BACKUPS}"


def backup_id(instance: str, backup: str) -> str:
    return f"{instance}/{BACKUPS}/{backup}"


def in_backups(node_id: str | None) -> InBackups | None:
    """The instance and backup a node id names, or None when it is not one of the backups'."""
    parts = (node_id or "").split("/")
    if len(parts) not in (2, 3) or parts[1] != BACKUPS or not parts[0] or "." in parts[0]:
        return None
    if len(parts) == 2:
        return InBackups(parts[0])
    return InBackups(parts[0], parts[2]) if parts[2] else None
