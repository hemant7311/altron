import logging
from typing import Optional
import config

logger = logging.getLogger("AltronVoice")


class VoiceInterface:
    """
    Ultron Voice & Speech Interface (TTS + optional SpeechRecognition STT).
    """

    def __init__(self):
        self.tts_engine = None
        self._init_tts()

    def _init_tts(self):
        try:
            import pyttsx3

            self.tts_engine = pyttsx3.init()
            voices = self.tts_engine.getProperty("voices")
            if voices:
                self.tts_engine.setProperty("voice", voices[0].id)
            self.tts_engine.setProperty("rate", 175)
        except Exception as exc:
            self.tts_engine = None
            logger.info("pyttsx3 unavailable (%s). Using text-console mode.", exc)

    def speak(self, text: str):
        print(f"\n[{config.AGENT_NAME}]: {text}\n")
        if self.tts_engine:
            try:
                self.tts_engine.say(text)
                self.tts_engine.runAndWait()
            except Exception as exc:
                logger.error("TTS Speech error: %s", exc)

    def listen_once(self, timeout: int = 5) -> Optional[str]:
        try:
            import speech_recognition as sr

            recognizer = sr.Recognizer()
            with sr.Microphone() as source:
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=10)
            return recognizer.recognize_google(audio, language="en-IN")
        except Exception as exc:
            logger.warning("Microphone STT unavailable: %s", exc)
            return None

    def give_daily_briefing(self, stats: dict):
        briefing = (
            f"Status update for {config.OWNER_NAME}: "
            f"Content drafts prepared: {stats.get('posts_ready', 0)}. "
            f"Job openings discovered for review: {stats.get('applied_count', 0)}. "
            f"Recorded interview items: {stats.get('interviews_count', 0)}."
        )
        self.speak(briefing)
