"""Prepare for importing and comparing every US Code release

Revision ID: e0f1a2b3c4d5
Revises: d9e0f1a2b3c4
Create Date: 2026-12-29 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e0f1a2b3c4d5"
down_revision: Union[str, None] = "d9e0f1a2b3c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("usc_release", sa.Column("release_point", sa.String()))
    op.add_column("usc_release", sa.Column("congress", sa.Integer()))
    op.add_column("usc_release", sa.Column("law_number", sa.Integer()))
    op.add_column("usc_release", sa.Column("completed_at", sa.DateTime()))
    op.add_column("usc_release", sa.Column("parser_version", sa.Integer()))
    op.create_unique_constraint(
        "usc_release_release_point_key", "usc_release", ["release_point"]
    )
    # Releases that are already there stay in use. Their names contain the law, such as
    # "Public Law 117-328" or "xml_uscAll@118-209not159". They have no release_point,
    # so that the importer sees them as different from its own.
    op.execute(
        r"""
        UPDATE usc_release SET completed_at = created_at
        WHERE EXISTS (
            SELECT FROM usc_chapter
            WHERE usc_chapter.usc_release_id = usc_release.usc_release_id
        )
        """
    )
    op.execute(
        r"""
        UPDATE usc_release SET
            congress = substring(short_title from '(\d+)-\d+')::int,
            law_number = substring(short_title from '\d+-(\d+)')::int
        """
    )

    op.add_column("usc_section", sa.Column("content_hash", sa.String()))
    op.add_column("usc_section", sa.Column("notes_hash", sa.String()))
    op.add_column("usc_section", sa.Column("occurrence", sa.Integer()))
    op.create_index(
        "ix_usc_section_version_ident", "usc_section", ["version_id", "usc_ident"]
    )

    op.create_table(
        "usc_note",
        sa.Column("usc_note_id", sa.Integer(), primary_key=True),
        sa.Column(
            "usc_section_id",
            sa.Integer(),
            sa.ForeignKey("usc_section.usc_section_id", ondelete="CASCADE"),
            index=True,
        ),
        sa.Column(
            "usc_chapter_id",
            sa.Integer(),
            sa.ForeignKey("usc_chapter.usc_chapter_id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        ),
        sa.Column(
            "version_id",
            sa.Integer(),
            sa.ForeignKey("version.version_id", ondelete="CASCADE"),
            index=True,
        ),
        sa.Column("order_number", sa.Integer(), nullable=False),
        sa.Column("note_type", sa.String(), nullable=False),
        sa.Column("heading", sa.String()),
        sa.Column("content_str", sa.String()),
    )


def downgrade() -> None:
    op.drop_table("usc_note")
    op.drop_index("ix_usc_section_version_ident", table_name="usc_section")
    op.drop_column("usc_section", "occurrence")
    op.drop_column("usc_section", "notes_hash")
    op.drop_column("usc_section", "content_hash")
    op.drop_constraint("usc_release_release_point_key", "usc_release")
    op.drop_column("usc_release", "parser_version")
    op.drop_column("usc_release", "completed_at")
    op.drop_column("usc_release", "law_number")
    op.drop_column("usc_release", "congress")
    op.drop_column("usc_release", "release_point")
