import json
import logging
import random
from datetime import datetime
from typing import Dict, Any, List
from google import genai
from google.genai import types
import config
from news_scraper import NewsRadar

logger = logging.getLogger("AltronBrain")


class ContentBrain:
    """
    Ultron AI Content Brain powered by Google Gemini.
    Distinguishes real AI-generated output from explicit fallback states.
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or config.GEMINI_API_KEY
        self.radar = NewsRadar()
        if self.api_key:
            self.client = genai.Client(api_key=self.api_key)
        else:
            self.client = None
            logger.warning("GEMINI_API_KEY not configured.")

        self.system_prompt = (
            f"You are {config.AGENT_NAME}, an autonomous executive content strategist.\n"
            f"Your owner is '{config.OWNER_NAME}'.\n"
            "Expertise: Daily AI news, Digital Marketing, Lead Generation, YouTube Shorts/Reels, and long-form scripts.\n"
            "Language: Hinglish, Hindi, or English matching the request."
        )

    def pick_trending_topic(self) -> str:
        news = self.radar.fetch_trending_topics(max_items=3)
        if news and news[0].get("title"):
            return news[0]["title"]
        return random.choice(config.NICHE_TOPICS)

    def generate_daily_content_package(self, focus_topic: str = None) -> Dict[str, Any]:
        topic = focus_topic or self.pick_trending_topic()
        today = datetime.now().strftime("%Y-%m-%d")

        if not self.client:
            return self._fallback_content_package(topic, today, "GEMINI_API_KEY not configured")

        prompt = f"""
Plan today's viral content package for our channels.
Target Topic: "{topic}"

Produce valid JSON matching this exact structure:
{{
  "topic": "{topic}",
  "date": "{today}",
  "youtube_short_reel": {{
    "hook_3_sec": "First 3 seconds attention grabber",
    "video_script": "Word-for-word 45-60s script with [Visual] and [Voice] cues",
    "cta": "Call to action",
    "hashtags": ["#AIUpdates", "#DigitalMarketing"]
  }},
  "youtube_long_form": {{
    "title_options": ["Title 1", "Title 2"],
    "thumbnail_concept": "Visual description for thumbnail",
    "description_seo": "SEO description",
    "tags": ["tag1", "tag2"],
    "script_outline": ["Intro hook", "Point 1", "Point 2", "Conclusion"]
  }},
  "instagram": {{
    "caption": "Engaging caption",
    "carousel_slides": ["Slide 1", "Slide 2", "Slide 3"],
    "reels_audio_recommendation": "Trending audio style",
    "hashtags": ["#tag1", "#tag2"]
  }},
  "facebook": {{
    "post_content": "Discussion-focused post",
    "engagement_question": "Question for comments"
  }}
}}
Respond ONLY with valid JSON.
"""
        try:
            response = self.client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=self.system_prompt,
                    response_mime_type="application/json",
                    temperature=0.7,
                ),
            )
            if not response.text:
                raise ValueError("Gemini returned empty response text.")
            parsed = json.loads(response.text)
            parsed["source_type"] = "ai_generated"
            return parsed
        except Exception as exc:
            logger.error("Error generating Gemini content package: %s", exc)
            return self._fallback_content_package(topic, today, str(exc))

    def generate_comment_replies(self, comments: List[Dict[str, str]]) -> List[Dict[str, str]]:
        if not self.client:
            return [
                {
                    "comment_id": c.get("comment_id", ""),
                    "reply": "",
                    "source_type": "error",
                    "error": "GEMINI_API_KEY not configured",
                }
                for c in comments
            ]

        prompt = (
            f"Act as {config.AGENT_NAME}. Draft concise, friendly replies for these comments:\n"
            f"{json.dumps(comments, indent=2)}\n"
            "Return a JSON array of objects with 'comment_id' and 'reply'."
        )
        try:
            response = self.client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=self.system_prompt,
                    response_mime_type="application/json",
                ),
            )
            if not response.text:
                return []
            return json.loads(response.text)
        except Exception as exc:
            logger.error("Error drafting comment replies: %s", exc)
            return []

    def _fallback_content_package(self, topic: str, today: str, error_reason: str) -> Dict[str, Any]:
        return {
            "topic": topic,
            "date": today,
            "source_type": "fallback",
            "error": error_reason,
            "youtube_short_reel": {
                "hook_3_sec": f"Fallback draft for: {topic}",
                "video_script": "[Draft requires GEMINI_API_KEY to generate real script]",
                "cta": "Configure GEMINI_API_KEY in .env",
                "hashtags": ["#AIUpdates", "#DigitalMarketing"],
            },
            "youtube_long_form": {
                "title_options": [f"{topic} (Draft)"],
                "thumbnail_concept": "",
                "description_seo": "",
                "tags": [],
                "script_outline": [],
            },
            "instagram": {
                "caption": "",
                "carousel_slides": [],
                "reels_audio_recommendation": "",
                "hashtags": [],
            },
            "facebook": {
                "post_content": "",
                "engagement_question": "",
            },
        }
