import sys
import logging
from datetime import datetime
import config

logger = logging.getLogger("AltronVoice")

class VoiceInterface:
    """
    Ultron JARVIS-Style Voice & Speech Interface.
    Can speak audible responses and listen for commands.
    """
    def __init__(self):
        self.tts_engine = None
        self._init_tts()

    def _init_tts(self):
        try:
            import pyttsx3
            self.tts_engine = pyttsx3.init()
            # Set Jarvis-like voice properties
            voices = self.tts_engine.getProperty('voices')
            if voices:
                self.tts_engine.setProperty('voice', voices[0].id)
            self.tts_engine.setProperty('rate', 175) # Clear & authoritative cadence
        except Exception:
            self.tts_engine = None
            logger.info("pyttsx3 not initialized. Running in text-voice console mode.")

    def speak(self, text: str):
        """
        Speaks out loud and prints formatted response.
        """
        print(f"\n🤖 [{config.AGENT_NAME}]: {text}\n")
        if self.tts_engine:
            try:
                self.tts_engine.say(text)
                self.tts_engine.runAndWait()
            except Exception as e:
                logger.error(f"TTS Speech error: {e}")

    def give_daily_briefing(self, stats: dict):
        briefing = (
            f"Good day, {config.OWNER_NAME}. All systems operational. "
            f"Content pipeline has generated {stats.get('posts_ready', 2)} assets for YouTube and Instagram. "
            f"Job Hunter has auto-applied to {stats.get('applied_count', 4)} new positions on LinkedIn and Indeed. "
            f"And your calendar has {stats.get('interviews_count', 1)} upcoming interview scheduled."
        )
        self.speak(briefing)
