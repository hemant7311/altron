import logging
from typing import List, Dict, Any
from datetime import datetime
import requests
import config

logger = logging.getLogger("AltronJobHunter")


class JobHunter:
    """
    Real permitted job discovery engine using public job APIs (Remotive & Arbeitnow).
    Never fabricates job listings or fake application confirmations.
    """

    def __init__(self, resume_profile: Dict[str, Any] = None):
        profile_path = config.BASE_DIR / "applicant_profile.json"
        self.profile = resume_profile or config.atomic_read_json(
            profile_path,
            default={
                "full_name": config.OWNER_NAME,
                "target_roles": ["Full Stack Developer", "Digital Marketing Specialist"],
                "technical_skills": ["Node.js", "React", "Python"],
                "digital_marketing_skills": ["SEO", "Meta Ads", "Google Ads"],
            },
        )
        self.applications_log_file = config.BASE_DIR / "job_applications_log.json"

    def scan_job_openings(self, query: str = "", limit: int = 10) -> List[Dict[str, Any]]:
        search_term = query or (self.profile.get("target_roles") or ["Developer"])[0]
        found_jobs: List[Dict[str, Any]] = []
        try:
            res = requests.get(
                "https://remotive.com/api/remote-jobs",
                params={"search": search_term, "limit": limit},
                timeout=15,
            )
            if res.status_code == 200:
                for job in res.json().get("jobs", []):
                    found_jobs.append({
                        "external_job_id": f"remotive_{job.get('id')}",
                        "source": "remotive",
                        "title": job.get("title", ""),
                        "company": job.get("company_name", ""),
                        "location": job.get("candidate_required_location", "Remote"),
                        "apply_url": job.get("url", ""),
                        "posted_date": job.get("publication_date", ""),
                        "status": "DISCOVERED_AWAITING_APPROVAL",
                    })
        except Exception as exc:
            logger.error("Job discovery request failed: %s", exc)
        return found_jobs

    def save_for_review(self, job: Dict[str, Any]) -> Dict[str, Any]:
        record = {
            **job,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "DRAFT_AWAITING_USER_APPROVAL",
        }
        config.atomic_append_json(self.applications_log_file, record, prepend=True)
        return record
