"""Review-only application preparation: never sends data to an employer.

A candidate's profile is owner-supplied, NOT independently verified. Job metadata
is copied from existing stored leads/ATS postings and may be outdated or false.
No auto-submit adapter is called from this module.
"""
import json
import re
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlparse

from .job_leads import score as skills_overlap

SOURCES = frozenset({'manual', 'ats'})
EMAIL = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


def _clean(value, *, required=False, limit=200):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Invalid applicant profile field')
    value = value.strip()
    if (required and not value) or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('Invalid applicant profile field')
    return value


def _words(values, *, max_count=40):
    if not isinstance(values, list) or len(values) > max_count:
        raise ValueError('Invalid skills or roles')
    out = []
    seen = set()
    for item in values:
        word = _clean(item, required=True, limit=100)
        if word.casefold() not in seen:
            out.append(word)
            seen.add(word.casefold())
    return out


def install(db: sqlite3.Connection):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS applicant_profile (
      id INTEGER PRIMARY KEY CHECK(id=1),
      full_name TEXT NOT NULL, email TEXT NOT NULL,
      phone TEXT NOT NULL DEFAULT '', current_city TEXT NOT NULL DEFAULT '',
      skills TEXT NOT NULL DEFAULT '[]', target_roles TEXT NOT NULL DEFAULT '[]',
      experience_years REAL, notice_period TEXT NOT NULL DEFAULT '',
      resume_label TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS application_drafts (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      job_source TEXT NOT NULL CHECK(job_source IN ('manual','ats')),
      source_job_id INTEGER NOT NULL,
      job_title TEXT NOT NULL, company TEXT NOT NULL,
      application_url TEXT NOT NULL,
      cover_letter TEXT NOT NULL,
      match_score INTEGER,
      matched_skills TEXT NOT NULL, missing_skills TEXT NOT NULL,
      review_notes TEXT NOT NULL,
      state TEXT NOT NULL DEFAULT 'REVIEW_REQUIRED' CHECK(state='REVIEW_REQUIRED'),
      updated_at TEXT NOT NULL,
      UNIQUE(job_source, source_job_id)
    );
    ''')
    # Non-destructive schema migration: existing V6 drafts remain review-only.
    columns = {row[1] for row in db.execute('PRAGMA table_info(application_drafts)')}
    if 'revision' not in columns:
        db.execute('ALTER TABLE application_drafts ADD COLUMN revision INTEGER NOT NULL DEFAULT 1')
    if 'profile_updated_at' not in columns:
        db.execute("ALTER TABLE application_drafts ADD COLUMN profile_updated_at TEXT NOT NULL DEFAULT ''")


def get_profile(db):
    row = db.execute('''SELECT full_name,email,phone,current_city,skills,target_roles,
       experience_years,notice_period,resume_label,updated_at FROM applicant_profile WHERE id=1''').fetchone()
    if row is None:
        return {'configured': False, 'full_name':'', 'email':'', 'phone':'',
                'current_city':'','skills':[],'target_roles':[],
                'experience_years':None,'notice_period':'','resume_label':''}
    data = dict(row)
    data['skills'] = json.loads(data['skills'])
    data['target_roles'] = json.loads(data['target_roles'])
    data['configured'] = True
    return data


def save_profile(db, profile, *, updated_at=None):
    name = _clean(profile['full_name'], required=True, limit=120)
    email = _clean(profile['email'], required=True, limit=254).lower()
    if not EMAIL.fullmatch(email):
        raise ValueError('Enter a valid applicant email')
    phone = _clean(profile.get('phone',''), limit=32)
    city = _clean(profile.get('current_city',''), limit=200)
    skills = _words(profile.get('skills',[]))
    roles = _words(profile.get('target_roles',[]))
    experience = profile.get('experience_years')
    if experience is not None and (isinstance(experience, bool) or
                                   not isinstance(experience,(int,float)) or
                                   not 0 <= experience <= 60):
        raise ValueError('Invalid years of experience')
    notice = _clean(profile.get('notice_period',''), limit=100)
    resume = _clean(profile.get('resume_label',''), limit=200)
    timestamp = updated_at or datetime.now(timezone.utc).isoformat()
    db.execute('''INSERT INTO applicant_profile
      (id,full_name,email,phone,current_city,skills,target_roles,experience_years,
       notice_period,resume_label,updated_at) VALUES (1,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET
      full_name=excluded.full_name,email=excluded.email,phone=excluded.phone,
      current_city=excluded.current_city,skills=excluded.skills,
      target_roles=excluded.target_roles,experience_years=excluded.experience_years,
      notice_period=excluded.notice_period,resume_label=excluded.resume_label,
      updated_at=excluded.updated_at''',
      (name,email,phone,city,json.dumps(skills),json.dumps(roles),experience,notice,resume,timestamp))
    return {'configured':True,'updated_at':timestamp,'submitted':False}


def _job(db, source, job_id):
    if source == 'manual':
        row = db.execute('''SELECT id,url,title,company,required_skills,source_state
                            FROM job_leads WHERE id=? AND state!='ARCHIVED' ''',(job_id,)).fetchone()
    else:
        row = db.execute('''SELECT id,url,title,company,source_state
                            FROM discovered_jobs WHERE id=?''',(job_id,)).fetchone()
    if not row:
        raise ValueError('Job not found')
    return dict(row)


def prepare(db, source, job_id, *, timestamp=None):
    if source not in SOURCES or isinstance(job_id, bool) or not isinstance(job_id,int) or job_id < 1:
        raise ValueError('Invalid job reference')
    # Never reopen a new draft after an external submission has started.
    has_external = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='application_external_submissions'").fetchone()
    if has_external:
        existing = db.execute('''SELECT s.state FROM application_external_submissions s
          JOIN application_drafts d ON d.id=s.draft_id
          WHERE d.job_source=? AND d.source_job_id=?''', (source,job_id)).fetchone()
        if existing and existing['state'] in ('SENDING','SUBMITTED_VERIFIED','OUTCOME_UNKNOWN'):
            raise ValueError('Existing external submission or uncertain outcome; do not prepare another application')
    profile = get_profile(db)
    if not profile['configured']:
        raise ValueError('Save your real applicant profile before preparing an application')
    job = _job(db,source,job_id)
    job['title'] = _clean(job['title'], required=True, limit=200)
    job['company'] = _clean(job['company'], required=True, limit=200)
    u = urlparse(job['url'])
    if u.scheme!='https' or not u.hostname:
        raise ValueError('Job URL is not a valid HTTPS link')
    required = json.loads(job['required_skills']) if source == 'manual' else []
    owned = {skill.casefold():skill for skill in profile['skills']}
    matching = [skill for skill in required if skill.casefold() in owned]
    missing = [skill for skill in required if skill.casefold() not in owned]
    match = skills_overlap(required,profile['skills'])
    notes = ['Job/company authenticity and vacancy status require independent review.',
             'No application has been submitted or sent.']
    if source == 'ats':
        notes.append('ATS feed provides no validated skill requirements here; match score is unknown.')
    else:
        notes.append('Required skills were entered manually; verify them against the original job listing.')
        if match is None:
            notes.append('Skill match is unknown because required skills or profile skills are missing.')
        if missing:
            notes.append('Missing skills are not assumed; verify eligibility before applying.')
    if not profile['resume_label']:
        notes.append('No resume reference saved. Attach a verified resume manually before applying.')
    # Avoid inventing achievements, education, experience or current availability.
    skill_sentence = ('The skills I have entered in my profile include: '+', '.join(profile['skills'][:8])+'. '
                      if profile['skills'] else '')
    cover = (f"Dear Hiring Team at {job['company']},\n\n"
             f"I am interested in the {job['title']} role. "
             f"{skill_sentence}I would appreciate the opportunity to discuss how my background "
             f"might align with the role's requirements.\n\n"
             f"Thank you for your consideration.\n\n"
             f"Sincerely,\n{profile['full_name']}")
    when = timestamp or datetime.now(timezone.utc).isoformat()
    row = db.execute('''INSERT INTO application_drafts
       (job_source,source_job_id,job_title,company,application_url,cover_letter,
        match_score,matched_skills,missing_skills,review_notes,updated_at,profile_updated_at)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
       ON CONFLICT(job_source,source_job_id) DO UPDATE SET
        job_title=excluded.job_title, company=excluded.company,
        application_url=excluded.application_url,
        cover_letter=excluded.cover_letter,match_score=excluded.match_score,
        matched_skills=excluded.matched_skills,missing_skills=excluded.missing_skills,
        review_notes=excluded.review_notes, updated_at=excluded.updated_at,
        profile_updated_at=excluded.profile_updated_at,
        revision=application_drafts.revision+1''',
       (source,job_id,job['title'],job['company'],job['url'],cover,
        match,json.dumps(matching),json.dumps(missing),json.dumps(notes),when,profile['updated_at']))
    existing = db.execute('SELECT id FROM application_drafts WHERE job_source=? AND source_job_id=?',(source,job_id)).fetchone()
    return {'id':existing['id'] if hasattr(existing,'keys') else existing[0],
            'state':'REVIEW_REQUIRED', 'match_score':match,
            'requires_manual_review':True,'submitted':False,'external_action_performed':False}


def list_drafts(db):
    result=[]
    for row in db.execute('''SELECT d.id,d.job_source,d.source_job_id,d.job_title,d.company,
        d.application_url,d.cover_letter,d.match_score,d.matched_skills,d.missing_skills,
        d.review_notes,d.state,d.updated_at,j.provider AS ats_provider
        FROM application_drafts d LEFT JOIN discovered_jobs j
          ON d.job_source='ats' AND j.id=d.source_job_id
        ORDER BY d.updated_at DESC,d.id DESC LIMIT 200'''):
        item = dict(row)
        for k in ('matched_skills','missing_skills','review_notes'):
            item[k] = json.loads(item[k])
        item['submitted'] = False
        result.append(item)
    return result
