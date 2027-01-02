"""Keep which committees legislators are on

Revision ID: a9c4e17f3b52
Revises: c4d5e6f7a8b9
Create Date: 2027-01-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a9c4e17f3b52"
down_revision: Union[str, None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "legislator_committee",
        sa.Column("legislator_committee_id", sa.Integer(), primary_key=True),
        sa.Column(
            "bioguide_id",
            sa.String(),
            sa.ForeignKey("legislator.bioguide_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "legislation_committee_id",
            sa.Integer(),
            sa.ForeignKey(
                "legislation_committee.legislation_committee_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column("rank", sa.Integer()),
        sa.Column("title", sa.String()),
        sa.Column("side", sa.String()),
    )
    for column in ["bioguide_id", "legislation_committee_id"]:
        op.create_index(
            f"ix_legislator_committee_{column}", "legislator_committee", [column]
        )


def downgrade() -> None:
    op.drop_table("legislator_committee")
