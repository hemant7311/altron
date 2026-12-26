import sys, types, tempfile, unittest, json
from pathlib import Path
config = types.ModuleType('config')
sys.modules['config'] = config
from auto_apply_bot import AutoApplyBot

JOB = dict(id='job-1', title='SEO Executive', company='Fixture Company',
           url='https://example.org/jobs/1', required_skills=['SEO'])

class Provider:
    def search(self, profile):
        return [JOB]

class Adapter:
    def __init__(self, receipt):
        self.receipt, self.calls = receipt, 0
    def submit(self, job, profile):
        self.calls += 1
        return self.receipt

class SafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config.BASE_DIR = Path(tmp.name)

    def test_no_provider_never_submits(self):
        bot = AutoApplyBot()
        self.assertEqual(bot.run_auto_apply_cycle(), [])
        self.assertEqual(bot.get_verified_applications(), [])

    def test_existing_log_and_profile_preserved(self):
        p = config.BASE_DIR / 'applicant_profile.json'
        p.write_text(json.dumps({'full_name': 'Owner'}))
        log = config.BASE_DIR / 'auto_applied_jobs.json'
        log.write_text('[{"legacy": true}]')
        self.assertEqual(AutoApplyBot().profile, {'full_name': 'Owner'})
        self.assertEqual(json.loads(log.read_text()), [{'legacy': True}])

    def test_missing_profile_never_calls_adapter(self):
        adapter = Adapter({'confirmed': True, 'confirmation_id': 'external-1'})
        bot = AutoApplyBot(providers={'Indeed': Provider()}, adapters={'Indeed': adapter})
        self.assertEqual(bot.run_auto_apply_cycle(), [])
        self.assertEqual(adapter.calls, 0)

    def test_receipt_must_be_verified(self):
        bot = AutoApplyBot()
        with self.assertRaises(ValueError):
            bot._record_submission({**JOB, 'platform': 'Indeed'}, {'confirmed': False, 'confirmation_id': 'xyz'})
        self.assertEqual(bot.get_verified_applications(), [])

    def test_verified_receipt_and_dedup(self):
        (config.BASE_DIR / 'applicant_profile.json').write_text(json.dumps({
            'full_name': 'Owner', 'email': 'owner@test.org', 'phone': '+910001112222', 'skills': ['SEO']}))
        adapter = Adapter({'confirmed': True, 'confirmation_id': 'ext-123'})
        bot = AutoApplyBot(providers={'Indeed': Provider()}, adapters={'Indeed': adapter})
        self.assertEqual(len(bot.run_auto_apply_cycle()), 1)
        self.assertEqual(bot.run_auto_apply_cycle(), [])
        self.assertEqual(adapter.calls, 1)
        self.assertEqual(len(bot.get_verified_applications()), 1)

    def test_unverified_screening_answer_blocked(self):
        with self.assertRaises(ValueError):
            AutoApplyBot().answer_screening_questions('Are you willing to relocate?')

if __name__ == '__main__': unittest.main()
