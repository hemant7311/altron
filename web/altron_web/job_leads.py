"""Safe, manual job-lead ingestion; never claims provider verification or submission.

External provider adapters must be added separately after authorization.
"""
import json
import sqlite3
from urllib.parse import urlparse

ALLOWED_HOSTS = {
    'LinkedIn': ('linkedin.com',),
    'Indeed': ('indeed.com', 'indeed.co.in'),
    'WorkIndia': ('workindia.in',),
    'Apna': ('apna.co',),
}


def validate_lead(platform: str, url: str, title: str, company: str):
    if platform not in ALLOWED_HOSTS:
        raise ValueError('Unsupported job platform')
    if any(not isinstance(v, str) or not v.strip() for v in (url, title, company)):
        raise ValueError('Job URL, title and company required')
    if len(url) > 2048 or len(title) > 200 or len(company) > 200:
        raise ValueError('Job field too long')
    parsed = urlparse(url)
    host = (parsed.hostname or '').lower().rstrip('.')
    if (parsed.scheme != 'https' or parsed.username or parsed.password or
            parsed.port not in (None, 443) or any(c.isspace() for c in url) or
            not any(host == d or host.endswith('.' + d) for d in ALLOWED_HOSTS[platform])):
        raise ValueError('Job URL must be a supported HTTPS platform domain')
    if not parsed.path or parsed.path == '/':
        raise ValueError('Job listing must have a specific URL')
    return platform, url.strip(), title.strip(), company.strip()


def install(db: sqlite3.Connection):
    db.execute('''CREATE TABLE IF NOT EXISTS job_leads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      platform TEXT NOT NULL,
      url TEXT NOT NULL UNIQUE,
      title TEXT NOT NULL,
      company TEXT NOT NULL,
      location TEXT NOT NULL DEFAULT '',
      required_skills TEXT NOT NULL DEFAULT '[]',
      match_score INTEGER,
      state TEXT NOT NULL DEFAULT 'NEEDS_REVIEW' CHECK(state IN ('NEEDS_REVIEW','REVIEWED','ARCHIVED')),
      source_state TEXT NOT NULL DEFAULT 'USER_SUPPLIED_UNVERIFIED',
      created_at TEXT NOT NULL
    )''')


def score(required_skills, profile_skills):
    if not required_skills or not profile_skills:
        return None
    needed = {s.strip().casefold() for s in required_skills if isinstance(s, str) and s.strip()}
    owned = {s.strip().casefold() for s in profile_skills if isinstance(s, str) and s.strip()}
    if not needed or not owned:
        return None
    return round(len(owned & needed) / len(needed) * 100)


def add(db, *, platform, url, title, company, location='', required_skills=None,
        profile_skills=None, created_at):
    platform, url, title, company = validate_lead(platform, url, title, company)
    required_skills = required_skills if required_skills is not None else []
    if not isinstance(required_skills, list) or len(required_skills) > 40 or any(not isinstance(s, str) or len(s) > 100 for s in required_skills):
        raise ValueError('Invalid skills list')
    if not isinstance(location, str) or len(location) > 200:
        raise ValueError('Invalid location')
    match = score(required_skills, profile_skills or [])
    try:
        row = db.execute('''INSERT INTO job_leads
          (platform,url,title,company,location,required_skills,match_score,created_at)
          VALUES (?,?,?,?,?,?,?,?)''',
          (platform,url,title,company,location.strip(),json.dumps(required_skills),match,created_at))
    except sqlite3.IntegrityError as exc:
        raise ValueError('Duplicate job URL already saved') from exc
    return {'id':row.lastrowid,'state':'NEEDS_REVIEW','source_state':'USER_SUPPLIED_UNVERIFIED',
            'match_score':match,'submitted':False}


def list_leads(db):
    return [dict(x) for x in db.execute('''SELECT id,platform,url,title,company,location,
      required_skills,match_score,state,source_state,created_at
      FROM job_leads ORDER BY id DESC LIMIT 200''')]
