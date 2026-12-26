"""Persistent owner login throttling and session maintenance (local SQLite).

No raw IP addresses or passwords are written to this table.  Database writes
are atomic across server processes sharing the same private SQLite file.
"""
import hashlib
import ipaddress
import sqlite3
from datetime import datetime, timedelta, timezone

WINDOW = timedelta(minutes=10)
MAX_FAILURES = 5


def utcnow():
    return datetime.now(timezone.utc)


def install(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS auth_failures (
        client_key TEXT PRIMARY KEY,
        window_start TEXT NOT NULL,
        failures INTEGER NOT NULL DEFAULT 0,
        blocked_until TEXT
    )''')
    conn.execute('''CREATE INDEX IF NOT EXISTS auth_failures_expires ON auth_failures(window_start)''')


def client_key(peer):
    # Never trust X-Forwarded-For directly. Trusted proxy may rewrite request.client.
    peer = str(peer or 'unknown')
    try:
        peer = ipaddress.ip_address(peer).compressed
    except ValueError:
        peer = peer[:128]
    return hashlib.sha256(('altron-auth-v23:' + peer).encode()).hexdigest()


def _parse(text):
    try:
        value = datetime.fromisoformat(text)
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)


def is_blocked(conn, peer, moment=None):
    moment = moment or utcnow()
    row = conn.execute('SELECT window_start,failures,blocked_until FROM auth_failures WHERE client_key=?',
                       (client_key(peer),)).fetchone()
    if not row:
        return False
    if row['blocked_until'] and _parse(row['blocked_until']) > moment:
        return True
    return (moment - _parse(row['window_start']) < WINDOW and row['failures'] >= MAX_FAILURES)


def failure(conn, peer, moment=None):
    """Atomic failure accounting; caller commits even when returning an HTTP error."""
    moment = moment or utcnow()
    key = client_key(peer)
    conn.execute('BEGIN IMMEDIATE')
    row = conn.execute('SELECT window_start,failures,blocked_until FROM auth_failures WHERE client_key=?',
                       (key,)).fetchone()
    if row and row['blocked_until'] and _parse(row['blocked_until']) > moment:
        return True
    failures = row['failures']+1 if row and moment-_parse(row['window_start']) < WINDOW else 1
    until = (moment + WINDOW).isoformat() if failures >= MAX_FAILURES else None
    conn.execute('''INSERT INTO auth_failures(client_key,window_start,failures,blocked_until)
      VALUES(?,?,?,?) ON CONFLICT(client_key) DO UPDATE SET
      window_start=excluded.window_start,failures=excluded.failures,blocked_until=excluded.blocked_until''',
      (key, moment.isoformat(), failures, until))
    return failures >= MAX_FAILURES


def success(conn, peer):
    conn.execute('DELETE FROM auth_failures WHERE client_key=?', (client_key(peer),))


def cleanup(conn, moment=None):
    moment = moment or utcnow()
    conn.execute('DELETE FROM sessions WHERE expires <= ?', (moment.isoformat(),))
    conn.execute('DELETE FROM auth_failures WHERE window_start < ? AND '
                 '(blocked_until IS NULL OR blocked_until <= ?)',
                 ((moment - WINDOW).isoformat(), moment.isoformat()))


def status(conn, moment=None):
    moment = moment or utcnow()
    return {
        'active_sessions': conn.execute('SELECT COUNT(*) FROM sessions WHERE expires > ?', (moment.isoformat(),)).fetchone()[0],
        'recent_login_limiters': conn.execute('SELECT COUNT(*) FROM auth_failures WHERE window_start >= ?',
                                             ((moment-WINDOW).isoformat(),)).fetchone()[0],
        'persistent_rate_limit': True,
    }
