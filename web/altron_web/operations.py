"""Deployment checks and private worker heartbeat.

No external provider actions, no personal data, and no secrets in results.
These checks support operations; they are NOT a security certification.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

HEARTBEAT_STALE_AFTER = timedelta(seconds=90)


def utcnow():
    return datetime.now(timezone.utc)


def install(conn: sqlite3.Connection):
    conn.execute('''CREATE TABLE IF NOT EXISTS worker_heartbeats (
        worker_id TEXT PRIMARY KEY,
        last_seen TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('STARTED','RUNNING','STOPPED'))
    )''')


def heartbeat(conn: sqlite3.Connection, worker_id: str, state='RUNNING', moment=None):
    if not re.fullmatch(r'[a-f0-9]{32}', worker_id):
        raise ValueError('Invalid worker identifier')
    if state not in ('STARTED', 'RUNNING', 'STOPPED'):
        raise ValueError('Invalid worker state')
    moment = moment or utcnow()
    conn.execute('''INSERT INTO worker_heartbeats(worker_id,last_seen,state) VALUES(?,?,?)
        ON CONFLICT(worker_id) DO UPDATE SET last_seen=excluded.last_seen,state=excluded.state''',
        (worker_id, moment.isoformat(), state))


def worker_status(conn: sqlite3.Connection, moment=None):
    moment = moment or utcnow()
    cutoff = (moment - HEARTBEAT_STALE_AFTER).isoformat()
    current = conn.execute('''SELECT COUNT(*) FROM worker_heartbeats WHERE last_seen>=? AND state IN ('STARTED','RUNNING')''',
                           (cutoff,)).fetchone()[0]
    last = conn.execute('SELECT MAX(last_seen) FROM worker_heartbeats').fetchone()[0]
    return {'online': bool(current), 'active_workers': current, 'last_heartbeat_utc': last,
            'stale_after_seconds': int(HEARTBEAT_STALE_AFTER.total_seconds())}


def prune(conn: sqlite3.Connection, moment=None):
    moment = moment or utcnow()
    cutoff = (moment - timedelta(days=7)).isoformat()
    return conn.execute('DELETE FROM worker_heartbeats WHERE last_seen < ?', (cutoff,)).rowcount


def origin_is_https(value: str):
    if not value or any(x in value for x in '\r\n\t '):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == 'https' and bool(url.hostname)
                and url.username is None and url.password is None
                and url.path == '' and not url.query and not url.fragment
                and url.port in (None, 443))
    except ValueError:
        return False


def inspect_configuration(environ=None, data_dir=None):
    """Pure-ish preflight that reports only check names and safe outcomes."""
    env = dict(os.environ if environ is None else environ)
    problems, warnings = [], []
    if env.get('ALTRON_SECURE_COOKIES') != '1':
        problems.append('ALTRON_SECURE_COOKIES must be 1 for HTTPS deployment')
    if not origin_is_https(env.get('ALTRON_ORIGIN', '')) or env.get('ALTRON_ORIGIN','').endswith('.example'):
        problems.append('ALTRON_ORIGIN must be one HTTPS origin without a URL path')
    configured = data_dir or env.get('ALTRON_DATA_DIR')
    if not configured:
        problems.append('ALTRON_DATA_DIR must point to persistent private storage')
    else:
        root = Path(configured).expanduser()
        if root.is_symlink():
            problems.append('ALTRON_DATA_DIR must not be a symlink')
        elif not root.exists() or not root.is_dir():
            problems.append('ALTRON_DATA_DIR must exist and be a directory')
        elif not os.access(root, os.W_OK):
            problems.append('ALTRON_DATA_DIR must be writable')
        elif os.name == 'posix' and root.stat().st_mode & 0o077:
            problems.append('ALTRON_DATA_DIR must be private (0700)')
        db_path = root / 'control_center.sqlite3'
        if db_path.is_symlink():
            problems.append('Database file must not be a symlink')
            setup_done = False
        elif db_path.is_file():
            try:
                with sqlite3.connect(f'{db_path.resolve().as_uri()}?mode=ro',uri=True) as db:
                    if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        problems.append('SQLite database integrity failed')
                    setup_done = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin'").fetchone()
                                      and db.execute('SELECT 1 FROM admin WHERE id=1').fetchone())
            except sqlite3.Error:
                problems.append('SQLite database could not be inspected')
                setup_done = False
        else:
            setup_done = False
        if setup_done and env.get('ALTRON_SETUP_TOKEN'):
            warnings.append('Remove ALTRON_SETUP_TOKEN after initial admin setup')
        if not setup_done and (len(env.get('ALTRON_SETUP_TOKEN','')) < 32 or len(set(env.get('ALTRON_SETUP_TOKEN',''))) < 12 or env.get('ALTRON_SETUP_TOKEN','').startswith('REPLACE_')):
            problems.append('Before initial setup, provide a random ALTRON_SETUP_TOKEN of at least 32 characters')
    return {'ready': not problems, 'problems': problems, 'warnings': warnings,
            'note': 'Local configuration check only; TLS, proxy and external providers not verified'}
