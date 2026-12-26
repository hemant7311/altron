import json, unittest, tempfile
from pathlib import Path
from test_auto_apply_bot import config
from whatsapp_manager import WhatsAppInterviewManager

class MessageSafetyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        config.BASE_DIR = Path(temp.name)

    def test_recruiter_requires_approval(self):
        bot = WhatsAppInterviewManager()
        result = bot.process_incoming_message('Recruiter', 'Interview tomorrow?')
        self.assertTrue(result['approval_required'])
        self.assertIsNone(result['scheduled'])
        self.assertIsNone(result['reply'])
        self.assertFalse(bot.scheduled_interviews_file.exists())
        self.assertEqual(json.loads(bot.pending_file.read_text())[0]['status'], 'PENDING_OWNER_APPROVAL')

    def test_calendar_cannot_claim_success(self):
        bot = WhatsAppInterviewManager()
        self.assertEqual(bot.schedule_calendar_event('Interview','tomorrow','HR')['status'], 'NOT_SCHEDULED')
        self.assertEqual(bot.get_upcoming_interviews(), [])

    def test_personal_message_not_replied_to(self):
        bot = WhatsAppInterviewManager()
        self.assertIsNone(bot.process_incoming_message('Friend', 'Hi!')['reply'])

if __name__ == '__main__': unittest.main()
