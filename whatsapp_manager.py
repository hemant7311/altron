import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List
import config

logger = logging.getLogger("AltronWhatsAppManager")


class WhatsAppInterviewManager:
    """
    Drafts replies for incoming recruiter messages and stores proposed slots
    until confirmed via official WhatsApp Cloud API / Google Calendar API.
    """

    def __init__(self):
        self.scheduled_interviews_file = config.BASE_DIR / "scheduled_interviews.json"

    def process_incoming_message(self, sender: str, message_text: str) -> Dict[str, Any]:
        text_lower = (message_text or "").lower()
        is_interview_related = any(
            k in text_lower for k in ["interview", "call", "discussion", "hiring", "shortlisted", "meeting"]
        )

        if is_interview_related:
            proposed_time = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d at 03:00 PM IST")
            reply = (
                f"Hello {sender}! Thank you for reaching out. "
                f"Could we schedule a discussion around {proposed_time}? Please let me know what works best."
            )
            event = self.schedule_calendar_event(
                title=f"Proposed Interview with {sender}",
                time_str=proposed_time,
                attendee=sender,
            )
            return {
                "type": "INTERVIEW_INQUIRY",
                "sender": sender,
                "reply": reply,
                "approval_status": "DRAFT_AWAITING_APPROVAL",
                "proposed_slot": proposed_time,
                "event": event,
            }

        return {
            "type": "GENERAL_MESSAGE",
            "sender": sender,
            "approval_status": "DRAFT_AWAITING_APPROVAL",
            "reply": "Thank you for contacting me. I will review and respond shortly.",
        }

    def schedule_calendar_event(self, title: str, time_str: str, attendee: str) -> Dict[str, Any]:
        # Never mark confirmed without real Google Calendar API response
        event = {
            "event_id": f"proposed_{int(datetime.now().timestamp() * 1000)}",
            "title": title,
            "scheduled_slot": time_str,
            "attendee": attendee,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PROPOSED_AWAITING_GOOGLE_CALENDAR_API",
        }
        config.atomic_append_json(self.scheduled_interviews_file, event, prepend=True)
        logger.info("Saved proposed interview slot awaiting Calendar confirmation: %s", title)
        return event

    def get_upcoming_interviews(self) -> List[Dict[str, Any]]:
        return config.atomic_read_json(self.scheduled_interviews_file, default=[])
