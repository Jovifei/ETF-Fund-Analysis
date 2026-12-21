"""Fixed PostgreSQL aggregate probe. Execute inside the exact API container.

Only aggregate metadata is emitted. This file takes no arguments or SQL input.
"""
import json
from datetime import datetime, timezone

from sqlalchemy import text

TABLES = (
    "daily_bars", "quote_snapshots", "indicator_snapshots", "forecast_snapshots",
    "sector_snapshots", "support_resistance_snapshots", "market_context_snapshots",
    "market_bars", "decision_board_snapshots", "signal_snapshots",
    "chan_research_observations", "chan_structure_revisions",
    "chan_observed_transitions", "chan_research_stream_heads",
)


def capture(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("postgresql_required")
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        connection.execute(text("SET LOCAL statement_timeout = '5s'"))
        scalar = lambda statement: connection.execute(text(statement)).scalar_one()
        readonly = scalar("SHOW transaction_read_only")
        isolation = scalar("SHOW transaction_isolation")
        if readonly != "on" or isolation != "repeatable read":
            raise ValueError("read_only_repeatable_read_required")
        oid = scalar("SELECT oid FROM pg_database WHERE datname = current_database()")
        started = scalar("SELECT pg_postmaster_start_time()")
        reset = scalar("SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()")
        heads = list(connection.execute(text("SELECT version_num FROM public.alembic_version ORDER BY version_num")).scalars())
        rows = []
        for name in TABLES:
            count = scalar('SELECT count(*) FROM public."' + name + '"')
            stats = connection.execute(text(
                "SELECT n_tup_ins, n_tup_upd, n_tup_del, pg_relation_size(relid), "
                "pg_total_relation_size(relid) FROM pg_stat_user_tables "
                "WHERE schemaname = 'public' AND relname = :name"), {"name": name}).one()
            values = (count, *stats)
            if len(values) != 6 or any(type(value) is not int or value < 0 for value in values):
                raise ValueError("invalid_metric")
            rows.append(dict(zip(("table_name", "exact_count", "n_tup_ins", "n_tup_upd", "n_tup_del", "heap_bytes", "total_bytes"), (name, *values))))
        return {"captured_at": datetime.now(timezone.utc).isoformat(), "transaction_read_only": readonly,
                "transaction_isolation": isolation, "database_oid": str(oid), "server_start": started.isoformat(),
                "stats_reset": reset.isoformat() if reset is not None else None,
                "schema_heads": heads, "tables": rows}


if __name__ == "__main__":
    try:
        import sys
        if len(sys.argv) != 1:
            raise ValueError("arguments_not_allowed")
        from app.db.session import get_engine
        print(json.dumps(capture(get_engine()), allow_nan=False))
    except Exception:
        print('{"state":"UNKNOWN","reason":"read_only_capture_failed"}')
        raise SystemExit(1)
