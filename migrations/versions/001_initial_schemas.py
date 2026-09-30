"""Migration initiale — création des schémas et tables PostgreSQL TESS."""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import op
import sqlalchemy as sa

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.database.base import ALL_SCHEMAS, Base  # noqa: E402
from core.database import models  # noqa: E402, F401

revision = "001_initial_schemas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Crée les schémas PostgreSQL puis toutes les tables ORM."""
    for schema in ALL_SCHEMAS:
        op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    """Supprime toutes les tables puis les schémas (ordre inverse des FK internes)."""
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)

    for schema in reversed(ALL_SCHEMAS):
        op.execute(sa.text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
