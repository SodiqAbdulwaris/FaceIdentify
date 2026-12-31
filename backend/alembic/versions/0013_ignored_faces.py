"""a face can be ignored: `representations.ignored_at`

Owner decision 2026-12-31 (Faces to name): a face nobody wants to name can be put aside, and put
back. `ignored_at` (nullable UTC) says when; NULL, as for every existing row, is a face that is not
ignored. It only hides the face from Faces to name: it is still kept and searched.

A nullable column with no check can be added in place, so no table is recreated and no row is
touched. A downgrade drops the column and with it which faces were ignored; the downgrade guard
refuses that while the library holds data.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import backend.infrastructure.db.types
from backend.infrastructure.db.downgrade_guard import require_destructive_downgrade_allowed

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "representations",
        sa.Column("ignored_at", backend.infrastructure.db.types.UTCDateTime(), nullable=True),
    )


def downgrade() -> None:
    require_destructive_downgrade_allowed(op.get_bind())
    op.drop_column("representations", "ignored_at")
