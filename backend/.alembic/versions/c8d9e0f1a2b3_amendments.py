"""Add amendment tables

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-12-28 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM


# revision identifiers, used by Alembic.
revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, None] = "b7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

amendment_status = ENUM(
    "submitted",
    "proposed",
    "agreed",
    "rejected",
    "tabled",
    "withdrawn",
    "fell",
    "out_of_order",
    name="amendmentstatus",
    create_type=False,
)
chamber = ENUM("House", "Senate", name="legislationchamber", create_type=False)


def reference(name: str, target: str, ondelete: str, **kwargs) -> sa.Column:
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(target, ondelete=ondelete), **kwargs
    )


def upgrade() -> None:
    amendment_status.create(op.get_bind())

    op.create_table(
        "legislation_amendment",
        sa.Column("legislation_amendment_id", sa.Integer(), primary_key=True),
        reference("congress_id", "congress.congress_id", "CASCADE", nullable=False),
        sa.Column("chamber", chamber, nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("bill_type", sa.String(), nullable=False),
        sa.Column("bill_number", sa.Integer(), nullable=False),
        reference("legislation_id", "legislation.legislation_id", "SET NULL"),
        reference(
            "base_legislation_version_id",
            "legislation_version.legislation_version_id",
            "SET NULL",
        ),
        reference(
            "parent_amendment_id",
            "legislation_amendment.legislation_amendment_id",
            "SET NULL",
        ),
        sa.Column("purpose", sa.String()),
        sa.Column("description", sa.String()),
        sa.Column("status", amendment_status, nullable=False),
        sa.Column("submitted_date", sa.Date()),
        sa.Column("proposed_date", sa.Date()),
        sa.Column("latest_action_date", sa.Date()),
        sa.Column("latest_action_text", sa.String()),
        sa.Column("text", sa.String()),
        reference("crec_granule_id", "crec_granule.crec_granule_id", "SET NULL"),
        sa.Column("source_updated_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("congress_id", "chamber", "number", name="unq_amendment"),
    )
    op.create_table(
        "legislation_amendment_sponsorship",
        sa.Column(
            "legislation_amendment_sponsorship_id", sa.Integer(), primary_key=True
        ),
        reference(
            "legislation_amendment_id",
            "legislation_amendment.legislation_amendment_id",
            "CASCADE",
            nullable=False,
        ),
        sa.Column(
            "legislator_bioguide_id",
            sa.String(),
            sa.ForeignKey("legislator.bioguide_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cosponsor", sa.Boolean(), nullable=False),
        sa.Column("original", sa.Boolean()),
        sa.Column("sponsorship_date", sa.Date()),
        sa.Column("sponsorship_withdrawn_date", sa.Date()),
    )
    op.create_table(
        "legislation_amendment_action",
        sa.Column("legislation_amendment_action_id", sa.Integer(), primary_key=True),
        reference(
            "legislation_amendment_id",
            "legislation_amendment.legislation_amendment_id",
            "CASCADE",
            nullable=False,
        ),
        sa.Column("order_number", sa.Integer(), nullable=False),
        sa.Column("action_date", sa.Date()),
        sa.Column("text", sa.String()),
        sa.Column("action_type", sa.String()),
        sa.Column("roll_number", sa.Integer()),
        sa.Column("yeas", sa.Integer()),
        sa.Column("nays", sa.Integer()),
        reference("legislation_vote_id", "legislation_vote.id", "SET NULL"),
    )
    for table, columns in INDEXES.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


INDEXES = {
    "legislation_amendment": [
        "legislation_id",
        "base_legislation_version_id",
        "parent_amendment_id",
        "status",
        "crec_granule_id",
    ],
    "legislation_amendment_sponsorship": [
        "legislation_amendment_id",
        "legislator_bioguide_id",
    ],
    "legislation_amendment_action": [
        "legislation_amendment_id",
        "legislation_vote_id",
    ],
}


def downgrade() -> None:
    op.drop_table("legislation_amendment_action")
    op.drop_table("legislation_amendment_sponsorship")
    op.drop_table("legislation_amendment")
    amendment_status.drop(op.get_bind())
