"""Explicitly authorized Lever ATS submission with server-side confirmation.

Never exposes employer API credentials to a browser, accepts candidate-typed
confirmation IDs as evidence, or retries a potentially transmitted application.
Unsupported providers remain manual-only. This does NOT provide a consumer API
for LinkedIn, Indeed, WorkIndia, Apna or arbitrary employer ATS accounts.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

from . import application_review, job_preparation

BOARD = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')
POSTING = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]{6,119}$')
RECEIPT = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{5,199}$')
RESUME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_. -]{0,119}\.pdf$', re.I)
MAX_RESUME_BYTES = 5_000_000
MAX_REPLY_BYTES = 128_000
AUTHORIZE_CHECKS = ('external_send_consent', 'application_form_checked', 'resume_confirmed')
STATES = ('AUTHORIZED', 'SENDING', 'SUBMITTED_VERIFIED', 'OUTCOME_UNKNOWN')


class SubmissionError(ValueError):
    def __init__(self, message: str, *, code='PRECHECK_FAILED', possible_send=False):
        super().__init__(message)
        self.code = code
        self.possible_send = possible_send


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def install(db: sqlite3.Connection) -> None:
    db.executescript('''
      CREATE TABLE IF NOT EXISTS application_external_submissions (
        draft_id INTEGER PRIMARY KEY REFERENCES application_drafts(id),
        revision INTEGER NOT NULL,
        provider TEXT NOT NULL,
        board TEXT NOT NULL,
        external_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN
          ('AUTHORIZED','SENDING','SUBMITTED_VERIFIED','OUTCOME_UNKNOWN')),
        authorized_at TEXT NOT NULL,
        sent_at TEXT NOT NULL DEFAULT '',
        completed_at TEXT NOT NULL DEFAULT '',
        confirmation_id TEXT NOT NULL DEFAULT '',
        error_code TEXT NOT NULL DEFAULT ''
      );
      CREATE TABLE IF NOT EXISTS application_external_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        draft_id INTEGER NOT NULL,
        revision INTEGER NOT NULL,
        event TEXT NOT NULL,
        at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_application_external_events_draft
        ON application_external_events(draft_id,id);
    ''')


def _source(db, draft_id: int):
    if type(draft_id) is not int or draft_id < 1:
        raise SubmissionError('Invalid draft ID')
    draft = application_review._loaded(db, draft_id)
    if draft['job_source'] != 'ats':
        raise SubmissionError('Manual job links require submission on the original website', code='MANUAL_REQUIRED')
    job = db.execute('''SELECT provider,board,external_id,url,title,company
      FROM discovered_jobs WHERE id=?''', (draft['source_job_id'],)).fetchone()
    if not job:
        raise SubmissionError('ATS job no longer exists')
    job = dict(job)
    if any(job[k] != draft[v] for k, v in [('url','application_url'),('title','job_title'),('company','company')]):
        raise SubmissionError('Listing changed; prepare and approve a new draft')
    if job['provider'] != 'Lever':
        raise SubmissionError('This employer ATS does not have an enabled submission adapter', code='MANUAL_REQUIRED')
    if not BOARD.fullmatch(job['board']) or not POSTING.fullmatch(job['external_id']):
        raise SubmissionError('Invalid employer posting identity')
    return draft, job


def capabilities(environ=None):
    env = os.environ if environ is None else environ
    site = env.get('ALTRON_LEVER_SITE', '')
    enabled = (env.get('ALTRON_ENABLE_LIVE_APPLY') == '1'
        and bool(BOARD.fullmatch(site)) and bool(env.get('ALTRON_LEVER_API_KEY'))
        and env.get('ALTRON_LEVER_CUSTOM_FORM_REVIEWED') == '1')
    return {'lever_enabled': enabled,
            'enabled_site': site if enabled else '',
            'other_platforms': 'MANUAL_REQUIRED',
            'note': 'Requires authorized employer API key, approved profile, reviewed form and local PDF resume. No cross-platform candidate auto-apply.'}


def _event(db, draft_id, revision, event):
    db.execute('''INSERT INTO application_external_events(draft_id,revision,event,at)
        VALUES (?,?,?,?)''', (draft_id,revision,event,now()))


def authorize(db, draft_id, *, external_send_consent=False, application_form_checked=False,
              resume_confirmed=False):
    if not (external_send_consent is True and application_form_checked is True and resume_confirmed is True):
        raise SubmissionError('All three explicit external submission confirmations are required')
    draft, job = _source(db,draft_id)
    if application_review.status(db,draft) != 'APPROVED_FOR_MANUAL':
        raise SubmissionError('A current reviewed and owner-approved draft is required')
    existing = db.execute('SELECT state,revision FROM application_external_submissions WHERE draft_id=?',
                          (draft_id,)).fetchone()
    if existing and (existing['state'] != 'AUTHORIZED' or existing['revision'] == draft['revision']):
        raise SubmissionError('Submission authorization already exists; duplicates or uncertain outcomes cannot be resent')
    timestamp = now()
    db.execute('''INSERT INTO application_external_submissions
        (draft_id,revision,provider,board,external_id,state,authorized_at)
        VALUES (?,?,?,?,?,'AUTHORIZED',?)
        ON CONFLICT(draft_id) DO UPDATE SET
          revision=excluded.revision,provider=excluded.provider,board=excluded.board,
          external_id=excluded.external_id,state='AUTHORIZED',authorized_at=excluded.authorized_at,
          sent_at='',completed_at='',confirmation_id='',error_code='' ''',
        (draft_id,draft['revision'],job['provider'],job['board'],job['external_id'],timestamp))
    _event(db,draft_id,draft['revision'],'OWNER_AUTHORIZED_EXTERNAL_SUBMISSION')
    return {'draft_id':draft_id,'state':'AUTHORIZED','external_action_performed':False}


def cancel_authorization(db, draft_id):
    # Revoke a permission only when no external attempt started.
    if type(draft_id) is not int or draft_id < 1:
        raise SubmissionError('Invalid draft ID')
    row=db.execute('SELECT revision,state FROM application_external_submissions WHERE draft_id=?',
                   (draft_id,)).fetchone()
    if row is None or row['state']!='AUTHORIZED':
        raise SubmissionError('Only unsent authorization can be canceled; reconcile uncertain deliveries manually')
    changed=db.execute("DELETE FROM application_external_submissions WHERE draft_id=? AND state='AUTHORIZED'",
                       (draft_id,))
    if changed.rowcount!=1:
        raise SubmissionError('Authorization state changed; cannot cancel')
    _event(db,draft_id,row['revision'],'OWNER_CANCELED_UNSENT_AUTHORIZATION')
    return {'draft_id':draft_id,'state':'CANCELED_BEFORE_SEND','external_action_performed':False}


def list_submissions(db):
    return [dict(row) for row in db.execute('''SELECT draft_id,revision,provider,board,state,
        authorized_at,sent_at,completed_at,confirmation_id,error_code
        FROM application_external_submissions ORDER BY authorized_at DESC LIMIT 200''')]


def submission_history(db, draft_id):
    if type(draft_id) is not int or draft_id < 1:
        raise SubmissionError('Invalid draft ID')
    # No credentials, personal details or resume bytes ever stored in audit events.
    return [dict(row) for row in db.execute('''SELECT revision,event,at FROM application_external_events
                WHERE draft_id=? ORDER BY id ASC''',(draft_id,))]


def count_verified(db):
    return db.execute('''SELECT COUNT(*) FROM application_external_submissions
                         WHERE state='SUBMITTED_VERIFIED' AND confirmation_id!='' ''').fetchone()[0]


def _resume_file(data_dir: Path, label: str):
    if not isinstance(label,str) or not RESUME.fullmatch(label) or '..' in label:
        raise SubmissionError('Set a safe PDF filename in your private applicant profile')
    folder = data_dir / 'resumes'
    if folder.is_symlink():
        raise SubmissionError('Resume directory cannot be a symlink')
    path = folder / label
    if path.is_symlink() or not path.is_file():
        raise SubmissionError('Genuine PDF resume missing from private data/resumes folder')
    if path.stat().st_size > MAX_RESUME_BYTES:
        raise SubmissionError('Resume exceeds 5 MB')
    with path.open('rb') as file:
        pdf = file.read(MAX_RESUME_BYTES+1)
    if not pdf.startswith(b'%PDF-') or len(pdf) > MAX_RESUME_BYTES or len(pdf)<20:
        raise SubmissionError('Resume must be a genuine PDF under 5 MB')
    return label,pdf


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SubmissionError('Provider redirect blocked',code='PROVIDER_REDIRECT',possible_send=req.get_method()=='POST')


def _multipart(fields, resume_name, pdf):
    boundary = '----altron-' + secrets.token_hex(20)
    encoded = []
    for name,value in fields.items():
        encoded.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode('utf-8'))
    encoded.append((f'--{boundary}\r\nContent-Disposition: form-data; '
                    f'name="resume"; filename="resume.pdf"\r\n'
                    f'Content-Type: application/pdf\r\n\r\n').encode('utf-8'))
    encoded.extend([pdf,b'\r\n',f'--{boundary}--\r\n'.encode('ascii')])
    return b''.join(encoded), 'multipart/form-data; boundary='+boundary


def _json_response(req, transport, *, possible_send=False):
    try:
        with transport.open(req,timeout=12) as response:
            if response.status != 200:
                raise SubmissionError('Unexpected provider response', code='PROVIDER_HTTP', possible_send=possible_send)
            if 'application/json' not in response.headers.get('Content-Type','').lower():
                raise SubmissionError('Provider did not return JSON',code='PROVIDER_FORMAT',possible_send=possible_send)
            data = response.read(MAX_REPLY_BYTES+1)
        if len(data)>MAX_REPLY_BYTES:
            raise SubmissionError('Provider response too large',code='PROVIDER_OVERSIZE',possible_send=possible_send)
        return json.loads(data.decode('utf-8'))
    except HTTPError as exc:
        raise SubmissionError('Provider HTTP rejection or rate limit',code='PROVIDER_HTTP_'+str(exc.code),possible_send=possible_send) from exc
    except (URLError,OSError,TimeoutError,UnicodeError,ValueError) as exc:
        if isinstance(exc,SubmissionError):
            raise
        raise SubmissionError('Provider communication outcome uncertain' if possible_send else 'Provider preflight unavailable',
                              code='NETWORK_OR_FORMAT',possible_send=possible_send) from exc


def lever_submit(job, profile, cover_letter, data_dir: Path, *, environ=None, opener=None):
    """Official Lever v0 employer Postings API; only with employer-issued key.

    GET confirms the posting identity and hosted URL before sending any PII.
    POST sends a real multipart application, never a simulated success.
    """
    env = os.environ if environ is None else environ
    caps = capabilities(env)
    if not caps['lever_enabled'] or caps['enabled_site'] != job['board']:
        raise SubmissionError('Lever employer-side API access is not configured for this specific board',code='NO_AUTHORIZED_PROVIDER')
    region = env.get('ALTRON_LEVER_REGION','global')
    if region not in ('global','eu'):
        raise SubmissionError('Invalid Lever region')
    hostname = 'api.lever.co' if region=='global' else 'api.eu.lever.co'
    endpoint = f"https://{hostname}/v0/postings/{quote(job['board'])}/{quote(job['external_id'])}"
    transport = opener or build_opener(NoRedirect())
    # Live read-only preflight before any personal data is transmitted.
    posting = _json_response(Request(endpoint,headers={'Accept':'application/json'}),transport)
    if not isinstance(posting,dict) or posting.get('id') != job['external_id'] or posting.get('hostedUrl') != job['url']:
        raise SubmissionError('Posting identity or URL changed; do not send private data',code='POSTING_CHANGED')
    if not profile.get('full_name') or not profile.get('email'):
        raise SubmissionError('Applicant name and email required')
    resume_name,pdf = _resume_file(data_dir,profile.get('resume_label',''))
    fields={'name':profile['full_name'],'email':profile['email'],
            'phone':profile.get('phone',''),'comments':cover_letter}
    body,content_type = _multipart(fields,resume_name,pdf)
    # The documented API accepts ?key=...; it must never appear in logs or UI.
    # Only backend process memory sees this URL. Do not enable HTTP tracing.
    key = quote(env['ALTRON_LEVER_API_KEY'],safe='')
    request = Request(endpoint+'?key='+key,data=body,
        headers={'Content-Type':content_type,'Accept':'application/json','User-Agent':'ALTRON-VerifiedSubmission/1.0'},
        method='POST')
    result = _json_response(request,transport,possible_send=True)
    receipt = result.get('applicationId') if isinstance(result,dict) else None
    if not isinstance(result,dict) or result.get('ok') is not True or not isinstance(receipt,str) or not RECEIPT.fullmatch(receipt):
        raise SubmissionError('Provider did not return authenticated success and valid applicationId',
                              code='NO_CONFIRMATION',possible_send=True)
    return receipt


def preflight(db, draft_id, *, data_dir: Path, environ=None):
    draft,job = _source(db,draft_id)
    entry = db.execute('SELECT * FROM application_external_submissions WHERE draft_id=?',(draft_id,)).fetchone()
    if entry is None or entry['state'] != 'AUTHORIZED' or entry['revision'] != draft['revision']:
        raise SubmissionError('Current explicit external authorization required')
    if application_review.status(db,draft)!='APPROVED_FOR_MANUAL':
        raise SubmissionError('Draft or profile changed or application already reported; review again')
    profile = job_preparation.get_profile(db)
    if not profile['configured']:
        raise SubmissionError('Applicant profile missing')
    if job['provider'] != entry['provider'] or job['board'] != entry['board'] or job['external_id'] != entry['external_id']:
        raise SubmissionError('Job reference changed; refuse submission')
    env = os.environ if environ is None else environ
    if not capabilities(env)['lever_enabled'] or capabilities(env)['enabled_site'] != job['board']:
        raise SubmissionError('Employer-authorized Lever integration is not configured',code='NO_AUTHORIZED_PROVIDER')
    _resume_file(data_dir,profile.get('resume_label',''))
    return draft,job,profile


def reserve(db, draft_id):
    """Atomically reserve one and only one outbound attempt."""
    changed = db.execute('''UPDATE application_external_submissions SET state='SENDING',sent_at=?,error_code=''
       WHERE draft_id=? AND state='AUTHORIZED' ''',(now(),draft_id))
    if changed.rowcount != 1:
        raise SubmissionError('Application already reserved or sent; duplicate prevented')
    revision = db.execute('SELECT revision FROM application_external_submissions WHERE draft_id=?',
                         (draft_id,)).fetchone()['revision']
    _event(db,draft_id,revision,'SEND_RESERVED')


def finalize(db,draft_id,*,receipt=None,error_code=''):
    state = 'SUBMITTED_VERIFIED' if receipt is not None else 'OUTCOME_UNKNOWN'
    changed = db.execute('''UPDATE application_external_submissions
       SET state=?,completed_at=?,confirmation_id=?,error_code=?
       WHERE draft_id=? AND state='SENDING' ''',
       (state,now(),receipt or '',error_code,draft_id))
    if changed.rowcount != 1:
        raise SubmissionError('Submission state changed during external request',code='STATE_CONFLICT',possible_send=True)
    revision = db.execute('SELECT revision FROM application_external_submissions WHERE draft_id=?',
                         (draft_id,)).fetchone()['revision']
    _event(db,draft_id,revision,state)
    return {'draft_id':draft_id,'status':state,'confirmation_id':receipt or '',
            'provider_verified':receipt is not None,'external_action_performed':True}


def execute(db_factory, draft_id, data_dir, *, environ=None, adapter=lever_submit):
    """Reserve/commit before sending; never automatically retry an ambiguous POST.

    db_factory must return a context manager that commits on successful exit.
    """
    with db_factory() as db:
        draft,job,profile=preflight(db,draft_id,data_dir=Path(data_dir),environ=environ)
        cover=draft['cover_letter']
        reserve(db,draft_id)
    try:
        receipt=adapter(job,profile,cover,Path(data_dir),environ=environ)
        if not isinstance(receipt,str) or not RECEIPT.fullmatch(receipt):
            raise SubmissionError('Adapter did not return a valid confirmation receipt',
                                  code='INVALID_RECEIPT',possible_send=True)
    except SubmissionError as err:
        with db_factory() as db:
            finalize(db,draft_id,error_code=err.code)
        return {'draft_id':draft_id,'status':'OUTCOME_UNKNOWN',
                'provider_verified':False,'external_action_performed':err.possible_send,
                'reason':'No verified confirmation. Do NOT retry automatically; inspect provider account.'}
    except Exception:
        # A possibly sent POST may have succeeded despite an unexpected exception.
        with db_factory() as db:
            finalize(db,draft_id,error_code='UNEXPECTED_ADAPTER_EXCEPTION')
        return {'draft_id':draft_id,'status':'OUTCOME_UNKNOWN','provider_verified':False,
                'external_action_performed':True,
                'reason':'Uncertain provider result. Manual reconciliation required.'}
    with db_factory() as db:
        return finalize(db,draft_id,receipt=receipt)
