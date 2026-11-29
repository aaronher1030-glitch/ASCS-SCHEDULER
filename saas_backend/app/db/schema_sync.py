"""
saas_backend/app/db/schema_sync.py

Lightweight schema reconciler for development SQLite databases.

`Base.metadata.create_all()` creates missing tables but never alters existing
ones. Because SCAS ships as a desktop app with a long-lived ``scas.db``, a model
change would otherwise make every query fail with "no such column".

This module adds missing columns in place (SQLite ``ALTER TABLE ADD COLUMN``)
and rebuilds the two ephemeral job tables when their shape is from an older
revision. It is safe to run on every startup and is a no-op on a current schema.

Alembic (migrations/versions/0004_*.py) remains the source of truth for
PostgreSQL deployments.
"""
from __future__ import annotations

import json
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.db.database import Base

logger = logging.getLogger(__name__)

# Tables whose old shape cannot be patched with ADD COLUMN (primary-key type
# changed / columns renamed). They only hold transient job records.
REBUILD_TABLES = {"build_jobs", "schedule_versions"}
REBUILD_MARKERS = {
    "build_jobs": {"request_json", "result_json", "error_msg"},
    "schedule_versions": {"version_number", "schedule_data"},
}


def _literal_default(column) -> str | None:
    """Return a SQL literal for a column default, or None."""
    default = column.default
    if default is not None and getattr(default, "is_scalar", False):
        value = default.arg
    else:
        value = None

    if value is None and column.server_default is not None:
        value = getattr(column.server_default, "arg", None)

    if callable(value):
        try:
            value = value()
        except Exception:  # noqa: BLE001
            value = None

    if value is None:
        # Sensible fallbacks for NOT NULL columns added to a populated table.
        if column.nullable:
            return None
        type_name = column.type.__class__.__name__.lower()
        if "bool" in type_name:
            return "0"
        if "int" in type_name:
            return "0"
        if "json" in type_name or "text" in type_name:
            return "'[]'" if "json" in type_name else "''"
        return "''"

    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, dict)):
        return "'" + json.dumps(value).replace("'", "''") + "'"
    return "'" + str(value).replace("'", "''") + "'"


def _rebuild(engine: Engine, table_name: str) -> None:
    table = Base.metadata.tables[table_name]
    with engine.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
    table.create(bind=engine)
    logger.warning("Rebuilt stale table '%s' (old revision shape).", table_name)


def sync_schema(engine: Engine) -> list[str]:
    """Reconcile the live database with the ORM metadata. Returns actions taken."""
    actions: list[str] = []
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())

    # 1. Rebuild tables whose old shape is incompatible.
    for table_name in REBUILD_TABLES:
        if table_name not in existing:
            continue
        live_cols = {c["name"] for c in inspector.get_columns(table_name)}
        if live_cols & REBUILD_MARKERS[table_name]:
            _rebuild(engine, table_name)
            actions.append(f"rebuilt {table_name}")

    # 2. Add missing columns on every existing mapped table.
    inspector = inspect(engine)
    for table_name, table in Base.metadata.tables.items():
        if table_name not in existing:
            continue
        live_cols = {c["name"] for c in inspector.get_columns(table_name)}
        for column in table.columns:
            if column.name in live_cols:
                continue
            col_type = column.type.compile(dialect=engine.dialect)
            ddl = f'ALTER TABLE {table_name} ADD COLUMN "{column.name}" {col_type}'
            if not column.nullable:
                default = _literal_default(column)
                ddl += f" DEFAULT {default}" if default is not None else ""
            with engine.begin() as conn:
                conn.execute(text(ddl))
            actions.append(f"added {table_name}.{column.name}")

    if actions:
        logger.info("Schema sync: %s", "; ".join(actions))
    return actions
