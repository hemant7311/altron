"""V11 owner-gated YouTube PRIVATE upload and Instagram Reels publishing.

External POSTs are opt-in, one-shot, and NEVER retried automatically after an
ambiguous result. Credentials live in the server environment, never the DB/UI.
V10 Facebook publishing and the upstream YouTube connector are untouched.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler


class VideoError(ValueError):
    pass


def stamp():
    return datetime.now(timezone.utc).isoformat()


GRAPH_VERSIONS = frozenset({'v26.0', 'v27.0'})
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.mp4$', re.I)
IG_ID_RE = re.compile(r'^[0-9]{5,40}$')
YOUTUBE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
BLOCKED_DRAFT_PHRASES = ('editorial reminder:', 'check every claim and add original commentary',
                          'video outline — not a rendered video', 'reel / carousel draft')


def capabilities(environ=None):
    env = os.environ if environ is None else environ
    yt_token = env.get('ALTRON_YOUTUBE_ACCESS_TOKEN', '')
    ig_user = env.get('ALTRON_IG_USER_ID', '')
    ig_token = env.get('ALTRON_IG_ACCESS_TOKEN', '')
    ig_host = env.get('ALTRON_IG_MEDIA_HOST', '')
    version = env.get('ALTRON_IG_GRAPH_VERSION', 'v27.0')
    youtube = bool(len(yt_token) >= 24 and '\n' not in yt_token and '\r' not in yt_token)
    instagram = bool(IG_ID_RE.fullmatch(ig_user) and len(ig_token) >= 24 and
                     '\n' not in ig_token and '\r' not in ig_token and
                     _is_public_hostname(ig_host) and version in GRAPH_VERSIONS)
    return {'youtube_private_upload_configured': youtube,
            'instagram_reels_configured': instagram,
            'requires_owner_consent': True,
            'automatic_external_retries': False}


def _is_public_hostname(host):
    if not isinstance(host, str) or len(host) > 253 or '.' not in host or host.endswith('.'):
        return False
    if any(not re.fullmatch(r'[A-Za-z0-9-]{1,63}', piece) or piece[0] == '-' or piece[-1] == '-'
           for piece in host.split('.')):
        return False
    if host.lower().endswith(('.local', '.internal', '.localhost', '.test', '.invalid', '.example')):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return True


def validate_ig_url(url, host):
    if not _is_public_hostname(host):
        raise VideoError('Instagram media host is not configured safely')
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError as exc:
        raise VideoError('Invalid Instagram media URL') from exc
    if (p.scheme != 'https' or p.hostname != host.lower() or p.username or p.password or
            port is not None or p.fragment or p.query or not p.path.lower().endswith('.mp4') or
            '\\' in url or len(url) > 2048):
        raise VideoError('Video must be a direct HTTPS .mp4 on the configured public media host (no signed query)')
    return url


def local_video(asset_name, environ=None):
    env = os.environ if environ is None else environ
    if not isinstance(asset_name, str) or not NAME_RE.fullmatch(asset_name) or '..' in asset_name:
        raise VideoError('Use a plain .mp4 filename in the configured media directory')
    root_text = env.get('ALTRON_MEDIA_DIR', '')
    if not root_text:
        raise VideoError('ALTRON_MEDIA_DIR is not configured')
    try:
        root = Path(root_text).resolve(strict=True)
        source = root / asset_name
        if source.is_symlink():
            raise VideoError('Media symlinks are not allowed')
        candidate = source.resolve(strict=True)
        if not candidate.is_relative_to(root) or not candidate.is_file() or candidate.is_symlink():
            raise VideoError('Video is outside the authorized local media directory')
        max_bytes = 2 * 1024 ** 3  # resource cap, NOT a video-duration limit
        if not 12 <= candidate.stat().st_size <= max_bytes:
            raise VideoError('Video file size outside supported local resource limits')
        with candidate.open('rb') as fh:
            header = fh.read(12)
        if header[4:8] != b'ftyp':
            raise VideoError('File does not have an MP4 container signature')
        return candidate
    except (OSError, RuntimeError) as exc:
        raise VideoError('Media file missing or inaccessible') from exc


def hash_file(path):
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def install(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS video_releases (
        draft_id INTEGER PRIMARY KEY REFERENCES drafts(id),
        platform TEXT NOT NULL CHECK(platform IN ('YouTube','Instagram')),
        content_digest TEXT NOT NULL, asset_reference TEXT NOT NULL,
        asset_sha256 TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL CHECK(state IN ('AUTHORIZED','CANCELLED','UPLOADING',
          'UPLOADED_PRIVATE_VERIFIED','CREATING_CONTAINER','CONTAINER_CREATED',
          'PROCESSING','READY_TO_PUBLISH','PUBLISHING','PUBLISHED_VERIFIED',
          'PROVIDER_ERROR','OUTCOME_UNKNOWN')),
        provider_id TEXT NOT NULL DEFAULT '',
        error_code TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS video_release_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id INTEGER NOT NULL,
        event TEXT NOT NULL, at TEXT NOT NULL);
    ''')


def _draft(db, draft_id):
    row = db.execute('SELECT * FROM drafts WHERE id=?', (draft_id,)).fetchone()
    if row is None:
        raise VideoError('Content draft not found')
    return row


def _digest(draft):
    obj = {k: draft[k] for k in ('platform', 'title', 'body', 'source_url')}
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _check_draft(draft):
    if draft['platform'] not in ('YouTube', 'Instagram') or draft['state'] != 'APPROVED':
        raise VideoError('Approved YouTube or Instagram draft required')
    text = (draft['title'] + '\n' + draft['body']).strip()
    if len(draft['title'].strip()) < 2 or not 20 <= len(draft['body'].strip()) <= 5000:
        raise VideoError('Final reviewed video title and caption/description required')
    if any(phrase in text.lower() for phrase in BLOCKED_DRAFT_PHRASES):
        raise VideoError('Remove internal editorial drafting instructions')
    return draft


def _event(db, draft_id, name):
    db.execute('INSERT INTO video_release_events (draft_id,event,at) VALUES (?,?,?)',
               (draft_id, name, stamp()))


def list_releases(db):
    return [dict(row) for row in db.execute('''SELECT draft_id,platform,asset_reference,state,provider_id,
                 error_code,created_at,updated_at FROM video_releases ORDER BY updated_at DESC LIMIT 100''')]


def list_events(db, draft_id):
    _draft(db, draft_id)
    return [dict(r) for r in db.execute('SELECT event,at FROM video_release_events WHERE draft_id=? ORDER BY id', (draft_id,))]


def count_verified_instagram(db):
    return db.execute("SELECT COUNT(*) FROM video_releases WHERE state='PUBLISHED_VERIFIED' AND platform='Instagram'").fetchone()[0]


def count_private_youtube(db):
    return db.execute("SELECT COUNT(*) FROM video_releases WHERE state='UPLOADED_PRIVATE_VERIFIED' AND platform='YouTube'").fetchone()[0]


def authorize(db, draft_id, asset_reference, facts_checked, rights_checked, external_consent, environ=None):
    if (facts_checked, rights_checked, external_consent) != (True, True, True):
        raise VideoError('Three explicit owner confirmations are required')
    draft = _check_draft(_draft(db, draft_id))
    env = os.environ if environ is None else environ
    if draft['platform'] == 'YouTube':
        asset_sha = hash_file(local_video(asset_reference, env))
    else:
        validate_ig_url(asset_reference, env.get('ALTRON_IG_MEDIA_HOST', ''))
        asset_sha = ''
    previous = db.execute('SELECT state FROM video_releases WHERE draft_id=?', (draft_id,)).fetchone()
    if previous and previous['state'] != 'CANCELLED':
        raise VideoError('This video was already authorized or attempted; duplicate prevented')
    t = stamp()
    if previous:
        db.execute('''UPDATE video_releases SET platform=?,content_digest=?,asset_reference=?,
                      asset_sha256=?,state='AUTHORIZED',provider_id='',error_code='',updated_at=?
                      WHERE draft_id=?''',
                   (draft['platform'], _digest(draft), asset_reference, asset_sha, t, draft_id))
    else:
        db.execute('''INSERT INTO video_releases
              (draft_id,platform,content_digest,asset_reference,asset_sha256,state,created_at,updated_at)
              VALUES (?,?,?,?,?,'AUTHORIZED',?,?)''',
                   (draft_id, draft['platform'], _digest(draft), asset_reference, asset_sha, t, t))
    _event(db, draft_id, 'OWNER_AUTHORIZED_UNSENT')
    return {'draft_id': draft_id, 'state': 'AUTHORIZED', 'externally_sent': False}


def cancel(db, draft_id):
    item = db.execute('SELECT state FROM video_releases WHERE draft_id=?', (draft_id,)).fetchone()
    if item is None or item['state'] != 'AUTHORIZED':
        raise VideoError('Only unsent authorization can be canceled')
    db.execute("UPDATE video_releases SET state='CANCELLED',updated_at=? WHERE draft_id=?", (stamp(), draft_id))
    _event(db, draft_id, 'CANCELLED_BEFORE_SEND')
    return {'state': 'CANCELLED', 'externally_sent': False}


def _get(db, draft_id):
    row = db.execute('SELECT * FROM video_releases WHERE draft_id=?', (draft_id,)).fetchone()
    if row is None:
        raise VideoError('No video authorization exists')
    return row


def _reserve(database_factory, draft_id, expected, target, environ=None):
    env = os.environ if environ is None else environ
    with database_factory() as db:
        db.execute('BEGIN IMMEDIATE')
        item = _get(db, draft_id)
        if item['state'] not in expected:
            raise VideoError('Operation not allowed in the current video release state')
        draft = _check_draft(_draft(db, draft_id))
        if _digest(draft) != item['content_digest']:
            raise VideoError('Draft changed since authorization')
        if item['platform'] == 'YouTube':
            p = local_video(item['asset_reference'], env)
            if hash_file(p) != item['asset_sha256']:
                raise VideoError('Video asset changed since authorization')
        else:
            validate_ig_url(item['asset_reference'], env.get('ALTRON_IG_MEDIA_HOST', ''))
        db.execute('UPDATE video_releases SET state=?,updated_at=? WHERE draft_id=?',
                   (target, stamp(), draft_id))
        _event(db, draft_id, target)
        return dict(item), dict(draft)


def _set(database_factory, draft_id, new_state, provider_id=None, error_code=''):
    with database_factory() as db:
        db.execute('''UPDATE video_releases SET state=?,provider_id=COALESCE(?,provider_id),
                      error_code=?,updated_at=? WHERE draft_id=?''',
                   (new_state, provider_id, error_code, stamp(), draft_id))
        _event(db, draft_id, new_state)
    return {'draft_id': draft_id, 'state': new_state,
            'provider_verified': new_state in ('UPLOADED_PRIVATE_VERIFIED', 'PUBLISHED_VERIFIED'),
            'is_public': new_state == 'PUBLISHED_VERIFIED',
            'retry_allowed': False}


def _youtube_upload(path, title, description, token):
    """Provider client uses YouTube Data API resumable upload and read-back.

    Optional dependency: pip install -r requirements-youtube.txt.
    Only private uploads are permitted in this stage.
    """
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise VideoError('YouTube dependencies missing; install requirements-youtube.txt') from exc
    client = build('youtube', 'v3', credentials=Credentials(token=token), cache_discovery=False)
    request = client.videos().insert(part='snippet,status', body={
        'snippet': {'title': title[:100], 'description': description[:5000], 'categoryId': '27'},
        'status': {'privacyStatus': 'private'},
    }, media_body=MediaFileUpload(str(path), mimetype='video/mp4', chunksize=5 * 1024 * 1024, resumable=True))
    response = None
    attempts = 0
    while response is None:
        attempts += 1
        if attempts > 2048:
            raise VideoError('YouTube resumable upload exceeded allowed chunk attempts')
        _, response = request.next_chunk()
    video_id = response.get('id') if isinstance(response, dict) else None
    if not isinstance(video_id, str) or not YOUTUBE_ID_RE.fullmatch(video_id):
        raise VideoError('YouTube did not return a valid video ID')
    # Read-back must confirm private status; never count a private upload as a published post.
    check = client.videos().list(part='id,snippet,status', id=video_id).execute()
    items = check.get('items', []) if isinstance(check, dict) else []
    if len(items) != 1 or items[0].get('id') != video_id or \
       items[0].get('status', {}).get('privacyStatus') != 'private' or \
       items[0].get('snippet', {}).get('title') != title[:100] or \
       items[0].get('status', {}).get('uploadStatus') not in ('uploaded', 'processed'):
        raise VideoError('YouTube private upload read-back not confirmed')
    return video_id


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _graph(method, url, token, form=None):
    if not re.fullmatch(r'https://graph\.facebook\.com/v(?:26|27)\.0/[A-Za-z0-9_/?=,&-]+', url):
        raise VideoError('Instagram Graph endpoint not permitted')
    data = urlencode(form).encode() if form is not None else None
    req = Request(url, data=data, method=method, headers={
        'Authorization': 'Bearer ' + token, 'Accept': 'application/json',
        **({'Content-Type': 'application/x-www-form-urlencoded'} if data is not None else {})})
    try:
        with build_opener(HTTPSHandler(), _NoRedirect()).open(req, timeout=15) as response:
            if response.status not in (200, 201) or 'application/json' not in response.headers.get('Content-Type', '').lower():
                raise VideoError('Unexpected Instagram API response')
            body = response.read(65537)
            if len(body) > 65536:
                raise VideoError('Instagram API response too large')
            obj = json.loads(body)
            if not isinstance(obj, dict) or 'error' in obj:
                raise VideoError('Instagram API returned an error')
            return obj
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise VideoError('Instagram provider request failed') from exc


def _ig_url(env, suffix):
    version = env.get('ALTRON_IG_GRAPH_VERSION', 'v27.0')
    if version not in GRAPH_VERSIONS or not IG_ID_RE.fullmatch(env.get('ALTRON_IG_USER_ID', '')):
        raise VideoError('Instagram connection not configured safely')
    return f'https://graph.facebook.com/{version}/{suffix}'


def execute(database_factory, draft_id, *, environ=None, youtube_transport=None, graph_transport=None):
    env = os.environ if environ is None else environ
    with database_factory() as db:
        item = dict(_get(db, draft_id))
    platform = item['platform']
    feature = 'youtube_private_upload_configured' if platform == 'YouTube' else 'instagram_reels_configured'
    if not capabilities(env)[feature]:
        raise VideoError(f'{platform} authorized credentials are not configured')
    if platform == 'YouTube':
        item, draft = _reserve(database_factory, draft_id, ('AUTHORIZED',), 'UPLOADING', env)
        transport = youtube_transport or _youtube_upload
        try:
            vid = transport(local_video(item['asset_reference'], env), draft['title'], draft['body'], env['ALTRON_YOUTUBE_ACCESS_TOKEN'])
            if not isinstance(vid, str) or not YOUTUBE_ID_RE.fullmatch(vid):
                raise VideoError('YouTube returned invalid video ID')
            return _set(database_factory, draft_id, 'UPLOADED_PRIVATE_VERIFIED', provider_id=vid)
        except Exception:
            return _set(database_factory, draft_id, 'OUTCOME_UNKNOWN', error_code='YOUTUBE_UPLOAD_UNCONFIRMED')
    item, draft = _reserve(database_factory, draft_id, ('AUTHORIZED',), 'CREATING_CONTAINER', env)
    graph = graph_transport or _graph
    try:
        response = graph('POST', _ig_url(env,env['ALTRON_IG_USER_ID'] + '/media'), env['ALTRON_IG_ACCESS_TOKEN'], {
            'media_type': 'REELS', 'video_url': item['asset_reference'], 'caption': draft['body']})
        cid = response.get('id') if isinstance(response, dict) else None
        if not isinstance(cid, str) or not IG_ID_RE.fullmatch(cid):
            raise VideoError('Container ID not confirmed')
        return _set(database_factory, draft_id, 'CONTAINER_CREATED', provider_id=cid)
    except Exception:
        return _set(database_factory, draft_id, 'OUTCOME_UNKNOWN', error_code='CONTAINER_CREATION_UNCONFIRMED')


def check_instagram(database_factory, draft_id, *, environ=None, graph_transport=None):
    env = os.environ if environ is None else environ
    if not capabilities(env)['instagram_reels_configured']:
        raise VideoError('Instagram credentials not configured')
    with database_factory() as db:
        row = dict(_get(db, draft_id))
    if row['platform'] != 'Instagram' or row['state'] not in ('CONTAINER_CREATED', 'PROCESSING'):
        raise VideoError('Instagram container is not awaiting a status check')
    graph = graph_transport or _graph
    # Pure GET can safely be checked repeatedly; if provider unavailable retain state.
    try:
        out = graph('GET', _ig_url(env, row['provider_id'] + '?fields=status_code'), env['ALTRON_IG_ACCESS_TOKEN'])
        status = out.get('status_code')
        if status == 'FINISHED':
            new = 'READY_TO_PUBLISH'
        elif status in ('IN_PROGRESS',):
            new = 'PROCESSING'
        elif status in ('ERROR', 'EXPIRED'):
            new = 'PROVIDER_ERROR'
        else:
            raise VideoError('Unrecognized container status')
        with database_factory() as db:
            db.execute('BEGIN IMMEDIATE')
            current = _get(db, draft_id)
            if current['state'] not in ('CONTAINER_CREATED', 'PROCESSING') or current['provider_id'] != row['provider_id']:
                raise VideoError('Container state changed during check')
            db.execute('UPDATE video_releases SET state=?,updated_at=? WHERE draft_id=?', (new, stamp(), draft_id))
            _event(db, draft_id, new)
        return {'draft_id': draft_id, 'state': new, 'provider_verified': False}
    except VideoError:
        raise
    except Exception as exc:
        raise VideoError('Instagram container status could not be confirmed') from exc


def publish_instagram(database_factory, draft_id, *, environ=None, graph_transport=None):
    env = os.environ if environ is None else environ
    if not capabilities(env)['instagram_reels_configured']:
        raise VideoError('Instagram credentials not configured')
    item, _draft_row = _reserve(database_factory, draft_id, ('READY_TO_PUBLISH',), 'PUBLISHING', env)
    if item['platform'] != 'Instagram':
        raise VideoError('Only ready Instagram Reel can be published')
    graph = graph_transport or _graph
    try:
        response = graph('POST', _ig_url(env,env['ALTRON_IG_USER_ID'] + '/media_publish'), env['ALTRON_IG_ACCESS_TOKEN'], {
            'creation_id': item['provider_id']})
        media_id = response.get('id') if isinstance(response, dict) else None
        if not isinstance(media_id, str) or not IG_ID_RE.fullmatch(media_id):
            raise VideoError('Media ID not returned')
        checked = graph('GET', _ig_url(env,media_id + '?fields=id,media_product_type'), env['ALTRON_IG_ACCESS_TOKEN'])
        if not isinstance(checked, dict) or checked.get('id') != media_id or checked.get('media_product_type') != 'REELS':
            raise VideoError('Instagram Reel read-back not confirmed')
        return _set(database_factory, draft_id, 'PUBLISHED_VERIFIED', provider_id=media_id)
    except Exception:
        return _set(database_factory, draft_id, 'OUTCOME_UNKNOWN', error_code='INSTAGRAM_PUBLICATION_UNCONFIRMED')
