"""Read-only job discovery from public employer ATS feeds.

Greenhouse and Lever expose public employer job-board feeds. This module only
reads explicit employer boards; it never applies, contacts recruiters, or
claims that a listing/company has passed independent fraud verification.
"""
import json
import re
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse

from . import job_leads

BOARD_TOKEN = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$')
MAX_RESPONSE_BYTES = 2_000_000
MAX_ITEMS = 500


class JobFeedError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise JobFeedError('Feed redirect blocked; update the source explicitly')


def _load_json(url, *, timeout=8, opener=None):
    # The caller generates the URL; no user-supplied URL is used for HTTP calls.
    req = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'ALTRON-JobDiscovery/1.0'})
    transport = opener or build_opener(NoRedirect())
    try:
        with transport.open(req, timeout=timeout) as resp:
            content_type = resp.headers.get('Content-Type', '').split(';')[0].lower()
            if content_type not in ('application/json', 'application/vnd.api+json'):
                raise JobFeedError('Feed did not return JSON')
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise JobFeedError('Feed response exceeds safe size limit')
        return json.loads(raw.decode('utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise JobFeedError('Could not read a valid job feed') from exc


def _text(value, length=200):
    return value.strip()[:length] if isinstance(value, str) else ''


def _safe_job_url(value, provider):
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        u = urlparse(value)
        host = (u.hostname or '').lower().rstrip('.')
        hosts = ('greenhouse.io', 'greenhouse.com') if provider == 'Greenhouse' else ('lever.co',)
        return (u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443)
                and bool(u.path.strip('/')) and not any(c.isspace() for c in value)
                and any(host == h or host.endswith('.' + h) for h in hosts))
    except ValueError:
        return False


def fetch_feed(provider, board, *, opener=None):
    if provider not in ('Greenhouse', 'Lever'):
        raise JobFeedError('Unsupported public ATS provider')
    if not isinstance(board, str) or not BOARD_TOKEN.fullmatch(board):
        raise JobFeedError('Invalid employer board token')
    if provider == 'Greenhouse':
        endpoint = f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs'
    else:
        endpoint = f'https://api.lever.co/v0/postings/{board}?mode=json'
    raw = _load_json(endpoint, opener=opener)
    items = raw.get('jobs') if provider == 'Greenhouse' and isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise JobFeedError('Unexpected feed structure')
    if len(items) > MAX_ITEMS:
        raise JobFeedError('Feed exceeds maximum job count')
    jobs = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        if provider == 'Greenhouse':
            title = _text(entry.get('title'))
            url = entry.get('absolute_url')
            location = _text((entry.get('location') or {}).get('name') if isinstance(entry.get('location'), dict) else '')
            identifier = str(entry.get('id', ''))
        else:
            title = _text(entry.get('text'))
            url = entry.get('hostedUrl')
            categories = entry.get('categories') or {}
            location = _text(categories.get('location')) if isinstance(categories, dict) else ''
            identifier = str(entry.get('id', ''))
        if not title or not _safe_job_url(url, provider):
            continue
        jobs.append({'provider': provider, 'board': board, 'external_id': identifier[:120],
                     'title': title, 'url': url, 'company': board,
                     'location': location, 'source_state': 'PUBLIC_ATS_FEED_UNVERIFIED',
                     'submitted': False})
    return jobs


def install(db):
    # Separate from manually added leads, avoids schema migration of existing data.
    db.execute('''CREATE TABLE IF NOT EXISTS discovered_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        provider TEXT NOT NULL,
        board TEXT NOT NULL,
        external_id TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        company TEXT NOT NULL,
        location TEXT NOT NULL DEFAULT '',
        source_state TEXT NOT NULL DEFAULT 'PUBLIC_ATS_FEED_UNVERIFIED',
        first_seen TEXT NOT NULL,
        last_seen TEXT NOT NULL
    )''')


def sync(db, provider, board, now_value, *, opener=None):
    items = fetch_feed(provider, board, opener=opener)
    new_count = 0
    for item in items:
        result = db.execute('''INSERT OR IGNORE INTO discovered_jobs
          (provider,board,external_id,url,title,company,location,first_seen,last_seen)
          VALUES (?,?,?,?,?,?,?,?,?)''',
          (provider,board,item['external_id'],item['url'],item['title'],item['company'],
           item['location'],now_value,now_value))
        new_count += result.rowcount
        if not result.rowcount:
            db.execute('''UPDATE discovered_jobs SET last_seen=? WHERE url=?''',
                       (now_value,item['url']))
    return {'fetched': len(items), 'new': new_count, 'existing': len(items)-new_count,
            'provider': provider, 'board': board, 'submitted': False,
            'source_state': 'PUBLIC_ATS_FEED_UNVERIFIED'}


def list_jobs(db):
    return [dict(row) for row in db.execute('''SELECT id,provider,board,external_id,url,title,
      company,location,source_state,first_seen,last_seen FROM discovered_jobs
      ORDER BY last_seen DESC, id DESC LIMIT 200''')]
