"""V10 Facebook Page text-post adapter: explicit consent, no automatic retries.

A successful POST alone is NOT publication verification. This module requires
an exact read-back of the provider's generated post id. Credentials reside in
the process environment only. V9 draft/research data is preserved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from urllib.parse import urlencode, quote

MAX_PROVIDER_RESPONSE = 65_536
ALLOWED_FB_GRAPH_VERSIONS = {'v26.0', 'v27.0'}


class PublicationError(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def capabilities(environ=None):
    environ = environ if environ is not None else os.environ
    page_id = environ.get('ALTRON_FB_PAGE_ID', '')
    token = environ.get('ALTRON_FB_PAGE_ACCESS_TOKEN', '')
    version = environ.get('ALTRON_FB_GRAPH_VERSION', 'v27.0')
    enabled = bool(re.fullmatch(r'[0-9]{3,30}', page_id) and len(token) >= 30 and
                   '\n' not in token and '\r' not in token and version in ALLOWED_FB_GRAPH_VERSIONS)
    return {'facebook_page_text_enabled': enabled, 'other_platforms_enabled': False,
            'requires_explicit_consent': True, 'automatic_retries': False}


def install(conn):
    conn.executescript('''
      CREATE TABLE IF NOT EXISTS social_deliveries (
        draft_id INTEGER PRIMARY KEY REFERENCES drafts(id),
        platform TEXT NOT NULL CHECK(platform='Facebook'),
        content_digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('AUTHORIZED','CANCELLED','SENDING',
                       'PUBLISHED_VERIFIED','OUTCOME_UNKNOWN')),
        provider_post_id TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        error_code TEXT NOT NULL DEFAULT ''
      );
      CREATE TABLE IF NOT EXISTS social_delivery_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INTEGER NOT NULL,
        event TEXT NOT NULL, at TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT ''
      );
    ''')


def digest(draft):
    blob = json.dumps({key: draft[key] for key in ('platform','title','body','source_url')},
                      ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


def _draft(conn, draft_id):
    row = conn.execute('SELECT * FROM drafts WHERE id=?', (draft_id,)).fetchone()
    if row is None:
        raise PublicationError('Draft not found')
    return row


def _validate_draft(conn, draft):
    if draft['platform'] != 'Facebook':
        raise PublicationError('Only Facebook Page text posts are supported in V10')
    if draft['state'] != 'APPROVED':
        raise PublicationError('Owner-approved content draft required')
    body = draft['body'].strip()
    if not (20 <= len(body) <= 5000):
        raise PublicationError('Facebook post body must be between 20 and 5000 characters')
    if any(marker in body.lower() for marker in
           ('editorial reminder:', 'check every claim and add original commentary',
            'reel / carousel draft', 'video outline — not a rendered video')):
        raise PublicationError('Remove internal drafting instructions before publishing')
    if not draft['source_url'] or draft['source_url'] not in body:
        raise PublicationError('Include the original source URL in the final post')
    article = conn.execute('''SELECT id FROM research_articles WHERE url=? AND
                          editorial_status='EDITOR_REVIEWED' LIMIT 1''', (draft['source_url'],)).fetchone()
    if not article:
        raise PublicationError('Editorially reviewed publisher source is required')
    return body


def _event(conn, draft_id, event, detail=''):
    conn.execute('''INSERT INTO social_delivery_events(draft_id,event,at,detail)
                    VALUES (?,?,?,?)''', (draft_id,event,timestamp(),detail))


def list_deliveries(conn):
    return [dict(row) for row in conn.execute('''SELECT draft_id,platform,state,
                   provider_post_id,created_at,updated_at,error_code
                   FROM social_deliveries ORDER BY created_at DESC LIMIT 100''')]


def events(conn, draft_id):
    _draft(conn, draft_id)
    return [dict(row) for row in conn.execute('''SELECT event,at,detail FROM social_delivery_events
                                                WHERE draft_id=? ORDER BY id''', (draft_id,))]


def count_verified(conn):
    return conn.execute("SELECT COUNT(*) FROM social_deliveries WHERE state='PUBLISHED_VERIFIED'").fetchone()[0]


def authorize(conn, draft_id, fact_checked, rights_checked, send_consent):
    if (fact_checked, rights_checked, send_consent) != (True, True, True):
        raise PublicationError('All three explicit owner confirmations are required')
    draft = _draft(conn, draft_id)
    _validate_draft(conn, draft)
    existing = conn.execute('SELECT state FROM social_deliveries WHERE draft_id=?', (draft_id,)).fetchone()
    if existing and existing['state'] not in ('CANCELLED',):
        raise PublicationError('Delivery already authorized or attempted; cannot duplicate')
    stamp = timestamp()
    if existing:
        conn.execute('''UPDATE social_deliveries SET state='AUTHORIZED',content_digest=?,
                        updated_at=?, error_code='' WHERE draft_id=?''', (digest(draft),stamp,draft_id))
    else:
        conn.execute('''INSERT INTO social_deliveries
                 (draft_id,platform,content_digest,state,created_at,updated_at)
                 VALUES (?,'Facebook',?,'AUTHORIZED',?,?)''',(draft_id,digest(draft),stamp,stamp))
    _event(conn,draft_id,'AUTHORIZED_BY_OWNER')
    return {'draft_id':draft_id,'state':'AUTHORIZED','externally_published':False}


def cancel(conn,draft_id):
    row=conn.execute("SELECT state FROM social_deliveries WHERE draft_id=?",(draft_id,)).fetchone()
    if not row or row['state']!='AUTHORIZED':
        raise PublicationError('Only unsent authorizations can be canceled')
    conn.execute("UPDATE social_deliveries SET state='CANCELLED',updated_at=? WHERE draft_id=?",
                 (timestamp(),draft_id))
    _event(conn,draft_id,'CANCELLED_BEFORE_SEND')
    return {'draft_id':draft_id,'state':'CANCELLED','externally_published':False}


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request(method, url, token, params=None):
    """Provider transport; injectable in tests, never forwards redirects or tokens in URLs."""
    if not url.startswith('https://graph.facebook.com/'):
        raise PublicationError('Provider origin not allowed')
    data = urlencode(params).encode('utf-8') if params is not None else None
    request=Request(url, method=method, data=data,
                    headers={'Authorization':f'Bearer {token}', 'Accept':'application/json',
                             **({'Content-Type':'application/x-www-form-urlencoded'} if data else {})})
    opener=build_opener(HTTPSHandler(),_NoRedirects())
    try:
        with opener.open(request,timeout=12) as response:
            if response.status not in (200,201):
                raise PublicationError('Provider returned unexpected HTTP status')
            content_type=response.headers.get('Content-Type','').lower()
            if 'application/json' not in content_type:
                raise PublicationError('Provider returned non-JSON response')
            payload=response.read(MAX_PROVIDER_RESPONSE+1)
            if len(payload)>MAX_PROVIDER_RESPONSE:
                raise PublicationError('Provider response exceeds safe limit')
            result=json.loads(payload)
            if not isinstance(result,dict):
                raise PublicationError('Invalid provider response')
            return result
    except (HTTPError,URLError,TimeoutError,ValueError) as exc:
        raise PublicationError('Facebook API request or verification failed') from exc


def _provider_send(body, env, transport):
    version=env.get('ALTRON_FB_GRAPH_VERSION','v27.0')
    page_id=env['ALTRON_FB_PAGE_ID']
    token=env['ALTRON_FB_PAGE_ACCESS_TOKEN']
    res=transport('POST',f'https://graph.facebook.com/{version}/{page_id}/feed', token,
                  {'message':body,'published':'true'})
    post_id=res.get('id') if isinstance(res,dict) else None
    if not isinstance(post_id,str) or not re.fullmatch(r'[0-9]{3,30}_[0-9]{3,30}',post_id):
        raise PublicationError('Provider did not return a valid Page post ID')
    # Exact post read-back is required. A POST id by itself is not verified.
    check=transport('GET', f'https://graph.facebook.com/{version}/{quote(post_id,safe="")}?fields=id,created_time',token)
    if not isinstance(check,dict) or check.get('id')!=post_id:
        raise PublicationError('Provider post read-back was not confirmed')
    return post_id


def execute(database_factory, draft_id, transport=None, environ=None):
    """One-shot delivery: no retries after an attempt, including ambiguous failures.

    Persist SENDING before any outbound network. Multiple processes cannot send
    the same draft concurrently. If the process crashes, state remains SENDING
    and requires human reconciliation instead of a dangerous automatic retry.
    """
    env=environ if environ is not None else os.environ
    if not capabilities(env)['facebook_page_text_enabled']:
        raise PublicationError('Facebook Page API credentials not configured')
    transport = transport or _request
    with database_factory() as conn:
        conn.execute('BEGIN IMMEDIATE')
        draft=_draft(conn,draft_id)
        body=_validate_draft(conn,draft)
        state=conn.execute('''SELECT state,content_digest FROM social_deliveries
                              WHERE draft_id=?''',(draft_id,)).fetchone()
        if not state or state['state']!='AUTHORIZED' or state['content_digest']!=digest(draft):
            raise PublicationError('Fresh, matching owner authorization is required')
        conn.execute("UPDATE social_deliveries SET state='SENDING',updated_at=? WHERE draft_id=?",
                     (timestamp(),draft_id))
        _event(conn,draft_id,'EXTERNAL_POST_ATTEMPT_START')
    try:
        post_id=_provider_send(body,env,transport)
    except Exception as exc:
        # Do not leak provider responses, secrets or post bodies into the DB/log.
        with database_factory() as conn:
            conn.execute('''UPDATE social_deliveries SET state='OUTCOME_UNKNOWN',updated_at=?,
                      error_code='PROVIDER_NOT_VERIFIED' WHERE draft_id=? AND state='SENDING' ''',
                      (timestamp(),draft_id))
            _event(conn,draft_id,'UNVERIFIED_DELIVERY_REQUIRES_MANUAL_RECONCILIATION')
        return {'draft_id':draft_id,'state':'OUTCOME_UNKNOWN','provider_verified':False,
                'retry_allowed':False}
    with database_factory() as conn:
        conn.execute('''UPDATE social_deliveries SET state='PUBLISHED_VERIFIED',
                      provider_post_id=?,updated_at=?,error_code='' WHERE draft_id=? AND state='SENDING' ''',
                     (post_id,timestamp(),draft_id))
        _event(conn,draft_id,'PUBLISHED_AND_PROVIDER_READBACK_VERIFIED')
    return {'draft_id':draft_id,'state':'PUBLISHED_VERIFIED','provider_verified':True,
            'post_id':post_id,'retry_allowed':False}


def update_draft(conn, draft_id, title, body):
    """Allow editing only before approval; automatically bind further consent to new copy."""
    row=_draft(conn,draft_id)
    if row['state']!='DRAFT':
        raise PublicationError('Only unapproved drafts can be edited')
    if conn.execute('SELECT 1 FROM social_deliveries WHERE draft_id=?',(draft_id,)).fetchone():
        raise PublicationError('Draft has publication history and cannot be edited')
    title=title.strip()
    body=body.strip()
    if not 2<=len(title)<=200 or not 1<=len(body)<=10000:
        raise PublicationError('Invalid title or content length')
    conn.execute('UPDATE drafts SET title=?,body=? WHERE id=?',(title,body,draft_id))
    return {'id':draft_id,'state':'DRAFT','saved_locally':True,'published':False}
