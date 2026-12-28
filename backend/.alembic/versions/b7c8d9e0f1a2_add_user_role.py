"""Add a role to authentication.user

Also merges the two heads, so `alembic upgrade head` has a single target again.

Revision ID: b7c8d9e0f1a2
Revises: f141b3473b1f, a1b2c3d4e5f6
Create Date: 2026-12-28 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, Sequence[str], None] = ("f141b3473b1f", "a1b2c3d4e5f6")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column("role", sa.String(), server_default="user", nullable=False),
        schema="authentication",
    )
    op.create_check_constraint(
        "user_role_check",
        "user",
        "role IN ('user', 'admin')",
        schema="authentication",
    )


def downgrade() -> None:
    op.drop_constraint("user_role_check", "user", schema="authentication")
    op.drop_column("user", "role", schema="authentication")
