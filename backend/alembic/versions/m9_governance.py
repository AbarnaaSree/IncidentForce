"""Add M9 users, teams, governance records and resource ownership."""
from alembic import op
from sqlalchemy import Column, String, inspect

revision = "m9_governance"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # This first migration is additive and compatible with databases created by
    # the pre-Alembic create_all() application. Existing rows stay in place.
    from backend.app.database import Base
    from backend.app import models  # noqa: F401
    bind = op.get_bind()
    before = set(inspect(bind).get_table_names())
    Base.metadata.create_all(bind=bind, checkfirst=True)
    for table in ("incidents", "agent_sessions", "websites"):
        if table in before and "team_id" not in {c["name"] for c in inspect(bind).get_columns(table)}:
            with op.batch_alter_table(table) as batch:
                batch.add_column(Column("team_id", String(), nullable=True))
                batch.create_foreign_key(f"fk_{table}_team_id_teams", "teams", ["team_id"], ["id"])
            op.create_index(f"ix_{table}_team_id", table, ["team_id"])

def downgrade():
    # M9 governance data is intentionally retained; downgrade would discard
    # authentication and audit history and is therefore not destructive.
    pass
