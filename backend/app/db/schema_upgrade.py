"""
Small, idempotent upgrades for databases created by an earlier version.

`data/init.sql` only creates missing tables, so new columns on existing tables are added here.
Runs at API start-up; safe to run any number of times.
"""
from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# (table, column, SQL type)
_ADDED_COLUMNS = [
    ("jump_sessions", "stipend_credit_json", "TEXT"),
    ("ai_sessions", "run_json", "TEXT"),
]


def ensure_schema(engine: Engine) -> list[str]:
    """Add any missing columns. Returns the list of changes made."""
    changes: list[str] = []
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table, column, sql_type in _ADDED_COLUMNS:
        if table not in tables:
            continue                      # fresh database: init.sql / create_all makes it complete
        if column in {c["name"] for c in insp.get_columns(table)}:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
        changes.append(f"{table}.{column}")
        logger.info("Schema upgrade: added %s.%s", table, column)
    return changes
