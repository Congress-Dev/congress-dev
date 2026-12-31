"""Add the versions of bills that were missing

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-12-30 23:30:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "b3c4d5e6f7a8"
down_revision: Union[str, None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Postgres can't use a new value in the transaction that adds it
    with op.get_context().autocommit_block():
        for value in ["RIS", "RHUC", "CDH"]:
            op.execute(
                f"ALTER TYPE legislationversionenum ADD VALUE IF NOT EXISTS '{value}'"
            )


def downgrade() -> None:
    # Postgres can't remove values from an enum
    pass
