"""Safe WhatsApp interview triage: no auto-confirmation or fake calendar sync."""
import json
import logging
import uuid
from datetime import datetime, timezone
import config

logger = logging.getLogger('AltronWhatsAppManager')


class WhatsAppInterviewManager:
    def __init__(self):
        self.scheduled_interviews_file = config.BASE_DIR / 'scheduled_interviews.json'
        self.pending_file = config.BASE_DIR / 'pending_interview_approvals.json'

    def process_incoming_message(self, sender, message_text):
        lowered = message_text.casefold()
        interview = any(token in lowered for token in
                        ('interview', 'hiring', 'shortlisted', 'recruiter', 'meeting', 'hr call'))
        if interview:
            request = {'id': str(uuid.uuid4()), 'sender': sender,
                       'message': message_text, 'type': 'INTERVIEW_INQUIRY',
                       'status': 'PENDING_OWNER_APPROVAL',
                       'created_at': datetime.now(timezone.utc).isoformat()}
            self._append(self.pending_file, request)
            return {'type': 'INTERVIEW_INQUIRY', 'sender': sender,
                    'reply': None, 'scheduled': None,
                    'approval_required': True, 'request_id': request['id']}
        return {'type': 'GENERAL_MESSAGE', 'sender': sender, 'reply': None,
                'scheduled': None, 'approval_required': True}

    def _append(self, path, record):
        if path.exists():
            with path.open(encoding='utf-8') as stream:
                rows = json.load(stream)
            if not isinstance(rows, list):
                raise ValueError('Invalid event storage')
        else:
            rows = []
        rows.append(record)
        tmp = path.with_suffix(path.suffix + '.tmp')
        with tmp.open('w', encoding='utf-8') as stream:
            json.dump(rows, stream, indent=2)
        tmp.replace(path)

    def schedule_calendar_event(self, title, time_str, attendee):
        """No Google Calendar adapter here, so cannot confirm or create an event."""
        return {'title': title, 'scheduled_time': time_str, 'attendee': attendee,
                'status': 'NOT_SCHEDULED',
                'reason': 'Calendar provider confirmation and owner approval required'}

    def get_upcoming_interviews(self):
        """Returns only events previously confirmed by a real provider (none here)."""
        if not self.scheduled_interviews_file.exists():
            return []
        with self.scheduled_interviews_file.open(encoding='utf-8') as stream:
            events = json.load(stream)
        return [event for event in events if event.get('status') == 'PROVIDER_CONFIRMED'
                and event.get('provider_event_id')]
