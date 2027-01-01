"""Keep related bills, summaries and titles, and where the sections of bills come from

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2027-01-01 06:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def reference(name: str, table: str, *, ondelete: str = "CASCADE", **options):
    key = sa.ForeignKey(f"{table}.{table}_id", ondelete=ondelete)
    return sa.Column(name, sa.Integer(), key, **options)


def upgrade() -> None:
    op.add_column("legislation", sa.Column("status_updated_at", sa.DateTime()))
    op.add_column("legislation_version", sa.Column("matcher_version", sa.Integer()))

    op.create_table(
        "legislation_title",
        sa.Column("legislation_title_id", sa.Integer(), primary_key=True),
        reference("legislation_id", "legislation", nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("title_type", sa.String()),
        sa.Column("chamber", sa.String()),
        sa.Column("version_code", sa.String()),
    )
    op.create_index(
        "ix_legislation_title_legislation_id", "legislation_title", ["legislation_id"]
    )

    op.create_table(
        "legislation_crs_summary",
        sa.Column("legislation_crs_summary_id", sa.Integer(), primary_key=True),
        reference("legislation_id", "legislation", nullable=False),
        sa.Column("version_code", sa.String()),
        sa.Column("action_date", sa.Date()),
        sa.Column("action_description", sa.String()),
        sa.Column("text", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_legislation_crs_summary_legislation_id",
        "legislation_crs_summary",
        ["legislation_id"],
    )

    op.create_table(
        "legislation_related_bill",
        sa.Column("legislation_related_bill_id", sa.Integer(), primary_key=True),
        reference("legislation_id", "legislation", nullable=False),
        sa.Column("congress", sa.Integer(), nullable=False),
        sa.Column("bill_type", sa.String(), nullable=False),
        sa.Column("bill_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String()),
        reference("related_legislation_id", "legislation", ondelete="SET NULL"),
        sa.Column("relationships", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint(
            "legislation_id",
            "congress",
            "bill_type",
            "bill_number",
            name="unq_legislation_related_bill",
        ),
    )
    op.create_index(
        "ix_legislation_related_bill_related_legislation_id",
        "legislation_related_bill",
        ["related_legislation_id"],
    )

    op.create_table(
        "legislation_section_match",
        reference(
            "legislation_content_id",
            "legislation_content",
            primary_key=True,
            autoincrement=False,
        ),
        reference("legislation_version_id", "legislation_version", nullable=False),
        reference("previous_content_id", "legislation_content"),
        sa.Column("method", sa.String()),
        sa.Column("similarity", sa.Float()),
        reference("first_content_id", "legislation_content", nullable=False),
        reference("first_version_id", "legislation_version", nullable=False),
        sa.Column("carried_over", sa.Float()),
        sa.Column("word_count", sa.Integer(), nullable=False),
    )
    for column in [
        "legislation_version_id",
        "previous_content_id",
        "first_content_id",
        "first_version_id",
    ]:
        op.create_index(
            f"ix_legislation_section_match_{column}",
            "legislation_section_match",
            [column],
        )


def downgrade() -> None:
    for table in [
        "legislation_section_match",
        "legislation_related_bill",
        "legislation_crs_summary",
        "legislation_title",
    ]:
        op.drop_table(table)
    op.drop_column("legislation_version", "matcher_version")
    op.drop_column("legislation", "status_updated_at")
