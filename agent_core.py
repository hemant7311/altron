import time
import logging
import config
from content_brain import ContentBrain
from auto_apply_bot import AutoApplyBot
from whatsapp_manager import WhatsAppInterviewManager
from social_connectors.youtube_connector import YouTubeConnector
from social_connectors.meta_connector import MetaConnector
from voice_interface import VoiceInterface

logger = logging.getLogger("UltronCore")


class UltronAutonomousAgent:
    """
    ALTRON Autonomous CLI Orchestrator.
    """

    def __init__(self):
        logger.info("Initializing %s Autonomous Core...", config.AGENT_NAME)
        self.brain = ContentBrain()
        self.job_bot = AutoApplyBot()
        self.whatsapp = WhatsAppInterviewManager()
        self.youtube = YouTubeConnector()
        self.meta = MetaConnector()
        self.voice = VoiceInterface()

    def run_full_autonomous_cycle(self):
        logger.info("Starting Autonomous Workflow Cycle")

        content_package = self.brain.generate_daily_content_package()
        queued_assets = 0

        yt_short = content_package.get("youtube_short_reel", {}) if isinstance(content_package, dict) else {}
        if yt_short:
            self.youtube.queue_upload(
                title=str(yt_short.get("hook_3_sec", "AI Marketing Draft"))[:100],
                description=yt_short.get("video_script", ""),
                tags=yt_short.get("hashtags", ["#AI", "#Marketing"]),
                video_type="short",
            )
            queued_assets += 1

        ig_data = content_package.get("instagram", {}) if isinstance(content_package, dict) else {}
        if ig_data.get("caption"):
            self.meta.publish_instagram_reel(
                caption=ig_data["caption"],
                hashtags=ig_data.get("hashtags", ["#AIUpdates"]),
            )
            queued_assets += 1

        fb_data = content_package.get("facebook", {}) if isinstance(content_package, dict) else {}
        if fb_data.get("post_content"):
            self.meta.publish_facebook_post(content=fb_data["post_content"])
            queued_assets += 1

        discovered_jobs = self.job_bot.run_auto_apply_cycle()
        interviews = self.whatsapp.get_upcoming_interviews()

        stats = {
            "posts_ready": queued_assets,
            "applied_count": len(discovered_jobs),
            "interviews_count": len(interviews),
        }
        self.voice.give_daily_briefing(stats)
        return stats

    def start_24_7_daemon(self, interval_seconds: int = None):
        wait_seconds = interval_seconds or (config.CHECK_INTERVAL_MINUTES * 60)
        self.voice.speak(f"{config.AGENT_NAME} is running background cycles every {wait_seconds // 60} minutes.")
        try:
            while True:
                try:
                    self.run_full_autonomous_cycle()
                except Exception as exc:
                    logger.error("Autonomous cycle failed cleanly (will retry next interval): %s", exc)
                time.sleep(wait_seconds)
        except KeyboardInterrupt:
            self.voice.speak("Agent shutting down cleanly.")
