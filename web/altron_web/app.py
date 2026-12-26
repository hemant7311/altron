"""ALTRON private control center. External application actions require explicit owner approval and employer-provisioned credentials.

Run behind HTTPS reverse proxy; set ALTRON_SETUP_TOKEN to a high-entropy token
and ALTRON_DATA_DIR to private persistent storage. Auth via Argon2id + opaque
HttpOnly session cookies and same-origin CSRF tokens.
"""
import hashlib
import json
import os
import secrets
import logging
import time
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from contextlib import contextmanager

from argon2 import PasswordHasher
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from . import security_store, task_queue, job_leads, job_feeds, job_preparation, application_review, verified_submission, trending, social_publishing, video_publishing, video_editor, video_dubbing, speech_pipeline, graphics_studio, visual_assets, communications, interviews, voice_notifications, operations

BASE = Path(os.environ.get('ALTRON_DATA_DIR', './altron_private_data')).resolve()
BASE.mkdir(parents=True, exist_ok=True, mode=0o700)
try:
    BASE.chmod(0o700)
except OSError:
    pass
DB_PATH = BASE / 'control_center.sqlite3'
APP_DIR = Path(__file__).parent
app = FastAPI(title='ALTRON Private Control Center', docs_url=None, redoc_url=None, openapi_url=None)
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
SESSION_LIFETIME = timedelta(hours=8)
http_logger = logging.getLogger('altron.http')


@contextmanager
def database():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def initialize():
    with database() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS admin (
          id INTEGER PRIMARY KEY CHECK(id=1), email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS approvals (
          id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
          description TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'PENDING'
          CHECK(state IN ('PENDING','APPROVED','REJECTED')),
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS drafts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL,
          title TEXT NOT NULL, body TEXT NOT NULL, source_url TEXT NOT NULL DEFAULT '',
          state TEXT NOT NULL DEFAULT 'DRAFT'
          CHECK(state IN ('DRAFT','APPROVED')),
          created_at TEXT NOT NULL);
        ''')
    with database() as db:
        security_store.install(db)
        task_queue.install(db)
        job_leads.install(db)
        job_feeds.install(db)
        job_preparation.install(db)
        application_review.install(db)
        verified_submission.install(db)
        trending.install(db)
        social_publishing.install(db)
        video_publishing.install(db)
        video_editor.install(db)
        video_dubbing.install(db)
        speech_pipeline.install(db)
        graphics_studio.install(db)
        visual_assets.install(db)
        communications.install(db)
        interviews.install(db)
        voice_notifications.install(db)
        operations.install(db)
    try:
        DB_PATH.chmod(0o600)
    except OSError:
        pass


initialize()


def now():
    return datetime.now(timezone.utc).isoformat()


def secure_cookie(request):
    # In production set ALTRON_SECURE_COOKIES=1; reverse proxies should serve HTTPS.
    return os.environ.get('ALTRON_SECURE_COOKIES', '1') == '1'


def token_hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def authenticated(request: Request, mutate=False):
    token = request.cookies.get('altron_session')
    if not token:
        raise HTTPException(401, 'Authentication required')
    with database() as db:
        entry = db.execute('SELECT csrf, expires FROM sessions WHERE token_hash=?',
                           (token_hash(token),)).fetchone()
    if not entry or datetime.fromisoformat(entry['expires']) <= datetime.now(timezone.utc):
        raise HTTPException(401, 'Session expired')
    if mutate and not secrets.compare_digest(request.headers.get('X-CSRF-Token', ''), entry['csrf']):
        raise HTTPException(403, 'Invalid CSRF token')
    # Restrict non-GET requests to configured origin when browser provides it.
    if mutate:
        origin = request.headers.get('origin')
        allowed = os.environ.get('ALTRON_ORIGIN')
        if origin and allowed and origin != allowed:
            raise HTTPException(403, 'Invalid origin')
    return entry


class Credentials(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=512)


class Setup(Credentials):
    setup_token: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=512)


class ApprovalIn(BaseModel):
    kind: str = Field(min_length=2, max_length=50)
    description: str = Field(min_length=3, max_length=2000)


class Decision(BaseModel):
    decision: str


class DraftIn(BaseModel):
    platform: str = Field(min_length=2, max_length=30)
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    source_url: str = Field(default='', max_length=2000)


class TaskIn(BaseModel):
    task_type: str
    payload: dict = Field(default_factory=dict)
    priority: int = Field(default=0, ge=-10, le=10)
    unique_key: str | None = Field(default=None, min_length=5, max_length=120)


class JobLeadIn(BaseModel):
    platform: str = Field(min_length=2, max_length=30)
    url: str = Field(min_length=12, max_length=2048)
    title: str = Field(min_length=2, max_length=200)
    company: str = Field(min_length=2, max_length=200)
    location: str = Field(default='', max_length=200)
    required_skills: list[str] = Field(default_factory=list, max_length=40)
    profile_skills: list[str] = Field(default_factory=list, max_length=40)


class JobFeedSyncIn(BaseModel):
    provider: str = Field(min_length=4, max_length=20)
    board: str = Field(min_length=1, max_length=80)


class ApplicantProfileIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    phone: str = Field(default='', max_length=32)
    current_city: str = Field(default='', max_length=200)
    skills: list[str] = Field(default_factory=list, max_length=40)
    target_roles: list[str] = Field(default_factory=list, max_length=40)
    experience_years: float | None = Field(default=None, ge=0, le=60)
    notice_period: str = Field(default='', max_length=100)
    resume_label: str = Field(default='', max_length=200)


class ApplicationPrepareIn(BaseModel):
    job_source: str
    job_id: int = Field(ge=1)


class ApplicationReviewApprovalIn(BaseModel):
    job_checked: bool = False
    profile_checked: bool = False
    letter_checked: bool = False
    resume_handled: bool = False


class ManualApplicationReportIn(BaseModel):
    owner_attests: bool = False
    reference: str = Field(default='', max_length=200)
    notes: str = Field(default='', max_length=1000)


class ExternalSubmissionAuthorizationIn(BaseModel):
    external_send_consent: bool = False
    application_form_checked: bool = False
    resume_confirmed: bool = False


class ProfileChange(BaseModel):
    current_password: str
    new_email: str = Field(min_length=5, max_length=254)


# V9 research and editorial content workflows. Mutating APIs use owner session + CSRF.
class FeedSyncIn(BaseModel):
    source_key: str = Field(min_length=3, max_length=60)


class EditorialReviewIn(BaseModel):
    checked: bool = False
    note: str = Field(min_length=10, max_length=1000)


class ResearchDraftIn(BaseModel):
    platform: str = Field(min_length=2, max_length=30)


class ContentApprovalIn(BaseModel):
    source_checked: bool = False
    text_checked: bool = False
    rights_checked: bool = False


class ContentPlanIn(BaseModel):
    day: str = Field(min_length=10, max_length=10)
    local_time: str = Field(min_length=5, max_length=5)

# V10: owner-edited copy and a separately authorized Facebook Page publication.
class ContentEditIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=1, max_length=10000)


class SocialPublishAuthorizeIn(BaseModel):
    fact_checked: bool = False
    rights_checked: bool = False
    send_consent: bool = False


class VideoReleaseAuthorizeIn(BaseModel):
    asset_reference: str = Field(min_length=5, max_length=2048)
    facts_checked: bool = False
    rights_checked: bool = False
    external_consent: bool = False


class MediaEditIn(BaseModel):
    operation: str = Field(min_length=4, max_length=20)
    files: list[str] = Field(min_length=1, max_length=8)
    start: float | None = None
    end: float | None = None
    aspect: str = Field(default='original', max_length=10)
    mute: bool = False
    volume: float = Field(default=1.0, ge=0, le=3)
    subtitle: str = Field(default='', max_length=124)
    rights_checked: bool = False


class DubbingJobIn(BaseModel):
    video_file: str = Field(min_length=5, max_length=124)
    subtitles_file: str = Field(min_length=5, max_length=124)
    language: str = Field(pattern='^(en|hi)$')
    original_audio_gain: float = Field(default=0.12, ge=0, le=1)
    speech_rate: int = Field(default=150, ge=110, le=210)
    voice_engine: str = Field(default='espeak', pattern='^(espeak|piper)$')
    voice_id: str = Field(default='', max_length=100)
    sync_mode: str = Field(default='trim', pattern='^(trim|fit|strict)$')
    narration_gain: float = Field(default=1.0, ge=0.5, le=2.0)
    rights_checked: bool = False



class SpeechJobIn(BaseModel):
    video_file: str = Field(min_length=5, max_length=124)
    source_language: str = Field(default='auto', pattern='^(auto|en|hi)$')
    target_language: str = Field(default='en', pattern='^(en|hi)$')
    rights_checked: bool = False


class SpeechApprovalIn(BaseModel):
    transcript_checked: bool = False
    translation_checked: bool = False
    rights_checked: bool = False


class VisualAssetIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    image_base64: str = Field(min_length=1, max_length=4_194_314)
    license_type: str = Field(pattern='^(owned|cc0|cc_by|licensed)$')
    license_ref: str = Field(default='', max_length=500)
    attribution: str = Field(default='', max_length=200)
    rights_checked: bool = False


class DesignJobIn(BaseModel):
    kind: str = Field(pattern='^(thumbnail|infographic|animated_explainer)$')
    title: str = Field(min_length=1, max_length=110)
    subtitle: str = Field(default='', max_length=240)
    brand: str = Field(default='ALTRON', min_length=1, max_length=45)
    bullets: list[str] = Field(default_factory=list, max_length=5)
    aspect: str = Field(default='16:9', pattern='^(16:9|9:16|1:1)$')
    palette: str = Field(default='midnight', pattern='^(midnight|ocean|violet|ember)$')
    slides: list[dict] = Field(default_factory=list, max_length=6)
    seconds_per_slide: float = Field(default=3, ge=1, le=15)
    template: str = Field(default='cinematic', pattern='^(cinematic|minimal|kinetic)$')
    text_effect: str = Field(default='rise', pattern='^(rise|slide|fade|typewriter)$')
    camera_motion: str = Field(default='drift', pattern='^(drift|push|none)$')
    transition: str = Field(default='crossfade', pattern='^(crossfade|wipe|slide|cut)$')
    transition_duration: float = Field(default=0.4, ge=0, le=1.0)
    layout: str = Field(default='classic', pattern='^(classic|editorial|split)$')
    asset_id: int | None = Field(default=None, ge=1)
    asset_fit: str = Field(default='cover', pattern='^(cover|contain)$')
    overlay_opacity: float = Field(default=0.60, ge=0.2, le=0.85)
    rights_checked: bool = False


# V19: import-only communications. Deliberately no external send endpoint.

# V20: interview proposals, owner approval and explicit Google Calendar consent.
class InterviewDraftIn(BaseModel):
    company: str = Field(min_length=1, max_length=150)
    title: str = Field(min_length=1, max_length=180)
    contact: str = Field(min_length=1, max_length=254)
    start_at: str = Field(min_length=14, max_length=48)
    end_at: str = Field(min_length=14, max_length=48)
    time_zone: str = Field(default='Asia/Kolkata', max_length=70)
    meeting_url: str = Field(default='', max_length=1500)
    notes: str = Field(default='', max_length=1500)
    source_message_id: int | None = Field(default=None, gt=0)


class InterviewApprovalIn(BaseModel):
    owner_approved: bool = False
    date_checked: bool = False
    contact_checked: bool = False


class InterviewRescheduleIn(BaseModel):
    start_at: str = Field(min_length=14, max_length=48)
    end_at: str = Field(min_length=14, max_length=48)
    time_zone: str = Field(default='Asia/Kolkata', max_length=70)


class CalendarSyncConsentIn(BaseModel):
    owner_consent: bool = False

class CommunicationContactIn(BaseModel):
    channel: str = Field(min_length=5, max_length=12)
    sender: str = Field(min_length=5, max_length=254)
    category: str = Field(min_length=4, max_length=20)
    display_name: str = Field(default='', max_length=120)

class CommunicationImportIn(BaseModel):
    channel: str = Field(min_length=5, max_length=12)
    source_id: str = Field(min_length=1, max_length=150)
    sender: str = Field(min_length=5, max_length=254)
    subject: str = Field(default='', max_length=250)
    body: str = Field(min_length=1, max_length=12000)

class CommunicationReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)

class CommunicationAuthorizeIn(BaseModel):
    owner_approved: bool = False
    recipient_checked: bool = False
    text_checked: bool = False


def validate_email(email):
    # Basic validation sufficient for local admin identity; no external email verification.
    if '@' not in email or email.startswith('@') or email.endswith('@') or any(ch.isspace() for ch in email):
        raise HTTPException(400, 'Invalid email')
    return email.strip().lower()


def validate_url(url):
    if not url:
        return
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password:
        raise HTTPException(400, 'Source must be an HTTPS URL')


@app.middleware('http')
async def security_headers(request, call_next):
    # Request IDs are generated server-side; never echo untrusted request IDs.
    request_id = secrets.token_hex(8)
    started = time.monotonic()
    response = await call_next(request)
    route = request.scope.get('route')
    route_name = getattr(route, 'path', 'unmatched')
    http_logger.info('rid=%s method=%s route=%s status=%s elapsed_ms=%d',
                     request_id, request.method, route_name, response.status_code,
                     int((time.monotonic()-started)*1000))
    response.headers['X-Request-ID'] = request_id
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Permissions-Policy'] = 'camera=(), geolocation=(), microphone=(self)'
    if secure_cookie(request) and operations.origin_is_https(os.environ.get('ALTRON_ORIGIN','')):
        response.headers['Strict-Transport-Security'] = 'max-age=31536000'
    return response


@app.get('/healthz')
def healthz():
    # Non-sensitive liveness only; worker state and DB metadata remain private.
    return {'status': 'alive'}


@app.get('/readyz')
def readyz():
    # The database is a critical dependency. No filesystem paths are disclosed.
    try:
        with database() as db:
            db.execute('SELECT 1 FROM admin LIMIT 1').fetchone()
    except sqlite3.Error:
        raise HTTPException(503, 'not ready')
    return {'status': 'ready'}


@app.get('/')
def home():
    return FileResponse(APP_DIR / 'static' / 'index.html')


@app.get('/ui.css')
def css():
    return FileResponse(APP_DIR / 'static' / 'ui.css', media_type='text/css')


@app.get('/ui.js')
def js():
    return FileResponse(APP_DIR / 'static' / 'ui.js', media_type='text/javascript')


@app.get('/api/setup-status')
def setup_status():
    with database() as db:
        exists = db.execute('SELECT 1 FROM admin').fetchone() is not None
    return {'needs_setup': not exists, 'setup_available': bool(os.environ.get('ALTRON_SETUP_TOKEN'))}


@app.post('/api/setup')
def setup(form: Setup, request: Request):
    expected = os.environ.get('ALTRON_SETUP_TOKEN')
    if not expected or len(expected) < 24 or not secrets.compare_digest(expected, form.setup_token):
        raise HTTPException(403, 'Invalid or unconfigured setup token')
    email = validate_email(form.email)
    with database() as db:
        try:
            db.execute('INSERT INTO admin(id,email,password_hash) VALUES (1,?,?)',
                       (email, hasher.hash(form.password)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Administrator already exists')
    return {'created': True}


@app.post('/api/login')
def login(form: Credentials, request: Request):
    peer = request.client.host if request.client else 'unknown'
    with database() as db:
        if security_store.is_blocked(db, peer):
            raise HTTPException(429, 'Too many login attempts; retry later')
        row = db.execute('SELECT email,password_hash FROM admin WHERE id=1').fetchone()
    good = False
    if row and secrets.compare_digest(row['email'], form.email.strip().lower()):
        try:
            good = hasher.verify(row['password_hash'], form.password)
        except Exception:
            good = False
    if not good:
        with database() as db:
            blocked = security_store.failure(db, peer)
        if blocked:
            raise HTTPException(429, 'Too many login attempts; retry later')
        raise HTTPException(401, 'Invalid credentials')
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(32)
    with database() as db:
        if security_store.is_blocked(db, peer):
            raise HTTPException(429, 'Too many login attempts; retry later')
        security_store.success(db, peer)
        security_store.cleanup(db)
        db.execute('INSERT INTO sessions VALUES (?,?,?)',
                   (token_hash(token), csrf, (datetime.now(timezone.utc) + SESSION_LIFETIME).isoformat()))
    result = JSONResponse({'logged_in': True, 'csrf': csrf})
    result.set_cookie('altron_session', token, httponly=True, secure=secure_cookie(request),
                      samesite='strict', max_age=int(SESSION_LIFETIME.total_seconds()), path='/')
    return result


@app.get('/api/me')
def me(request: Request):
    session = authenticated(request)
    with database() as db:
        row = db.execute('SELECT email FROM admin WHERE id=1').fetchone()
    return {'email': row['email'], 'csrf': session['csrf']}


@app.post('/api/logout')
def logout(request: Request):
    authenticated(request, mutate=True)
    with database() as db:
        db.execute('DELETE FROM sessions WHERE token_hash=?', (token_hash(request.cookies['altron_session']),))
    out = JSONResponse({'logged_out': True})
    out.delete_cookie('altron_session', path='/')
    return out


@app.post('/api/change-password')
def change_password(form: PasswordChange, request: Request):
    authenticated(request, mutate=True)
    with database() as db:
        row = db.execute('SELECT password_hash FROM admin WHERE id=1').fetchone()
        try:
            hasher.verify(row['password_hash'], form.current_password)
        except Exception:
            raise HTTPException(403, 'Current password incorrect')
        db.execute('UPDATE admin SET password_hash=? WHERE id=1', (hasher.hash(form.new_password),))
        db.execute('DELETE FROM sessions')
    out = JSONResponse({'changed': True, 'login_required': True})
    out.delete_cookie('altron_session', path='/')
    return out


@app.post('/api/change-email')
def change_email(form: ProfileChange, request: Request):
    authenticated(request, mutate=True)
    email = validate_email(form.new_email)
    with database() as db:
        row = db.execute('SELECT password_hash FROM admin WHERE id=1').fetchone()
        try:
            hasher.verify(row['password_hash'], form.current_password)
        except Exception:
            raise HTTPException(403, 'Current password incorrect')
        db.execute('UPDATE admin SET email=? WHERE id=1', (email,))
        db.execute('DELETE FROM sessions')
    out = JSONResponse({'changed': True, 'login_required': True})
    out.delete_cookie('altron_session', path='/')
    return out


@app.get('/api/security/health')
def security_health(request: Request):
    authenticated(request)
    with database() as db:
        details = security_store.status(db)
        db_state = db.execute('PRAGMA quick_check').fetchone()[0]
    details.update({'database_integrity': db_state,
                    'secure_cookie_configured': secure_cookie(request),
                    'live_backups_scheduled': False,
                    'backup_note': 'Backups are operator-only: python -m altron_web.maintenance backup'})
    return details


@app.get('/api/ops/status')
def operations_status(request: Request):
    authenticated(request)
    with database() as db:
        active = operations.worker_status(db)
        counts = {state: db.execute('SELECT COUNT(*) FROM tasks WHERE state=?', (state,)).fetchone()[0]
                  for state in ('PENDING','RUNNING','FAILED')}
        healthy = db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
    return {'database_healthy': healthy, 'worker': active, 'queued_tasks': counts,
            'production_preflight': operations.inspect_configuration(data_dir=BASE),
            'external_platforms_verified': False}


@app.post('/api/security/revoke-other-sessions')
def revoke_other_sessions(request: Request):
    authenticated(request, mutate=True)
    with database() as db:
        current_hash = token_hash(request.cookies['altron_session'])
        removed = db.execute('DELETE FROM sessions WHERE token_hash != ?', (current_hash,)).rowcount
    return {'revoked': removed, 'current_session_preserved': True}


@app.get('/api/overview')
def overview(request: Request):
    authenticated(request)
    with database() as db:
        approvals = db.execute("SELECT COUNT(*) FROM approvals WHERE state='PENDING'").fetchone()[0]
        drafts = db.execute('SELECT COUNT(*) FROM drafts').fetchone()[0]
        owner_reports = db.execute("SELECT COUNT(*) FROM application_reviews WHERE state='USER_REPORTED_UNVERIFIED'").fetchone()[0]
        v8_verified = verified_submission.count_verified(db)
        social_verified = social_publishing.count_verified(db) + video_publishing.count_verified_instagram(db)
        youtube_private = video_publishing.count_private_youtube(db)
    receipt_db = BASE / 'application_receipts.sqlite3'
    verified = 0
    if receipt_db.exists():
        try:
            with sqlite3.connect(f'file:{receipt_db}?mode=ro', uri=True) as db:
                verified = db.execute("SELECT COUNT(*) FROM applications WHERE status='SUBMITTED_VERIFIED'").fetchone()[0]
        except sqlite3.DatabaseError:
            verified = 0
    return {'verified_applications': verified + v8_verified, 'manual_reports_unverified': owner_reports,
            'pending_approvals': approvals,
            'content_drafts': drafts, 'published_posts': social_verified,
            'youtube_private_uploads': youtube_private,
            'live_integrations': ['facebook_page_text'] if social_publishing.capabilities()['facebook_page_text_enabled'] else [],
            'publication_note': 'Only provider-readback-confirmed Facebook Page posts and Instagram Reels count; private YouTube uploads are separate'}


@app.get('/api/jobs')
def jobs(request: Request):
    authenticated(request)
    rows = []
    path = BASE / 'application_receipts.sqlite3'
    if path.exists():
        try:
            with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as receipt_db:
                receipt_db.row_factory = sqlite3.Row
                rows = [dict(r) for r in receipt_db.execute('''SELECT platform,job_id,company,title,confirmation_id,applied_at,status
                FROM applications WHERE status='SUBMITTED_VERIFIED' ORDER BY applied_at DESC LIMIT 200''')]
        except sqlite3.DatabaseError:
            raise HTTPException(503, 'Existing verified receipts database unavailable')
    with database() as db:
        for row in db.execute('''SELECT s.provider AS platform, s.external_id AS job_id,
                 d.company AS company,d.job_title AS title,s.confirmation_id AS confirmation_id,
                 s.completed_at AS applied_at,s.state AS status
                 FROM application_external_submissions s
                 JOIN application_drafts d ON d.id=s.draft_id
                 WHERE s.state='SUBMITTED_VERIFIED' AND s.confirmation_id!=''
                 ORDER BY s.completed_at DESC LIMIT 200'''):
            rows.append(dict(row))
    rows.sort(key=lambda row: row.get('applied_at',''),reverse=True)
    return {'jobs':rows[:200]}


@app.get('/api/approvals')
def approvals(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': [dict(r) for r in db.execute('SELECT * FROM approvals ORDER BY id DESC LIMIT 200')]}


@app.post('/api/approvals')
def add_approval(form: ApprovalIn, request: Request):
    authenticated(request, mutate=True)
    timestamp = now()
    with database() as db:
        row = db.execute('INSERT INTO approvals(kind,description,created_at,updated_at) VALUES (?,?,?,?)',
                         (form.kind,form.description,timestamp,timestamp))
        return {'id': row.lastrowid, 'state': 'PENDING'}


@app.post('/api/approvals/{approval_id}/decision')
def decide_approval(approval_id: int, form: Decision, request: Request):
    authenticated(request, mutate=True)
    if form.decision not in ('APPROVED', 'REJECTED'):
        raise HTTPException(400, 'Invalid decision')
    with database() as db:
        change = db.execute("UPDATE approvals SET state=?, updated_at=? WHERE id=? AND state='PENDING'",
                            (form.decision,now(),approval_id))
        if change.rowcount != 1:
            raise HTTPException(404, 'Pending approval not found')
    # Approval in this console is a record ONLY; no WhatsApp/API message is sent.
    return {'id': approval_id, 'state': form.decision, 'external_action_performed': False}


@app.get('/api/drafts')
def drafts(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': [dict(r) for r in db.execute('SELECT * FROM drafts ORDER BY id DESC LIMIT 200')]}


@app.put('/api/drafts/{draft_id}')
def edit_content_draft(draft_id: int, form: ContentEditIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return social_publishing.update_draft(db,draft_id,form.title,form.body)
    except social_publishing.PublicationError as exc:
        raise HTTPException(409,str(exc))


@app.get('/api/social-publishing')
def social_publishing_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':social_publishing.list_deliveries(db),
                'capabilities':social_publishing.capabilities(),
                'verified_count':social_publishing.count_verified(db)}


@app.get('/api/social-publishing/{draft_id}/history')
def social_publishing_history(draft_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'events':social_publishing.events(db,draft_id)}
    except social_publishing.PublicationError as exc:
        raise HTTPException(404,str(exc))


@app.post('/api/social-publishing/{draft_id}/authorize')
def social_publishing_authorize(draft_id: int, form: SocialPublishAuthorizeIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return social_publishing.authorize(db,draft_id,**form.model_dump())
    except social_publishing.PublicationError as exc:
        raise HTTPException(409,str(exc))


@app.post('/api/social-publishing/{draft_id}/cancel')
def social_publishing_cancel(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return social_publishing.cancel(db,draft_id)
    except social_publishing.PublicationError as exc:
        raise HTTPException(409,str(exc))


@app.post('/api/social-publishing/{draft_id}/execute')
def social_publishing_execute(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        return social_publishing.execute(database,draft_id)
    except social_publishing.PublicationError as exc:
        raise HTTPException(409,str(exc))


# V11: owner-gated YouTube private upload and Instagram Reels delivery.
# V12 private, queued local rendering. No external downloads/posts.
@app.get('/api/media-edits')
def media_edit_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': video_editor.list_jobs(db), 'worker_required': True,
                'external_publishing': False}


@app.get('/api/media-edits/inspect')
def media_edit_inspect(filename: str, request: Request):
    authenticated(request)
    try:
        path = video_editor._asset(filename,{'.mp4'})
        from .media_tools import inspect_local_video
        return {'filename': filename, **inspect_local_video(path, video_editor._media_dir())}
    except (ValueError,RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post('/api/media-edits')
def media_edit_create(form: MediaEditIn, request: Request):
    authenticated(request, mutate=True)
    data = form.model_dump(exclude_none=True)
    try:
        with database() as db:
            return video_editor.create(db, data)
    except video_editor.EditorError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get('/api/media-edits/{job_id}/output')
def media_edit_output(job_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            path = video_editor.get_output(db,job_id)
        return FileResponse(path, media_type='video/mp4',filename=path.name,
                            headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    except video_editor.EditorError as exc:
        raise HTTPException(404, str(exc)) from exc


# V13: private local subtitle-to-voice dubbing. No automatic ASR/translation or external sends.
@app.get('/api/dubbing/capabilities')
def dubbing_capabilities(request: Request):
    authenticated(request)
    return video_dubbing.capabilities()


@app.get('/api/dubbing/jobs')
def dubbing_jobs(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':video_dubbing.list_jobs(db)}


@app.post('/api/dubbing/jobs')
def dubbing_create(form: DubbingJobIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return video_dubbing.create(db,form.model_dump())
    except (video_dubbing.DubbingError, video_editor.EditorError) as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/dubbing/jobs/{job_id}/output')
def dubbing_output(job_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            path=video_dubbing.get_output(db,job_id)
        return FileResponse(path,media_type='video/mp4',filename=path.name,
                            headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    except (video_dubbing.DubbingError, video_editor.EditorError) as exc:
        raise HTTPException(404,str(exc)) from exc



# V14: local model-backed STT/translation; subtitles require owner editorial approval.
@app.get('/api/speech/capabilities')
def speech_capabilities(request: Request):
    authenticated(request)
    return speech_pipeline.capabilities()


@app.get('/api/speech/jobs')
def speech_jobs(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':speech_pipeline.list_jobs(db)}


@app.post('/api/speech/jobs')
def speech_create(form: SpeechJobIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return speech_pipeline.create(db,form.model_dump())
    except (speech_pipeline.SpeechError, video_editor.EditorError) as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/speech/jobs/{job_id}/subtitles/{kind}')
def speech_subtitles(job_id: int, kind: str, request: Request):
    authenticated(request)
    try:
        with database() as db:
            path=speech_pipeline.get_subtitles(db,job_id,kind)
        return FileResponse(path, media_type='text/plain; charset=utf-8',filename=path.name,
                            headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    except speech_pipeline.SpeechError as exc:
        raise HTTPException(404,str(exc)) from exc


@app.post('/api/speech/jobs/{job_id}/approve')
def speech_approve(job_id: int, form: SpeechApprovalIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return speech_pipeline.approve(db,job_id,**form.model_dump())
    except (speech_pipeline.SpeechError,video_editor.EditorError) as exc:
        raise HTTPException(400,str(exc)) from exc

@app.get('/api/video-publishing')
def video_publishing_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': video_publishing.list_releases(db),
                'capabilities': video_publishing.capabilities(),
                'instagram_verified_posts': video_publishing.count_verified_instagram(db),
                'youtube_private_uploads': video_publishing.count_private_youtube(db)}


@app.get('/api/video-publishing/{draft_id}/history')
def video_publishing_history(draft_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'events': video_publishing.list_events(db, draft_id)}
    except video_publishing.VideoError as exc:
        raise HTTPException(404, str(exc))


@app.post('/api/video-publishing/{draft_id}/authorize')
def video_publishing_authorize(draft_id: int, form: VideoReleaseAuthorizeIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return video_publishing.authorize(db, draft_id, **form.model_dump())
    except video_publishing.VideoError as exc:
        raise HTTPException(409, str(exc))


@app.post('/api/video-publishing/{draft_id}/cancel')
def video_publishing_cancel(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return video_publishing.cancel(db, draft_id)
    except video_publishing.VideoError as exc:
        raise HTTPException(409, str(exc))


@app.post('/api/video-publishing/{draft_id}/execute')
def video_publishing_execute(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        return video_publishing.execute(database, draft_id)
    except video_publishing.VideoError as exc:
        raise HTTPException(409, str(exc))


@app.post('/api/video-publishing/{draft_id}/check')
def video_publishing_check(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        return video_publishing.check_instagram(database, draft_id)
    except video_publishing.VideoError as exc:
        raise HTTPException(409, str(exc))


@app.post('/api/video-publishing/{draft_id}/publish')
def video_publishing_publish(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        return video_publishing.publish_instagram(database, draft_id)
    except video_publishing.VideoError as exc:
        raise HTTPException(409, str(exc))


@app.post('/api/drafts')
def add_draft(form: DraftIn, request: Request):
    authenticated(request, mutate=True)
    if form.platform.lower() not in ('youtube','instagram','facebook','pinterest','linkedin','quora'):
        raise HTTPException(400, 'Unsupported content platform')
    validate_url(form.source_url)
    with database() as db:
        change = db.execute('INSERT INTO drafts(platform,title,body,source_url,created_at) VALUES (?,?,?,?,?)',
                            (form.platform,form.title,form.body,form.source_url,now()))
        return {'id': change.lastrowid, 'state': 'DRAFT', 'published': False}



@app.get('/api/research/sources')
def research_sources(request: Request):
    authenticated(request)
    return {'sources': trending.source_catalog(),
            'verification_notice': 'Publisher origin is known; individual article claims require editorial verification.'}


@app.get('/api/research/articles')
def research_articles(request: Request, category: str | None = None):
    authenticated(request)
    try:
        with database() as db:
            return {'items': trending.list_articles(db,category),
                    'scoring': 'Rule-based recency and keyword relevance, not measured social trends',
                    'claims_independently_verified': False}
    except trending.ResearchError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/research/sync')
def research_sync(form: FeedSyncIn, request: Request):
    authenticated(request, mutate=True)
    if form.source_key not in trending.SOURCES:
        raise HTTPException(400, 'Unknown allowlisted research source')
    try:
        source = trending.SOURCES[form.source_key]
        payload = trending.fetch_https(source['url'])
        with database() as db:
            return trending.import_articles(db, form.source_key, payload)
    except trending.ResearchError as exc:
        raise HTTPException(502, str(exc))


@app.post('/api/research/articles/{article_id}/review')
def research_review(article_id: int, form: EditorialReviewIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return trending.approve_research(db, article_id, form.checked, form.note)
    except trending.ResearchError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/research/articles/{article_id}/draft')
def research_make_draft(article_id: int, form: ResearchDraftIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return trending.make_content_draft(db, article_id, form.platform, now())
    except trending.ResearchError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/content-drafts/{draft_id}/approve')
def content_draft_approve(draft_id: int, form: ContentApprovalIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return trending.approve_draft(db, draft_id, **form.model_dump())
    except trending.ResearchError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/content-drafts/{draft_id}/plan')
def content_plan(draft_id: int, form: ContentPlanIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return trending.plan_draft(db, draft_id, form.day, form.local_time)
    except trending.ResearchError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/content-plans')
def content_plans(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': trending.list_plans(db), 'auto_publish_connected': False}

@app.get('/api/modules')
def modules(request: Request):
    authenticated(request)
    return {'modules': [
        {'name':'Job Hunter','status':'Owner-gated Lever ATS submission adapter (employer API access required); other platforms manual-only'},
        {'name':'Social Publishing','status':'V10 Facebook Page text + V11 Instagram Reels staged publishing (credentials and consent required). YouTube private upload separately; remaining platforms manual-only'},
        {'name':'WhatsApp & Email','status':'Approval records only; provider APIs absent'},
        {'name':'Video & Animation','status':'Local FFmpeg editing, V17 2D animated typography and transitions, V13–V15 dubbing workflow; neural model inference and 3D animation not verified'},
        {'name':'Voice Assistant','status':'Existing repository module, not verified'},
        {'name':'Private Admin','status':'Local authenticated dashboard implemented'},
        {'name':'Local Task Worker','status':'Durable local queue implemented; hosted 24/7 worker not deployed'},
    ]}


@app.get('/api/tasks')
def list_tasks(request: Request):
    authenticated(request)
    with database() as db:
        rows = db.execute("SELECT id,task_type,state,priority,attempt,max_attempts,created_at,updated_at,result,error FROM tasks ORDER BY id DESC LIMIT 100").fetchall()
        return {'items': [dict(row) for row in rows]}


@app.post('/api/tasks')
def create_task(form: TaskIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            task_id = task_queue.enqueue(db, form.task_type, form.payload,
                                         form.priority, form.unique_key)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {'id':task_id,'queued':True,'external_action_performed':False}


@app.get('/api/job-leads')
def job_lead_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': job_leads.list_leads(db), 'live_provider_connected': False}


@app.post('/api/job-leads')
def job_lead_add(form: JobLeadIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return job_leads.add(db, platform=form.platform, url=form.url,
                                 title=form.title, company=form.company,
                                 location=form.location, required_skills=form.required_skills,
                                 profile_skills=form.profile_skills, created_at=now())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/discovered-jobs')
def discovered_jobs_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': job_feeds.list_jobs(db), 'auto_apply_connected': False}


@app.post('/api/discovered-jobs/sync')
def discovered_jobs_sync(form: JobFeedSyncIn, request: Request):
    authenticated(request, mutate=True)
    # Public job feeds only. This is read-only; no application is submitted.
    try:
        with database() as db:
            return job_feeds.sync(db, form.provider, form.board, now())
    except job_feeds.JobFeedError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/applicant-profile')
def applicant_profile_get(request: Request):
    authenticated(request)
    with database() as db:
        return job_preparation.get_profile(db)


@app.put('/api/applicant-profile')
def applicant_profile_save(form: ApplicantProfileIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return job_preparation.save_profile(db, form.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/application-drafts')
def application_drafts_get(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': job_preparation.list_drafts(db), 'auto_apply_connected': False}


@app.post('/api/application-drafts/prepare')
def application_drafts_prepare(form: ApplicationPrepareIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return job_preparation.prepare(db, form.job_source, form.job_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/application-submissions')
def external_submissions_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': verified_submission.list_submissions(db),
                'capabilities': verified_submission.capabilities()}


@app.get('/api/application-submissions/{draft_id}/history')
def external_submissions_history(draft_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'events': verified_submission.submission_history(db,draft_id)}
    except verified_submission.SubmissionError as exc:
        raise HTTPException(400,str(exc))


@app.post('/api/application-submissions/{draft_id}/authorize')
def external_submissions_authorize(draft_id: int, form: ExternalSubmissionAuthorizationIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return verified_submission.authorize(db,draft_id,**form.model_dump())
    except ValueError as exc:
        raise HTTPException(400,str(exc))


@app.post('/api/application-submissions/{draft_id}/cancel')
def external_submissions_cancel(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return verified_submission.cancel_authorization(db,draft_id)
    except verified_submission.SubmissionError as exc:
        raise HTTPException(409,str(exc))


@app.post('/api/application-submissions/{draft_id}/execute')
def external_submissions_execute(draft_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        result = verified_submission.execute(database,draft_id,BASE)
        return result
    except verified_submission.SubmissionError as exc:
        # Preflight errors mean no application was sent.
        raise HTTPException(409,str(exc))


@app.get('/api/application-reviews')
def application_reviews_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': application_review.list_reviews(db),
                'provider_submission_connected': False,
                'manual_reports_are_verified': False}


@app.post('/api/application-reviews/{draft_id}/approve')
def application_review_approve(draft_id: int, form: ApplicationReviewApprovalIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return application_review.approve(db, draft_id, form.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post('/api/application-reviews/{draft_id}/manual-report')
def application_review_manual_report(draft_id: int, form: ManualApplicationReportIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return application_review.record_manual(db, draft_id,
               owner_attests=form.owner_attests,reference=form.reference,notes=form.notes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get('/api/application-reviews/{draft_id}/history')
def application_review_history(draft_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'events': application_review.history(db,draft_id)}
    except ValueError as exc:
        raise HTTPException(404,str(exc))


# V18 private visual asset registry. Every upload is user-supplied, rights-declared,
# re-encoded to strip EXIF, and never fetched or published externally.
@app.get('/api/design/assets')
def design_assets(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':visual_assets.list_assets(db),'license_statement':'Rights information is owner-declared, not independently verified.'}


@app.post('/api/design/assets')
def design_asset_upload(form: VisualAssetIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return visual_assets.register(db, **form.model_dump())
    except visual_assets.AssetError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/design/assets/{asset_id}/preview')
def design_asset_preview(asset_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            output=visual_assets.resolve(db,asset_id)
        return FileResponse(output,media_type='image/png',filename=f'asset_{asset_id}.png',
                            headers={'Cache-Control':'no-store'})
    except visual_assets.AssetError as exc:
        raise HTTPException(404,str(exc)) from exc


# V17 private local design studio. No network calls, publishing, or external AI output.
@app.get('/api/design/capabilities')
def design_capabilities(request: Request):
    authenticated(request)
    return graphics_studio.capabilities()


@app.get('/api/design/jobs')
def design_jobs(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':graphics_studio.list_jobs(db),'worker_required':True}


@app.post('/api/design/jobs')
def design_create(form: DesignJobIn,request:Request):
    authenticated(request,mutate=True)
    try:
        with database() as db:
            payload=form.model_dump()
            if form.kind != 'animated_explainer':
                for key in ('template','text_effect','camera_motion','transition','transition_duration'):
                    payload.pop(key)
            return graphics_studio.create(db,payload)
    except graphics_studio.StudioError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/design/jobs/{job_id}/output')
def design_output(job_id:int,request:Request):
    authenticated(request)
    try:
        with database() as db:
            output=graphics_studio.get_output(db,job_id)
        return FileResponse(output,media_type='image/png' if output.suffix=='.png' else 'video/mp4',
                            filename=output.name,headers={'Cache-Control':'no-store'})
    except graphics_studio.StudioError as exc:
        raise HTTPException(404,str(exc)) from exc


# V19 communication safety: authenticated imports only, human-approved local drafts.
# Real inbound webhooks and outbound connectors are deliberately NOT enabled.
@app.get('/api/communications/summary')
def communication_summary(request: Request):
    authenticated(request)
    with database() as db:
        return communications.summary(db)


@app.get('/api/communications/contacts')
def communication_contacts(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':communications.list_contacts(db)}


@app.post('/api/communications/contacts')
def communication_contact_save(form: CommunicationContactIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return communications.save_contact(db, **form.model_dump())
    except communications.CommunicationError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/communications/messages')
def communication_messages(request: Request):
    authenticated(request)
    with database() as db:
        return {'items':communications.list_messages(db)}


@app.post('/api/communications/messages/import')
def communication_message_import(form: CommunicationImportIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return communications.import_message(db, **form.model_dump())
    except communications.CommunicationError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/communications/messages/{message_id}/draft')
def communication_draft(message_id: int, form: CommunicationReplyIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return communications.draft_reply(db,message_id,form.body)
    except communications.CommunicationError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/communications/messages/{message_id}/authorize')
def communication_authorize(message_id: int, form: CommunicationAuthorizeIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return communications.authorize(db,message_id,**form.model_dump())
    except communications.CommunicationError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/communications/messages/{message_id}/cancel')
def communication_cancel(message_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return communications.cancel(db,message_id)
    except communications.CommunicationError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/communications/messages/{message_id}/history')
def communication_history(message_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'items':communications.history(db,message_id)}
    except communications.CommunicationError as exc:
        raise HTTPException(404,str(exc)) from exc


# V20: local interview planning. No event goes to Google without separate consent.
@app.get('/api/interviews')
def interview_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': interviews.list_interviews(db)}


@app.get('/api/interviews/capabilities')
def interview_capabilities(request: Request):
    authenticated(request)
    return interviews.capabilities()


@app.post('/api/interviews')
def interview_create(form: InterviewDraftIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return interviews.create(db, **form.model_dump())
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/interviews/reminders')
def interview_reminders(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': interviews.list_reminders(db), 'external_notification':False}


@app.post('/api/interviews/reminders/check')
def interview_reminder_check(request: Request):
    authenticated(request, mutate=True)
    with database() as db:
        return {'newly_due': interviews.poll_reminders(db), 'external_notification':False}


@app.post('/api/interviews/reminders/{reminder_id}/acknowledge')
def interview_reminder_ack(reminder_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return interviews.acknowledge_reminder(db, reminder_id)
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.get('/api/interviews/{interview_id}/availability')
def interview_availability(interview_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return interviews.availability(db, interview_id)
    except interviews.InterviewError as exc:
        raise HTTPException(404,str(exc)) from exc


@app.get('/api/interviews/{interview_id}/history')
def interview_history(interview_id: int, request: Request):
    authenticated(request)
    try:
        with database() as db:
            return {'items': interviews.history(db, interview_id)}
    except interviews.InterviewError as exc:
        raise HTTPException(404,str(exc)) from exc


@app.post('/api/interviews/{interview_id}/approve')
def interview_approve(interview_id: int, form: InterviewApprovalIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return interviews.approve(db, interview_id, **form.model_dump())
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/interviews/{interview_id}/reschedule')
def interview_reschedule(interview_id: int, form: InterviewRescheduleIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return interviews.reschedule(db,interview_id,**form.model_dump())
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/interviews/{interview_id}/cancel')
def interview_cancel(interview_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return interviews.cancel(db, interview_id)
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


@app.post('/api/interviews/{interview_id}/sync-google')
def interview_sync_google(interview_id: int, form: CalendarSyncConsentIn, request: Request):
    authenticated(request, mutate=True)
    if not form.owner_consent:
        raise HTTPException(400,'Explicit owner consent required for Google Calendar event creation')
    if not interviews.capabilities()['google_connected']:
        raise HTTPException(400,'Google OAuth access token not configured; no calendar event created')
    try:
        gateway=interviews.GoogleCalendarClient(
            os.environ['ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN'],
            os.environ.get('ALTRON_GOOGLE_CALENDAR_ID','primary'))
        return interviews.sync_google(database, interview_id, gateway, owner_consent=form.owner_consent)
    except interviews.InterviewError as exc:
        raise HTTPException(400,str(exc)) from exc


# V21 local notification and read-only voice command endpoints.
class VoiceCommandIn(BaseModel):
    command: str = Field(min_length=1, max_length=240)
    language: str = Field(default='auto', max_length=10)


@app.get('/api/notifications')
def notification_list(request: Request):
    authenticated(request)
    with database() as db:
        return {'items': voice_notifications.list_notifications(db),
                'summary': voice_notifications.summary(db)}


@app.post('/api/notifications/sync')
def notification_sync(request: Request):
    authenticated(request, mutate=True)
    with database() as db:
        return {'summary': voice_notifications.sync(db), 'external_action_performed': False}


@app.post('/api/notifications/{notification_id}/acknowledge')
def notification_acknowledge(notification_id: int, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return voice_notifications.acknowledge(db, notification_id)
    except voice_notifications.VoiceCommandError as exc:
        raise HTTPException(400, str(exc)) from None


@app.get('/api/voice/capabilities')
def voice_capabilities(request: Request):
    authenticated(request)
    return {'languages':['auto','hi-IN','en-IN'], 'mode':'LOCAL_READ_ONLY',
            'microphone_requires_user_gesture': True,
            'browser_speech_recognition_optional': True,
            'cloud_speech_privacy_depends_on_browser': True,
            'automatic_actions_enabled': False, 'external_action_performed': False}


@app.post('/api/voice/command')
def voice_command(form: VoiceCommandIn, request: Request):
    authenticated(request, mutate=True)
    try:
        with database() as db:
            return voice_notifications.interpret(db, form.command, form.language)
    except voice_notifications.VoiceCommandError as exc:
        raise HTTPException(400, str(exc)) from None


# V26: safe, read-only provider readiness; no token values or live requests.
@app.get('/api/integrations/readiness')
def integrations_readiness_view(request: Request):
    authenticated(request)
    from . import integration_readiness
    return integration_readiness.inspect()


# V27: owner-only, read-only integration and frontend diagnostic. No network calls.
@app.get('/api/qa/readiness')
def qa_readiness_view(request: Request):
    authenticated(request)
    from . import qa_v27
    return qa_v27.inspect_runtime()
