"""enable postgis extension

Revision ID: 0001
Revises:
Create Date: 2026-12-08 00:00:00

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The postgis/postgis image already enables this in POSTGRES_DB; this makes
    # migrations self-sufficient against any plain PostgreSQL + PostGIS install.
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")


def downgrade() -> None:
    # Never drop PostGIS: geometry columns of other databases/schemas may depend on it.
    pass
