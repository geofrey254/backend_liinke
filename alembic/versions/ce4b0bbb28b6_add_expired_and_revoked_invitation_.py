"""add expired and revoked invitation statuses

Revision ID: ce4b0bbb28b6
Revises: 91e1332aaafe
Create Date: 2026-12-12 22:14:40.805393

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ce4b0bbb28b6"
down_revision: str | Sequence[str] | None = "91e1332aaafe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        ALTER TYPE invitationstatus
        ADD VALUE IF NOT EXISTS 'EXPIRED'
    """)

    op.execute("""
        ALTER TYPE invitationstatus
        ADD VALUE IF NOT EXISTS 'REVOKED'
    """)


def downgrade() -> None:
    # PostgreSQL does not support safely removing individual
    # enum values using ALTER TYPE.
    pass
