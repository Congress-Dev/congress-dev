"""Keep how parsing the amendments of a bill went

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-12-31 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "c4d5e6f7a8b9"
down_revision: Union[str, None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("legislation_action_parse", sa.Column("failures", postgresql.JSONB()))
    op.add_column("legislation_version", sa.Column("parser_version", sa.Integer()))
    op.add_column("legislation_version", sa.Column("parsed_at", sa.DateTime()))
    op.add_column("legislation_version", sa.Column("parse_error", sa.String()))


def downgrade() -> None:
    for column in ["parse_error", "parsed_at", "parser_version"]:
        op.drop_column("legislation_version", column)
    op.drop_column("legislation_action_parse", "failures")
