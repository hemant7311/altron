"""Offline, read-only disaster recovery drill for ALTRON SQLite databases.

Proves a consistent copy can be restored to a temporary isolated database,
without replacing or altering the production source. Does NOT restore media.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def _open_read_only(path: Path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Database must be an existing non-symlink file')
    return sqlite3.connect(f'{path.resolve(strict=True).as_uri()}?mode=ro',uri=True)


def _signature(connection: sqlite3.Connection):
    if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise ValueError('Database integrity check failed')
    schema = connection.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
    # Do not return private table values, email addresses, application bodies or tokens.
    tables = [name for kind,name,_ in schema if kind=='table']
    counts = {}
    for name in tables:
        quoted = '"'+name.replace('"','""')+'"'
        counts[name] = connection.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0]
    return {'schema_sha256':hashlib.sha256(json.dumps(schema,default=str).encode()).hexdigest(),
            'tables':len(tables), 'row_counts':counts}


def run_drill(db_path: str | Path):
    """Snapshot and restore into temporary private storage; do not change source."""
    path = Path(db_path).expanduser()
    with tempfile.TemporaryDirectory(prefix='altron-v25-recovery-') as scratch:
        temp=Path(scratch)
        temp.chmod(0o700)
        snapshot = temp/'snapshot.sqlite3'
        restored = temp/'restored.sqlite3'
        with _open_read_only(path) as source, sqlite3.connect(snapshot) as destination:
            source.backup(destination)
        with sqlite3.connect(snapshot) as source:
            before = _signature(source)
            with sqlite3.connect(restored) as target:
                source.backup(target)
        with sqlite3.connect(restored) as target:
            after = _signature(target)
        if before != after:
            raise ValueError('Recovery drill verification failed')
        return {'isolated_restore_verified':True, 'sqlite_integrity':'ok',
                'schema_sha256':before['schema_sha256'],
                'table_count':before['tables'], 'table_row_counts':before['row_counts'],
                'source_modified':False, 'media_files_restored':False,
                'warning':'Media/asset folders and live provider credentials require separate encrypted backups.'}


def main(argv=None):
    parser=argparse.ArgumentParser(description='Read-only ALTRON disaster recovery drill')
    parser.add_argument('--database',default=os.environ.get('ALTRON_DATA_DIR','./altron_private_data')+'/control_center.sqlite3')
    args=parser.parse_args(argv)
    try:
        print(json.dumps(run_drill(args.database),indent=2))
        return 0
    except (ValueError,sqlite3.DatabaseError,OSError) as exc:
        print(json.dumps({'isolated_restore_verified':False,'error_type':type(exc).__name__}))
        return 1


if __name__=='__main__':
    raise SystemExit(main())
