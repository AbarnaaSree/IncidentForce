"""Scope incident deduplication to teams and support personal notifications.

This revision follows m9_governance and deliberately uses explicit operations.
"""
from alembic import op
from sqlalchemy import Column, DateTime, ForeignKey, String, func, inspect


revision = "m9_tenant_dedupe"
down_revision = "m9_governance"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)

    # Old installations had either SQLAlchemy's named unique index or an
    # unnamed SQLite UNIQUE constraint on incidents.fingerprint. Remove both
    # forms while preserving every incident row.
    indexes = {item["name"]: item for item in inspector.get_indexes("incidents") if item.get("name")}
    old_fingerprint_index = indexes.get("ix_incidents_fingerprint")
    if old_fingerprint_index and old_fingerprint_index.get("unique"):
        op.drop_index("ix_incidents_fingerprint", table_name="incidents")

    unique_fingerprint = [
        item for item in inspector.get_unique_constraints("incidents")
        if item.get("column_names") == ["fingerprint"]
    ]
    if unique_fingerprint:
        # Naming convention gives an addressable name to legacy SQLite
        # constraints which were created without an explicit constraint name.
        with op.batch_alter_table(
            "incidents",
            naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"},
        ) as batch:
            for constraint in unique_fingerprint:
                batch.drop_constraint(constraint.get("name") or "uq_incidents_fingerprint", type_="unique")

    indexes = {item["name"]: item for item in inspect(bind).get_indexes("incidents") if item.get("name")}
    if "ix_incidents_fingerprint" not in indexes:
        op.create_index("ix_incidents_fingerprint", "incidents", ["fingerprint"], unique=False)
    if "uq_incidents_team_fingerprint" not in indexes:
        op.create_index("uq_incidents_team_fingerprint", "incidents", ["team_id", "fingerprint"], unique=True)

    # Existing team notifications remain intact. Personal notifications use a
    # NULL team_id and are visible only to their recipient.
    notification_columns = {column["name"]: column for column in inspect(bind).get_columns("notifications")}
    if not notification_columns["team_id"].get("nullable", False):
        with op.batch_alter_table("notifications") as batch:
            batch.alter_column("team_id", existing_type=String(), nullable=True)

    # The earlier M9 revision used a global IdempotencyKey primary key. Keep
    # that legacy table for replay compatibility and write new keys to this
    # tenant-scoped table instead.
    if "team_idempotency_keys" not in inspect(bind).get_table_names():
        op.create_table(
            "team_idempotency_keys",
            Column("team_id", String(), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True),
            Column("key", String(), primary_key=True),
            Column("incident_id", String(), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
            Column("created_at", DateTime(), server_default=func.now(), nullable=False),
        )
        op.create_index("ix_team_idempotency_keys_incident_id", "team_idempotency_keys", ["incident_id"])


def downgrade():
    # This revision changes uniqueness semantics and introduces tenant-scoped
    # idempotency records. A safe downgrade would need to reconcile collisions
    # across teams, so it is intentionally irreversible.
    raise RuntimeError("m9_tenant_dedupe is irreversible; restore a backup to roll back")
