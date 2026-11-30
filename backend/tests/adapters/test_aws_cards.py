"""Amazon's databases as cards of the types that speak to them (D510)."""

from typing import Any

from pydantic import TypeAdapter

import app.adapters  # noqa: F401 - registers every type
from app.adapters import registry
from app.adapters.cassandra.options import CassandraOptions
from app.adapters.mongodb.options import MongodbNoPassword, MongodbOptions
from app.adapters.mongodb.session import MongodbSignIn, make_client, retries_writes
from app.adapters.mysql.options import MysqlOptions
from app.adapters.postgres.options import PostgresOptions

# What a person types beside what the card fills in.
TYPED: dict[str, dict[str, Any]] = {
    "aws-aurora-postgres": {"auth_method": "user_password", "host": "db.cluster-x.eu-west-1.rds.amazonaws.com", "password": "p"},
    "aws-aurora-mysql": {"auth_method": "user_password", "host": "db.cluster-x.eu-west-1.rds.amazonaws.com", "password": "p"},
    "aws-documentdb": {"auth_method": "user_password", "host": "docs.cluster-x.eu-west-1.docdb.amazonaws.com", "user": "u", "password": "p"},
    "aws-keyspaces": {"auth_method": "user_password", "user": "alice-at-123456789012", "password": "p"},
}
SCHEMAS: dict[str, tuple[str, Any]] = {
    "aws-aurora-postgres": ("postgres", PostgresOptions),
    "aws-aurora-mysql": ("mysql", MysqlOptions),
    "aws-documentdb": ("mongodb", MongodbOptions),
    "aws-keyspaces": ("cassandra", CassandraOptions),
}


def _face(type_name: str, key: str) -> registry.CatalogFace:
    found = next(one for one in registry.get(type_name).faces if one.key == key)
    assert found.note and found.note_link
    return found


def test_each_card_fills_a_form_its_type_accepts() -> None:
    for key, (type_name, schema) in SCHEMAS.items():
        face = _face(type_name, key)
        options = TypeAdapter(schema).validate_python({**face.options, **TYPED[key]})
        if key != "aws-keyspaces":
            assert options.tls_mode == "verify_full" and options.tls_trust == "amazon_rds"


def test_keyspaces_is_reached_over_tls_at_local_quorum() -> None:
    options: Any = TypeAdapter(CassandraOptions).validate_python(
        {**_face("cassandra", "aws-keyspaces").options, **TYPED["aws-keyspaces"]}
    )

    assert (options.port, options.consistency, options.tls_mode) == (9142, "LOCAL_QUORUM", "verify_full")


def test_documentdb_is_asked_without_retryable_writes() -> None:
    """Read from its address, so no switch asks a person (D510)."""
    options: Any = TypeAdapter(MongodbOptions).validate_python(
        {**_face("mongodb", "aws-documentdb").options, **TYPED["aws-documentdb"], "tls_trust": "system"}
    )
    plain: Any = TypeAdapter(MongodbOptions).validate_python({"host": "localhost", "auth_method": "no_password"})

    documentdb = make_client(
        "localhost", 27017, options, MongodbSignIn(user="u", password="p"), pool_size=1
    )
    mongodb = make_client("localhost", 27017, plain, MongodbSignIn(), pool_size=1)

    assert documentdb.options.retry_writes is False
    assert mongodb.options.retry_writes is True
    assert not retries_writes("docs.cluster-c1.eu-west-1.docdb.amazonaws.com")
    assert not retries_writes("docs-123.eu-west-1.docdb-elastic.amazonaws.com.")
    assert retries_writes("mongo.example.com")


def test_the_dns_seed_list_is_not_asked_but_read_from_the_address() -> None:
    """Hidden in the form: the Atlas card, a pasted mongodb+srv:// address or an
    Atlas cluster's name sets it (D457, D510)."""
    field = MongodbNoPassword.model_json_schema()["properties"]["srv"]
    atlas: Any = TypeAdapter(MongodbOptions).validate_python(
        {"host": "cluster0.ab1cd.mongodb.net", "auth_method": "no_password"}
    )
    member: Any = TypeAdapter(MongodbOptions).validate_python(
        {"host": "cluster0-shard-00-00.ab1cd.mongodb.net", "auth_method": "no_password"}
    )

    assert field["x-ui-hidden"] is True
    assert atlas.srv is True
    assert member.srv is False
