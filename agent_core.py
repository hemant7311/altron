import time
import logging
from datetime import datetime
import config
from content_brain import ContentBrain
from auto_apply_bot import AutoApplyBot
from whatsapp_manager import WhatsAppInterviewManager
from social_connectors.youtube_connector import YouTubeConnector
from social_connectors.meta_connector import MetaConnector
from voice_interface import VoiceInterface

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s]: %(message)s"
)
logger = logging.getLogger("UltronCore")

class UltronAutonomousAgent:
    """
    ULTRON - Autonomous Executive AI Agent
    - Content Producer: YouTube, Instagram Reels, Facebook
    - Career Operator: Auto-Apply on WorkIndia, Indeed, LinkedIn, Apna
    - Comm & Schedule Manager: WhatsApp Recruiter Chat & Google Calendar
    - Voice Interface: Real-time status briefing (JARVIS persona)
    """
    def __init__(self):
        logger.info(f"⚡ Initializing {config.AGENT_NAME} Autonomous Core...")
        self.brain = ContentBrain()
        self.job_bot = AutoApplyBot()
        self.whatsapp = WhatsAppInterviewManager()
        self.youtube = YouTubeConnector()
        self.meta = MetaConnector()
        self.voice = VoiceInterface()

    def run_full_autonomous_cycle(self):
        """
        Executes one complete end-to-end operation cycle.
        """
        logger.info("==================================================")
        logger.info(f"🔥 [{config.AGENT_NAME}] Starting Autonomous Workflow Cycle")
        logger.info("==================================================")

        # 1. Content Pipeline (YouTube + Instagram + Facebook)
        logger.info("1️⃣ [CONTENT PIPELINE] Formulating today's AI & Marketing content...")
        content_package = self.brain.generate_daily_content_package(
            focus_topic="Daily AI Updates & Digital Marketing Automation 2026"
        )
        
        # Schedule YouTube Short & Long
        yt_short = content_package.get("youtube_short_reel", {})
        self.youtube.queue_upload(
            title=yt_short.get("hook_3_sec", "Top AI Marketing Hack"),
            description=yt_short.get("video_script", ""),
            tags=yt_short.get("hashtags", ["#AI", "#Marketing"]),
            video_type="short"
        )

        # Schedule Instagram Reel
        ig_data = content_package.get("instagram", {})
        self.meta.publish_instagram_reel(
            caption=ig_data.get("caption", "Automate with AI"),
            hashtags=ig_data.get("hashtags", ["#AIUpdates", "#DigitalMarketing"])
        )

        # Schedule Facebook Post
        fb_data = content_package.get("facebook", {})
        self.meta.publish_facebook_post(
            content=fb_data.get("post_content", "What AI tools are you leveraging today?")
        )

        # 2. Autonomous Job Hunter (LinkedIn, Indeed, WorkIndia, Apna)
        logger.info("2️⃣ [CAREER PIPELINE] Auto-Applying for verified job openings...")
        applied_jobs = self.job_bot.run_auto_apply_cycle()

        # 3. WhatsApp Interview & Calendar Sync Check
        logger.info("3️⃣ [COMMUNICATIONS] Checking recruiter messages & calendar slots...")
        interviews = self.whatsapp.get_upcoming_interviews()

        # 4. Voice Briefing
        stats = {
            "posts_ready": 3,
            "applied_count": len(applied_jobs),
            "interviews_count": len(interviews)
        }
        self.voice.give_daily_briefing(stats)

        logger.info(f"✨ [{config.AGENT_NAME}] Cycle Completed Successfully.")
        return stats

    def start_24_7_daemon(self, interval_seconds: int = 1800):
        """
        Runs continuously in the background every `interval_seconds`.
        """
        self.voice.speak(f"{config.AGENT_NAME} is now online and running autonomous background operations.")
        try:
            while True:
                self.run_full_autonomous_cycle()
                logger.info(f"⏳ Sleeping for {interval_seconds // 60} minutes until next cycle...")
                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            self.voice.speak("Agent shutting down. All logs and queues saved safely.")
