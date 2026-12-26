"""Verified job discovery and matching. No synthetic live listings or submissions."""
import logging
from urllib.parse import urlparse
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger(__name__)
PLATFORMS = ('LinkedIn', 'Indeed', 'WorkIndia', 'Apna')


def valid_job(job: Dict[str, Any]) -> bool:
    if not isinstance(job, dict):
        return False
    if not all(isinstance(job.get(k), str) and job[k].strip()
               for k in ('id', 'title', 'company', 'url')):
        return False
    parsed = urlparse(job['url'])
    return (parsed.scheme == 'https' and bool(parsed.hostname)
            and not parsed.username and not parsed.password
            and not any(c.isspace() for c in job['url']))


class JobHunter:
    """Uses explicitly supplied providers, never pretends to have a live connector."""
    def __init__(self, resume_profile=None, providers=None):
        self.profile = resume_profile if resume_profile is not None else {}
        self.providers = providers if providers is not None else {}

    def scan_job_openings(self, platforms=None):
        jobs, seen = [], set()
        targets = PLATFORMS if platforms is None else platforms
        for platform in targets:
            provider = self.providers.get(platform)
            if platform not in PLATFORMS or provider is None:
                continue
            try:
                results = provider.search(self.profile)
                for raw in results:
                    if not valid_job(raw):
                        continue
                    key = (platform.casefold(), raw['id'].strip())
                    if key in seen:
                        continue
                    seen.add(key)
                    jobs.append({**raw, 'platform': platform, 'status': 'DISCOVERED',
                                 'match_score': self.match_score(raw)})
            except Exception:
                logger.exception('Job discovery failed for %s', platform)
        return jobs

    def match_score(self, job):
        required = job.get('required_skills')
        if not isinstance(required, list) or not required:
            return None  # Unknown is not an invented 95% match.
        norm = lambda xs: {s.strip().casefold() for s in xs
                           if isinstance(s, str) and s.strip()}
        needed = norm(required)
        owned = norm(self.profile.get('skills', []))
        return round(100 * len(needed & owned) / len(needed)) if needed else None

    def auto_apply(self, job):
        return {'job_id': job.get('id'), 'platform': job.get('platform'),
                'status': 'NOT_SUBMITTED',
                'reason': 'Submit through a verified, authorized adapter; none configured.'}

    def generate_cover_letter(self, job_title, company):
        name = self.profile.get('name') or self.profile.get('full_name') or ''
        return (f'Dear Hiring Team at {company},\n\n'
                f'I am interested in the {job_title} role and would welcome '
                f'the opportunity to discuss my qualifications.\n\nBest regards,\n{name}')
