"""Move saved model choices to the models that replaced them in the catalog.

Revision ID: c4a91d72e805
Revises: b7d3e5a91c04
"""

from alembic import op

revision = "c4a91d72e805"
down_revision = "b7d3e5a91c04"
branch_labels = None
depends_on = None

# Old key, new key. Run records keep the key they actually ran with.
REPLACED = (
    ("anthropic:claude-opus-5-5", "anthropic:claude-opus-5-6"),
    ("anthropic:claude-sonnet-5-5", "anthropic:claude-sonnet-5-6"),
    ("openai:gpt-6.2-astra", "openai:gpt-6.3-astra"),
    ("gemini:gemini-4-argon", "gemini:gemini-4-carbon"),
)


def _move(pairs: tuple[tuple[str, str], ...]) -> None:
    for old, new in pairs:
        for table in ("agentpreferences", "conversation"):
            op.execute(
                f"UPDATE {table} SET model_key = '{new}' WHERE model_key = '{old}'"  # noqa: S608 - constants above
            )


def upgrade() -> None:
    _move(REPLACED)


def downgrade() -> None:
    _move(tuple((new, old) for old, new in REPLACED))
