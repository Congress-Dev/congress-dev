"""Vectors of the sections of bills, to search within a bill

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2027-01-02 03:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from congress_db.models import Vector


# revision identifiers, used by Alembic.
revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, None] = "e6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MODEL = "embeddinggemma:300m"
SCHEMA = "prompts"


def key(name: str, target: str) -> sa.Column:
    return sa.Column(
        name,
        sa.Integer(),
        sa.ForeignKey(target, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )


def upgrade() -> None:
    op.create_table(
        "legislation_embedding_state",
        key("legislation_version_id", "legislation_version.legislation_version_id"),
        key("llm_model_id", "prompts.llm_model.llm_model_id"),
        sa.Column("settings_hash", sa.String(), nullable=False),
        sa.Column("parsed_at", sa.DateTime()),
        schema=SCHEMA,
    )
    op.create_table(
        "legislation_embedding",
        # First in the key, so that deleting bills can use it
        key("legislation_content_id", "legislation_content.legislation_content_id"),
        key("llm_model_id", "prompts.llm_model.llm_model_id"),
        sa.Column("part", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("text_hash", sa.String(), nullable=False),
        sa.Column("vector", Vector(), nullable=False),
        schema=SCHEMA,
    )
    op.execute(
        sa.text(
            "INSERT INTO prompts.llm_task"
            " (key, title, description, enabled, prompt_parts, llm_model_id)"
            " SELECT 'bill_search', 'Search in Bills', 'Finds the sections of a bill that"
            " are related to what someone searches for on its text tab', true,"
            " '[]', llm_model_id FROM prompts.llm_model"
            " WHERE provider = 'ollama' AND name = :name"
        ).bindparams(name=MODEL)
    )


def downgrade() -> None:
    op.execute("DELETE FROM prompts.llm_task WHERE key = 'bill_search'")
    op.drop_table("legislation_embedding", schema=SCHEMA)
    op.drop_table("legislation_embedding_state", schema=SCHEMA)
