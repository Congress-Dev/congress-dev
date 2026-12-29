"""Keep where the US Code refers to itself

Revision ID: a2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-29 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ["usc_content", "usc_note"]:
        op.add_column(table, sa.Column("links", postgresql.JSONB()))


def downgrade() -> None:
    for table in ["usc_content", "usc_note"]:
        op.drop_column(table, "links")
