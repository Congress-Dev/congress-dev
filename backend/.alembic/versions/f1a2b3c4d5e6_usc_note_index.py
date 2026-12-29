"""Find the notes of a title itself without reading those of every release

Revision ID: f1a2b3c4d5e6
Revises: e0f1a2b3c4d5
Create Date: 2026-12-29 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "e0f1a2b3c4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_usc_note_chapter_section", "usc_note", ["usc_chapter_id", "usc_section_id"]
    )
    op.drop_index("ix_usc_note_usc_chapter_id", table_name="usc_note")


def downgrade() -> None:
    op.create_index("ix_usc_note_usc_chapter_id", "usc_note", ["usc_chapter_id"])
    op.drop_index("ix_usc_note_chapter_section", table_name="usc_note")
