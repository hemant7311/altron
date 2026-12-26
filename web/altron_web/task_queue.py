"""Durable, fail-closed local task queue.

No connected-platform calls. Workers may process only allowlisted local tasks;
anything involving messaging, publication or applications needs separate authorized adapters.
"""
import json
import sqlite3
import secrets
from datetime import datetime, timedelta, timezone

ALLOWED = {'draft_review', 'source_triage', 'research_feed_sync'}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def install(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_type TEXT NOT NULL,
          payload TEXT NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('PENDING','RUNNING','COMPLETED','FAILED')),
          priority INTEGER NOT NULL DEFAULT 0,
          attempt INTEGER NOT NULL DEFAULT 0,
          max_attempts INTEGER NOT NULL DEFAULT 3,
          available_at TEXT NOT NULL,
          lease_until TEXT,
          lease_token TEXT,
          result TEXT,
          error TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          unique_key TEXT UNIQUE
        );
        CREATE INDEX IF NOT EXISTS tasks_ready ON tasks(state,available_at,priority,id);
    ''')
    columns = {row[1] for row in conn.execute('PRAGMA table_info(tasks)')}
    if 'lease_token' not in columns:
        conn.execute('ALTER TABLE tasks ADD COLUMN lease_token TEXT')


def enqueue(conn, task_type, payload, priority=0, unique_key=None):
    if task_type not in ALLOWED:
        raise ValueError('Unsupported task type')
    if not isinstance(payload, dict):
        raise ValueError('Task payload must be an object')
    if task_type == 'research_feed_sync':
        from . import trending
        if set(payload) != {'source_key'} or payload['source_key'] not in trending.SOURCES:
            raise ValueError('Only allowlisted publisher feed keys can be synced')
    if not (-10 <= priority <= 10):
        raise ValueError('Priority outside accepted range')
    timestamp = utc_now()
    try:
        cursor = conn.execute('''INSERT INTO tasks
          (task_type,payload,state,priority,available_at,created_at,updated_at,unique_key)
          VALUES (?,?,?,?,?,?,?,?)''',
          (task_type, json.dumps(payload), 'PENDING', priority, timestamp,timestamp,timestamp,unique_key))
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        if unique_key is None:
            raise
        result = conn.execute('SELECT id FROM tasks WHERE unique_key=?',(unique_key,)).fetchone()
        if result is None:
            raise
        return result[0]


def claim(conn, lease_seconds=120):
    if not (5 <= lease_seconds <= 3600):
        raise ValueError('Invalid lease')
    timestamp = utc_now()
    lease_until = (datetime.now(timezone.utc)+timedelta(seconds=lease_seconds)).isoformat()
    conn.execute('BEGIN IMMEDIATE')
    # Crashed workers must not receive unlimited retries.
    conn.execute('''UPDATE tasks SET state='FAILED',lease_until=NULL,lease_token=NULL,
                   error='LEASE_RETRY_EXHAUSTED',updated_at=?
                   WHERE state='RUNNING' AND lease_until <= ? AND attempt >= max_attempts''',
                 (timestamp,timestamp))
    conn.execute('''UPDATE tasks SET state='PENDING',lease_until=NULL,lease_token=NULL,updated_at=?
                   WHERE state='RUNNING' AND lease_until <= ? AND attempt < max_attempts''',
                 (timestamp,timestamp))
    row=conn.execute('''SELECT * FROM tasks WHERE state='PENDING' AND available_at<=?
                        AND attempt < max_attempts ORDER BY priority DESC,id LIMIT 1''',
                     (timestamp,)).fetchone()
    if row is None:
        return None
    nonce = secrets.token_urlsafe(24)
    conn.execute('''UPDATE tasks SET state='RUNNING',attempt=attempt+1,
                   lease_until=?,lease_token=?,updated_at=? WHERE id=?''',
                 (lease_until,nonce,timestamp,row['id']))
    claimed=dict(row)
    claimed.update({'attempt':row['attempt']+1,'state':'RUNNING',
                    'lease_until':lease_until,'lease_token':nonce})
    return claimed


def finish(conn, task_id, result=None, error=None, retry_seconds=30, lease_token=None):
    if not lease_token:
        raise ValueError('Lease token required')
    timestamp=utc_now()
    row=conn.execute('''SELECT attempt,max_attempts FROM tasks WHERE id=?
                       AND state='RUNNING' AND lease_token=? AND lease_until>?''',
                     (task_id,lease_token,timestamp)).fetchone()
    if row is None:
        raise ValueError('Expired or no longer owned task lease')
    if error is None:
        conn.execute('''UPDATE tasks SET state='COMPLETED',result=?,error=NULL,
                       lease_until=NULL,lease_token=NULL,updated_at=?
                       WHERE id=? AND state='RUNNING' AND lease_token=? AND lease_until>?''',
                     (json.dumps(result if result is not None else {}),timestamp,task_id,lease_token,timestamp))
    else:
        retry=row['attempt'] < row['max_attempts']
        next_at=(datetime.now(timezone.utc)+timedelta(seconds=retry_seconds)).isoformat()
        conn.execute('''UPDATE tasks SET state=?,error=?,available_at=?,
                       lease_until=NULL,lease_token=NULL,updated_at=?
                       WHERE id=? AND state='RUNNING' AND lease_token=? AND lease_until>?''',
                     ('PENDING' if retry else 'FAILED',str(error)[:400],next_at,timestamp,task_id,lease_token,timestamp))


def execute_local(task):
    """Only triages records; never verifies external facts or sends anything."""
    payload = json.loads(task['payload'])
    if task['task_type'] == 'draft_review':
        if not isinstance(payload.get('draft_id'), int) or payload['draft_id'] < 1:
            raise ValueError('Valid draft ID required')
        return {'draft_id': payload['draft_id'], 'review_status': 'NEEDS_HUMAN_REVIEW', 'published': False}
    if task['task_type'] == 'source_triage':
        url = payload.get('url','')
        if not isinstance(url,str) or not url.startswith('https://'):
            raise ValueError('HTTPS source required')
        return {'url': url, 'review_status': 'UNVERIFIED', 'fetched': False}
    raise ValueError('Unsupported task type')


def process_one(conn):
    task = claim(conn)
    if task is None:
        return None
    try:
        result = execute_local(task)
        finish(conn, task['id'], result=result, lease_token=task['lease_token'])
    except Exception as exc:
        finish(conn, task['id'],error=str(exc), lease_token=task['lease_token'])
    return task['id']
