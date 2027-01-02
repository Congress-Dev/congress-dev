"""Embedding models, and vectors of the US Code

Needs the pgvector extension on the database server, such as the package
postgresql-16-pgvector.

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0, a9c4e17f3b52
Create Date: 2027-01-01 14:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from congress_db.models import Vector


# revision identifiers, used by Alembic.
revision: str = "e6f7a8b9c0d1"
# Both follow c4d5e6f7a8b9. The first one was already done on the server when the other was
# merged, so this joins them
down_revision: Union[str, Sequence[str], None] = ("d5e6f7a8b9c0", "a9c4e17f3b52")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MODEL = "embeddinggemma:300m"
SCHEMA = "prompts"


def model_reference() -> sa.Column:
    return sa.Column(
        "llm_model_id",
        sa.Integer(),
        sa.ForeignKey("prompts.llm_model.llm_model_id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "llm_model",
        sa.Column("kind", sa.String(), server_default="text", nullable=False),
        schema=SCHEMA,
    )
    op.add_column("llm_model", sa.Column("context", sa.Integer()), schema=SCHEMA)
    op.add_column("llm_model", sa.Column("document_prefix", sa.String()), schema=SCHEMA)
    op.add_column("llm_model", sa.Column("query_prefix", sa.String()), schema=SCHEMA)
    op.create_check_constraint(
        "llm_model_kind_check",
        "llm_model",
        "kind = 'text' OR (kind = 'embedding' AND provider = 'ollama')",
        schema=SCHEMA,
    )
    op.create_table(
        "usc_embedding_index",
        model_reference(),
        sa.Column("sections", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sections_done", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    op.create_table(
        "usc_embedding",
        model_reference(),
        sa.Column("usc_ident", sa.String(), primary_key=True),
        sa.Column("part", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("text_hash", sa.String(), nullable=False),
        sa.Column("vector", Vector(), nullable=False),
        schema=SCHEMA,
    )

    op.execute(
        sa.text(
            "INSERT INTO prompts.llm_model (provider, name, kind)"
            " VALUES ('ollama', :name, 'embedding')"
            " ON CONFLICT (provider, name) DO UPDATE SET kind = 'embedding'"
        ).bindparams(name=MODEL)
    )
    op.execute(
        sa.text(
            "INSERT INTO prompts.llm_task"
            " (key, title, description, enabled, prompt_parts, llm_model_id)"
            " SELECT 'uscode_search', 'US Code Search', 'Finds the sections of the US"
            " Code that are about a text, for search and the interests of users', true,"
            " '[]', llm_model_id FROM prompts.llm_model"
            " WHERE provider = 'ollama' AND name = :name"
        ).bindparams(name=MODEL)
    )


def downgrade() -> None:
    op.execute("DELETE FROM prompts.llm_task WHERE key = 'uscode_search'")
    op.drop_table("usc_embedding", schema=SCHEMA)
    op.drop_table("usc_embedding_index", schema=SCHEMA)
    op.execute("DELETE FROM prompts.llm_model WHERE kind = 'embedding'")
    op.drop_constraint("llm_model_kind_check", "llm_model", schema=SCHEMA)
    for column in ["query_prefix", "document_prefix", "context", "kind"]:
        op.drop_column("llm_model", column, schema=SCHEMA)
    # The extension stays, it may have been there before
