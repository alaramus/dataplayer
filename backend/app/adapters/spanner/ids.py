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
    if len(parts) > 4 or not parts[0]:
        raise ValueError(node_id)
    if len(parts) == 1:
        return Named(parts[0])
    if len(parts) == 2:
        return Named(parts[0], parts[1])
    if len(parts) == 3:
        return Named(parts[0], parts[1], parts[2])
    return Named(parts[0], parts[1], parts[2], parts[3])
