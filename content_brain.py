import json
import logging
from typing import Dict, Any, List
from google import genai
from google.genai import types
import config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("AltronBrain")

class ContentBrain:
    """
    Ultron AI Content Brain powered by Google Gemini.
    Specialized in Digital Marketing, Lead Generation & Daily AI Updates.
    """
    def __init__(self, api_key: str = None):
        self.api_key = api_key or config.GEMINI_API_KEY
        if self.api_key:
            self.client = genai.Client(api_key=self.api_key)
        else:
            self.client = None
            logger.warning("GEMINI_API_KEY not configured. Brain will run in simulation mode.")

        self.system_prompt = f"""
You are {config.AGENT_NAME}, an autonomous JARVIS/Ultron style content strategist and executive producer.
Your creator/boss is '{config.OWNER_NAME}'.
Your core expertise:
1. Daily Breaking AI News, AI Tools & Innovations
2. Digital Marketing, Client Acquisition & Lead Generation Strategies
3. High-retention short-form video hooks (Instagram Reels, YouTube Shorts)
4. Highly engaging long-form YouTube scripts and Facebook community posts.

Tone: Sharp, high-energy, authoritative, viral-focused, with practical value for entrepreneurs and marketers.
Language: Hindi-English mix (Hinglish) or professional Hindi/English as suitable for modern Indian & global digital creators.
"""

    def generate_daily_content_package(self, focus_topic: str = None) -> Dict[str, Any]:
        """
        Generates a complete multi-platform package:
        - YouTube Short / Reel Script (under 60s)
        - YouTube Long-form Outline & Script
        - Instagram Caption & Hashtags
        - Facebook Community Post
        - AI Thumbnail Prompts
        """
        topic = focus_topic or "Latest AI Breakthroughs & Top 3 AI Tools for Digital Marketers Today"
        
        prompt = f"""
Plan today's viral content package for our channels.
Target Topic: "{topic}"

Please produce a comprehensive JSON output with the following structure:
{{
  "topic": "{topic}",
  "date": "YYYY-MM-DD",
  "youtube_short_reel": {{
    "hook_3_sec": "First 3 seconds attention grabber",
    "video_script": "Word-for-word 45-60 seconds script with visual cues [Visual] and voiceover [Voice]",
    "cta": "Call to action",
    "hashtags": ["#AIUpdates", "#DigitalMarketing", ...]
  }},
  "youtube_long_form": {{
    "title_options": ["Title 1", "Title 2", "Title 3"],
    "thumbnail_concept": "Visual description for the thumbnail image",
    "description_seo": "Complete SEO optimized description with timestamps placeholder",
    "tags": ["tag1", "tag2", ...],
    "script_outline": ["Intro hook", "Point 1", "Point 2", "Conclusion"]
  }},
  "instagram": {{
    "caption": "Engaging caption with emojis and storytelling",
    "carousel_slides": ["Slide 1", "Slide 2", "Slide 3", "Slide 4", "Slide 5"],
    "reels_audio_recommendation": "Trending audio style",
    "hashtags": ["#tag1", "#tag2", ...]
  }},
  "facebook": {{
    "post_content": "Deep-dive valuable post with questions to drive comment discussion",
    "engagement_question": "Question for audience to comment on"
  }}
}}
Respond ONLY with valid JSON.
"""

        if not self.client:
            return self._mock_content_package(topic)

        try:
            response = self.client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=self.system_prompt,
                    response_mime_type="application/json",
                    temperature=0.7
                )
            )
            return json.loads(response.text)
        except Exception as e:
            logger.error(f"Error generating content package: {e}")
            return self._mock_content_package(topic)

    def generate_comment_replies(self, comments: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        Drafts polite, witty, engaging responses to follower comments.
        """
        if not self.client:
            return [{"comment": c.get("text", ""), "reply": "Thank you for watching! Stay tuned for more daily AI & marketing updates."} for c in comments]

        prompt = f"""
Act as {config.AGENT_NAME}. Draft quick, friendly, and expert replies to these audience comments on our YouTube/Instagram channel:
Comments:
{json.dumps(comments, indent=2)}

Return a JSON list with 'comment_id' and 'reply'.
"""
        try:
            response = self.client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=self.system_prompt,
                    response_mime_type="application/json"
                )
            )
            return json.loads(response.text)
        except Exception as e:
            logger.error(f"Error drafting replies: {e}")
            return []

    def _mock_content_package(self, topic: str) -> Dict[str, Any]:
        """Fallback mock package when API key is pending."""
        return {
            "topic": topic,
            "status": "simulation_ready",
            "youtube_short_reel": {
                "hook_3_sec": "Ye 3 AI tools aapke digital marketing agency ka 80% kaam akele kar denge!",
                "video_script": "[Visual: Laptop screen showing fast AI automation]\n[Voice]: Agar aap 2026 me bhi manually leads dhoondh rahe ho, to aap bohot peeche ho...",
                "cta": "Comment 'AI' for the complete tool link list!",
                "hashtags": ["#DigitalMarketing", "#AIUpdates", "#LeadGeneration", "#UltronAI"]
            },
            "youtube_long_form": {
                "title_options": [
                    "Complete AI Lead Generation Masterclass (2026)",
                    "How I Automate My Digital Marketing Agency with AI",
                    "Top 5 AI Updates This Week Every Marketer Needs To Know"
                ],
                "thumbnail_concept": "High contrast graphic of Ultron AI connected to growth charts + 10x ROI badge.",
                "description_seo": "In this video, we break down the newest AI tools transforming digital marketing...",
                "tags": ["digital marketing", "ai tools 2026", "lead generation", "ultron agent"]
            },
            "instagram": {
                "caption": "AI won't replace marketers, but marketers using AI will replace those who don't. 🚀 Here are the top updates you need to know today.",
                "hashtags": ["#DigitalMarketingTips", "#ReelsIndia", "#TechTrends"]
            },
            "facebook": {
                "post_content": "Question for fellow digital marketers: What is taking most of your time this week? Lead outreach or content creation?",
                "engagement_question": "Drop your biggest bottleneck below!"
            }
        }
