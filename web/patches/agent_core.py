"""ALTRON orchestration: isolate failures, prioritize jobs, avoid fake counts."""
import logging
import time
import config
from content_brain import ContentBrain
from auto_apply_bot import AutoApplyBot
from whatsapp_manager import WhatsAppInterviewManager
from social_connectors.youtube_connector import YouTubeConnector
from social_connectors.meta_connector import MetaConnector
from voice_interface import VoiceInterface

logger = logging.getLogger('UltronCore')


class UltronAutonomousAgent:
    def __init__(self):
        self.brain = ContentBrain()
        self.job_bot = AutoApplyBot()
        self.whatsapp = WhatsAppInterviewManager()
        self.youtube = YouTubeConnector()
        self.meta = MetaConnector()
        self.voice = VoiceInterface()

    @staticmethod
    def _safe_call(label, operation):
        try:
            return operation()
        except Exception:
            logger.exception('Operation failed: %s', label)
            return None

    @staticmethod
    def _confirmed_publish(result):
        """Only count explicit provider acknowledgements; no hardcoded successes."""
        if not isinstance(result, dict):
            return False
        return (result.get('confirmed') is True and
                bool(result.get('provider_post_id')))

    def run_full_autonomous_cycle(self):
        logger.info('Starting ALTRON workflow: career tasks first')
        stats = {'posts_ready': 0, 'posts_confirmed': 0,
                 'applied_count': 0, 'interviews_count': 0, 'errors': []}

        applied = self._safe_call('job search and verified apply', self.job_bot.run_auto_apply_cycle)
        if applied is None:
            stats['errors'].append('job_hunter')
        else:
            stats['applied_count'] = len(applied)

        interviews = self._safe_call('calendar summary', self.whatsapp.get_upcoming_interviews)
        if interviews is None:
            stats['errors'].append('interviews')
        else:
            stats['interviews_count'] = len(interviews)

        package = self._safe_call('daily content package', lambda:
            self.brain.generate_daily_content_package(
                focus_topic='Daily AI Updates & Digital Marketing'))
        if isinstance(package, dict):
            short = package.get('youtube_short_reel') or {}
            insta = package.get('instagram') or {}
            facebook = package.get('facebook') or {}
            actions = [
                ('youtube', bool(short.get('video_script')),
                 lambda: self.youtube.queue_upload(
                     title=short.get('hook_3_sec', 'AI Update'),
                     description=short.get('video_script', ''),
                     tags=short.get('hashtags', []), video_type='short')),
                ('instagram', bool(insta.get('caption')),
                 lambda: self.meta.publish_instagram_reel(
                     caption=insta.get('caption', ''),
                     hashtags=insta.get('hashtags', []))),
                ('facebook', bool(facebook.get('post_content')),
                 lambda: self.meta.publish_facebook_post(
                     content=facebook.get('post_content', ''))),
            ]
            for name, has_content, action in actions:
                if not has_content:
                    continue
                stats['posts_ready'] += 1  # Package content only, not published media.
                result = self._safe_call(name, action)
                if self._confirmed_publish(result):
                    stats['posts_confirmed'] += 1
                else:
                    logger.warning('%s not verified published', name)
        else:
            stats['errors'].append('content')

        self._safe_call('voice briefing', lambda: self.voice.give_daily_briefing(stats))
        return stats

    def start_24_7_daemon(self, interval_seconds=1800):
        if not isinstance(interval_seconds, int) or interval_seconds < 60:
            raise ValueError('interval_seconds must be >= 60')
        logger.warning('Continuous daemon started; daily scheduling and deployment are separate')
        try:
            while True:
                self.run_full_autonomous_cycle()
                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            logger.info('ALTRON daemon stopped')
