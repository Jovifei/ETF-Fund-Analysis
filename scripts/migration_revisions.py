"""Resolve the checked-out migrations without opening an application database."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from alembic.config import Config
from alembic.script import Script, ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]


def current_revision() -> Script:
    config = Config(str(ROOT / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'backend/alembic').replace('%', '%%'))
    graph = ScriptDirectory.from_config(config)
    heads = graph.get_heads()
    if len(heads) != 1:
        raise ValueError('Expected exactly one Alembic head')
    return graph.get_revision(heads[0])


def rehearsal_pair() -> tuple[str, str]:
    head = current_revision()
    if not isinstance(head.down_revision, str) or not head.down_revision:
        raise ValueError('Downgrade drill requires a single direct predecessor')
    return head.revision, head.down_revision


def sqlite_at_head(database: Path) -> bool:
    expected = current_revision().revision
    try:
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
            rows = db.execute('SELECT version_num FROM alembic_version LIMIT 2').fetchall()
    except sqlite3.Error:
        return False
    return rows == [(expected,)]


if __name__ == '__main__':
    print(*rehearsal_pair())
