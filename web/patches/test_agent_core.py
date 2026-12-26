import sys, types, unittest
from test_auto_apply_bot import config
from unittest.mock import Mock

# Lightweight stubs let us test orchestration without external accounts.
for name, cls in [('content_brain','ContentBrain'),('social_connectors.youtube_connector','YouTubeConnector'),
                  ('social_connectors.meta_connector','MetaConnector'),('voice_interface','VoiceInterface')]:
    if name not in sys.modules:
        module = types.ModuleType(name)
        setattr(module, cls, type(cls, (), {}))
        sys.modules[name] = module
import agent_core

class AgentTests(unittest.TestCase):
    def make_agent(self, job_result=None):
        a = agent_core.UltronAutonomousAgent.__new__(agent_core.UltronAutonomousAgent)
        a.job_bot = Mock()
        a.job_bot.run_auto_apply_cycle.return_value = [] if job_result is None else job_result
        a.whatsapp = Mock()
        a.whatsapp.get_upcoming_interviews.return_value = []
        a.brain = Mock()
        a.brain.generate_daily_content_package.return_value = {
            'youtube_short_reel': {'video_script':'A real script', 'hook_3_sec':'AI'},
            'instagram': {'caption':'Update'}, 'facebook': {'post_content':'Update'}}
        a.youtube = Mock()
        a.meta = Mock()
        a.voice = Mock()
        return a

    def test_no_false_publish_count(self):
        a = self.make_agent()
        stats = a.run_full_autonomous_cycle()
        self.assertEqual(stats['posts_ready'], 3)
        self.assertEqual(stats['posts_confirmed'], 0)
        self.assertEqual(stats['applied_count'], 0)

    def test_partial_failure_isolated(self):
        a = self.make_agent()
        a.job_bot.run_auto_apply_cycle.side_effect = RuntimeError('provider offline')
        stats = a.run_full_autonomous_cycle()
        self.assertEqual(stats['errors'], ['job_hunter'])
        a.youtube.queue_upload.assert_called_once()

    def test_explicit_provider_confirmation(self):
        a = self.make_agent()
        a.youtube.queue_upload.return_value = {'confirmed':True,'provider_post_id':'yt-1'}
        self.assertEqual(a.run_full_autonomous_cycle()['posts_confirmed'], 1)

    def test_daemon_interval_validation(self):
        with self.assertRaises(ValueError):
            self.make_agent().start_24_7_daemon(interval_seconds=0)

if __name__ == '__main__': unittest.main()
