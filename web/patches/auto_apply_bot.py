"""Application tracker with explicit, verifiable submission receipts.

No automatic platform submissions until a user-authorized adapter is supplied.
No applicant details are fabricated or defaulted to placeholder contact data.
"""
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse
import config
from job_hunter import JobHunter, valid_job

logger = logging.getLogger('AltronAutoApply')


class AutoApplyBot:
    def __init__(self, profile_file='applicant_profile.json', providers=None, adapters=None):
        self.profile_path = config.BASE_DIR / profile_file
        self.applications_tracker = config.BASE_DIR / 'auto_applied_jobs.json'
        self.db_path = config.BASE_DIR / 'application_receipts.sqlite3'
        self.profile = self.load_profile()
        self.hunter = JobHunter(self.profile, providers=providers)
        self.adapters = adapters if adapters is not None else {}
        self._init_database()

    def load_profile(self) -> Dict[str, Any]:
        if not self.profile_path.exists():
            return {}
        with self.profile_path.open(encoding='utf-8') as stream:
            profile = json.load(stream)
        if not isinstance(profile, dict):
            raise ValueError('Applicant profile must be a JSON object')
        return profile

    def _init_database(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS applications (
                platform TEXT NOT NULL, job_id TEXT NOT NULL,
                company TEXT NOT NULL, title TEXT NOT NULL,
                confirmation_id TEXT NOT NULL, applied_at TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status='SUBMITTED_VERIFIED'),
                PRIMARY KEY(platform, job_id))''')

    def get_verified_applications(self):
        with sqlite3.connect(self.db_path) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                'SELECT * FROM applications ORDER BY applied_at DESC')]

    def run_auto_apply_cycle(self) -> List[Dict[str, Any]]:
        """Discover jobs; submit only through explicitly injected authorized adapters.

        A submission adapter must implement submit(job, profile) and return
        {confirmed: True, confirmation_id: non-empty string} *only* after an
        external platform acknowledges submission. Adapters are a trusted boundary.
        """
        results = []
        for job in self.hunter.scan_job_openings():
            if self._already_applied(job['platform'], job['id']):
                continue
            adapter = self.adapters.get(job['platform'])
            if adapter is None:
                logger.info('Manual application required: %s %s', job['platform'], job['id'])
                continue
            if not self._ready_to_apply(job):
                logger.warning('Skipping application: missing actual applicant profile data')
                continue
            try:
                receipt = adapter.submit(job, self.profile)
                verified = self._record_submission(job, receipt)
                if verified is not None:
                    results.append(verified)
            except Exception:
                logger.exception('Submission failed: %s %s', job['platform'], job['id'])
        return results

    def _ready_to_apply(self, job):
        if not valid_job(job):
            return False
        for key in ('full_name', 'email', 'phone'):
            value = self.profile.get(key)
            if not isinstance(value, str) or not value.strip():
                return False
            if 'example.com' in value.lower() or 'xxxxxxxx' in value.lower():
                return False
        return '@' in self.profile['email']

    def _already_applied(self, platform, job_id):
        with sqlite3.connect(self.db_path) as db:
            return db.execute('SELECT 1 FROM applications WHERE platform=? AND job_id=?',
                              (platform, str(job_id))).fetchone() is not None

    def _record_submission(self, job, receipt):
        """Only accept acknowledged submissions; discard anything unverified."""
        if (not valid_job(job) or not isinstance(receipt, dict)
                or receipt.get('confirmed') is not True
                or not isinstance(receipt.get('confirmation_id'), str)
                or not receipt['confirmation_id'].strip()):
            raise ValueError('Verified platform confirmation required')
        record = {
            'platform': job['platform'], 'job_id': job['id'], 'company': job['company'],
            'title': job['title'], 'confirmation_id': receipt['confirmation_id'],
            'applied_at': datetime.now(timezone.utc).isoformat(),
            'status': 'SUBMITTED_VERIFIED'
        }
        with sqlite3.connect(self.db_path) as db:
            inserted = db.execute('''INSERT OR IGNORE INTO applications
                (platform,job_id,company,title,confirmation_id,applied_at,status)
                VALUES (:platform,:job_id,:company,:title,:confirmation_id,:applied_at,:status)''', record)
        return record if inserted.rowcount else None

    def answer_screening_questions(self, question):
        """Do not invent answers. Owner must verify and approve screening responses."""
        raise ValueError('Owner approval and verified profile data required for screening answers')


if __name__ == '__main__':
    print(f'Total verified submissions: {len(AutoApplyBot().run_auto_apply_cycle())}')
