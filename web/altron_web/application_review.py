"""Owner-controlled review and self-reported application audit trail.

This module never submits to a job platform and never labels user supplied
confirmation text as independent provider verification. The original draft
remains review-only; its revision binds any approval to exact prepared data.
"""
import sqlite3
from datetime import datetime, timezone

ATTESTATIONS = ('job_checked', 'profile_checked', 'letter_checked', 'resume_handled')


def now():
    return datetime.now(timezone.utc).isoformat()


def install(db: sqlite3.Connection):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS application_reviews (
      draft_id INTEGER PRIMARY KEY REFERENCES application_drafts(id),
      approved_revision INTEGER NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('APPROVED_FOR_MANUAL','USER_REPORTED_UNVERIFIED')),
      approved_at TEXT NOT NULL,
      reported_at TEXT,
      user_reference TEXT NOT NULL DEFAULT '',
      user_notes TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS application_review_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      draft_id INTEGER NOT NULL,
      revision INTEGER NOT NULL,
      event TEXT NOT NULL CHECK(event IN ('OWNER_APPROVED_FOR_MANUAL', 'USER_REPORTED_UNVERIFIED')),
      details TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_application_review_events_draft
      ON application_review_events(draft_id,id);
    ''')


def _loaded(db, draft_id):
    if type(draft_id) is not int or draft_id < 1:
        raise ValueError('Invalid application draft')
    draft = db.execute('''SELECT d.id,d.job_source,d.source_job_id,d.job_title,
      d.company,d.application_url,d.cover_letter,d.profile_updated_at,d.revision,
      p.updated_at AS current_profile_revision,
      r.approved_revision,r.state AS review_state,r.approved_at,r.reported_at,
      r.user_reference,r.user_notes
      FROM application_drafts d
      LEFT JOIN applicant_profile p ON p.id=1
      LEFT JOIN application_reviews r ON r.draft_id=d.id
      WHERE d.id=?''',(draft_id,)).fetchone()
    if draft is None:
        raise ValueError('Application draft not found')
    return dict(draft)


def _current_source(db, draft):
    if draft['job_source']=='manual':
        job = db.execute('''SELECT title,company,url,state FROM job_leads
                            WHERE id=?''',(draft['source_job_id'],)).fetchone()
        if not job or job['state']=='ARCHIVED':
            return False
    else:
        job = db.execute('''SELECT title,company,url FROM discovered_jobs
                            WHERE id=?''',(draft['source_job_id'],)).fetchone()
        if not job:
            return False
    return all(job[k]==draft[k2] for k,k2 in
               [('title','job_title'),('company','company'),('url','application_url')])


def status(db, draft):
    # History must be visible even after a profile edit or draft regeneration.
    if draft['review_state']=='USER_REPORTED_UNVERIFIED':
        return 'USER_REPORTED_UNVERIFIED'
    if (not draft['profile_updated_at'] or
            draft['profile_updated_at'] != draft['current_profile_revision'] or
            not _current_source(db, draft)):
        return 'REPREPARE_REQUIRED'
    if draft['review_state']=='APPROVED_FOR_MANUAL' and draft['approved_revision']==draft['revision']:
        return 'APPROVED_FOR_MANUAL'
    return 'REVIEW_REQUIRED'


def list_reviews(db):
    rows=db.execute('SELECT id FROM application_drafts ORDER BY id DESC LIMIT 200').fetchall()
    result=[]
    for row in rows:
        draft=_loaded(db,row['id'])
        result.append({'draft_id':draft['id'], 'revision':draft['revision'],
            'status':status(db,draft),'approved_at':draft['approved_at'],
            'reported_at':draft['reported_at'],'user_reference':draft['user_reference'],
            'user_notes':draft['user_notes'], 'provider_verified':False,
            'external_action_performed':False})
    return result


def approve(db, draft_id, attestations, *, at=None):
    if not isinstance(attestations,dict) or any(attestations.get(k) is not True for k in ATTESTATIONS):
        raise ValueError('All four owner review confirmations are required')
    draft=_loaded(db,draft_id)
    if draft['review_state']=='USER_REPORTED_UNVERIFIED':
        raise ValueError('Manual submission already reported for this draft; do not apply twice')
    current=status(db,draft)
    if current=='REPREPARE_REQUIRED':
        raise ValueError('Profile or job details changed: prepare a fresh draft first')
    if current=='APPROVED_FOR_MANUAL':
        raise ValueError('This draft revision is already approved')
    timestamp=at or now()
    db.execute('''INSERT INTO application_reviews
        (draft_id,approved_revision,state,approved_at,updated_at)
        VALUES (?,?,'APPROVED_FOR_MANUAL',?,?)
        ON CONFLICT(draft_id) DO UPDATE SET
        approved_revision=excluded.approved_revision,state='APPROVED_FOR_MANUAL',
        approved_at=excluded.approved_at,updated_at=excluded.updated_at''',
        (draft_id,draft['revision'],timestamp,timestamp))
    db.execute('''INSERT INTO application_review_events
       (draft_id,revision,event,created_at) VALUES (?,?,'OWNER_APPROVED_FOR_MANUAL',?)''',
       (draft_id,draft['revision'],timestamp))
    return {'draft_id':draft_id,'state':'APPROVED_FOR_MANUAL',
            'submitted':False,'provider_verified':False,'external_action_performed':False}


def record_manual(db, draft_id, *, owner_attests, reference='', notes='', at=None):
    if owner_attests is not True:
        raise ValueError('Explicit owner confirmation is required')
    if (not isinstance(reference,str) or len(reference)>200 or
            not isinstance(notes,str) or len(notes)>1000 or
            any(ord(c)<32 or ord(c)==127 for c in reference+notes)):
        raise ValueError('Invalid reference or notes')
    draft=_loaded(db,draft_id)
    # Never mix manual reports with an already authorized/attempted external send.
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='application_external_submissions'").fetchone()
    if exists and db.execute('SELECT 1 FROM application_external_submissions WHERE draft_id=?', (draft_id,)).fetchone():
        raise ValueError('External submission path already authorized; manual report blocked to avoid duplicates')
    if draft['review_state']=='USER_REPORTED_UNVERIFIED':
        raise ValueError('Submission already reported; duplicate blocked')
    current = status(db,draft)
    if current == 'REPREPARE_REQUIRED':
        raise ValueError('Profile or job details changed: prepare a fresh draft first')
    if current != 'APPROVED_FOR_MANUAL':
        raise ValueError('A current owner-approved draft is required first')
    timestamp=at or now()
    db.execute('''UPDATE application_reviews
       SET state='USER_REPORTED_UNVERIFIED',reported_at=?,user_reference=?,
           user_notes=?,updated_at=? WHERE draft_id=? AND approved_revision=?
           AND state='APPROVED_FOR_MANUAL' ''',
       (timestamp,reference.strip(),notes.strip(),timestamp,draft_id,draft['revision']))
    if db.execute('SELECT changes()').fetchone()[0]!=1:
        raise ValueError('Application status changed; reload and retry')
    db.execute('''INSERT INTO application_review_events
       (draft_id,revision,event,details,created_at)
       VALUES (?,?,'USER_REPORTED_UNVERIFIED',?,?)''',
       (draft_id,draft['revision'], 'Owner-provided note; not provider verified',timestamp))
    return {'draft_id':draft_id,'state':'USER_REPORTED_UNVERIFIED',
            'submitted_by_system':False,'provider_verified':False,
            'external_action_performed':False}


def history(db, draft_id):
    _loaded(db,draft_id)
    return [dict(r) for r in db.execute('''SELECT event,revision,details,created_at
       FROM application_review_events WHERE draft_id=? ORDER BY id''',(draft_id,))]
