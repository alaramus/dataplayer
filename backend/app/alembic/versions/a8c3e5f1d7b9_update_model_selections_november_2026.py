"""Move saved model choices to the models that replaced them in the catalog.

Revision ID: a8c3e5f1d7b9
Revises: d7f1a4c9e2b5
"""

from alembic import op

revision = "a8c3e5f1d7b9"
down_revision = "d7f1a4c9e2b5"
branch_labels = None
depends_on = None

# Old key, new key. Run records keep the key they actually ran with.
REPLACED = (
    ("anthropic:claude-fable-5-1", "anthropic:claude-fable-5-2"),
    ("openai:gpt-6-astra", "openai:gpt-6.2-astra"),
    ("openai:gpt-6-sol", "openai:gpt-6.2-sol"),
    ("gemini:gemini-3.1-pro-preview", "gemini:gemini-4-carbon"),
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
