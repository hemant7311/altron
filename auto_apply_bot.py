import logging
from typing import Dict, Any, List
from datetime import datetime
import config
from job_hunter import JobHunter

logger = logging.getLogger("AltronAutoApply")


class AutoApplyBot:
    """
    Career Discovery & Application Draft Assistant.
    Discovers real jobs via permitted APIs, matches skills, and saves drafts
    requiring explicit user approval before external submission.
    """

    def __init__(self, profile_file: str = "applicant_profile.json"):
        self.profile_path = config.BASE_DIR / profile_file
        self.applications_tracker = config.BASE_DIR / "auto_applied_jobs.json"
        self.profile = self.load_profile()
        self.hunter = JobHunter(resume_profile=self.profile)

    def load_profile(self) -> Dict[str, Any]:
        default_profile = {
            "full_name": config.OWNER_NAME,
            "current_city": "Remote",
            "target_roles": ["Full Stack Developer", "Digital Marketing Specialist"],
            "technical_skills": ["Node.js", "React", "Python"],
            "digital_marketing_skills": ["SEO", "Meta Ads", "Google Ads"],
            "experience_years": "2+",
            "notice_period": "Immediate",
        }
        return config.atomic_read_json(self.profile_path, default=default_profile)

    def run_auto_apply_cycle(self) -> List[Dict[str, Any]]:
        logger.info("Discovering real matching job openings (approval required before applying)...")
        roles = self.profile.get("target_roles") or ["Developer"]
        discovered = self.hunter.scan_job_openings(query=roles[0], limit=8)

        existing = config.atomic_read_json(self.applications_tracker, default=[])
        existing_ids = {item.get("external_job_id") or item.get("id") for item in existing}

        drafts: List[Dict[str, Any]] = []
        for job in discovered:
            if job["external_job_id"] in existing_ids:
                continue
            record = {
                "id": job["external_job_id"],
                "external_job_id": job["external_job_id"],
                "source": job["source"],
                "title": job["title"],
                "company": job["company"],
                "location": job["location"],
                "apply_url": job["apply_url"],
                "status": "DISCOVERED_AWAITING_APPROVAL",
                "discovered_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            config.atomic_append_json(self.applications_tracker, record, prepend=True)
            drafts.append(record)
        return drafts

    def answer_screening_questions(self, question: str) -> str:
        q = question.lower()
        if "experience" in q:
            return str(self.profile.get("experience_years", "2+"))
        if "notice period" in q or "join" in q:
            return str(self.profile.get("notice_period", "Immediate"))
        if "city" in q or "location" in q:
            return str(self.profile.get("current_city", "Remote"))
        return "Available to discuss verified qualifications listed on my resume."
