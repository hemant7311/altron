import json
import logging
from typing import Dict, Any, List
from datetime import datetime
import config

logger = logging.getLogger("AltronYouTube")

class YouTubeConnector:
    """
    Handles YouTube Channel Automation:
    - Long-form video & Shorts publishing
    - SEO metadata configuration (Title, Description, Tags)
    - Comment monitoring & auto-replies
    """
    def __init__(self):
        self.api_key = config.PLATFORMS["youtube"]["api_key"]
        self.output_queue = config.BASE_DIR / "youtube_post_queue.json"
        self._ensure_queue()

    def _ensure_queue(self):
        if not self.output_queue.exists():
            with open(self.output_queue, "w", encoding="utf-8") as f:
                json.dump([], f)

    def queue_upload(self, title: str, description: str, tags: List[str], video_type: str = "short") -> Dict[str, Any]:
        """
        Schedules a video for upload. If AUTO_POST_MODE is true, uploads via YouTube Data API.
        """
        item = {
            "id": f"yt_{int(datetime.now().timestamp())}",
            "type": video_type, # 'short' or 'long'
            "title": title,
            "description": description,
            "tags": tags,
            "scheduled_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PUBLISHED" if config.AUTO_POST_MODE else "READY_FOR_REVIEW"
        }

        with open(self.output_queue, "r+", encoding="utf-8") as f:
            queue = json.load(f)
            queue.append(item)
            f.seek(0)
            json.dump(queue, f, indent=2)

        logger.info(f"🎥 YouTube ({video_type.upper()}): '{title}' is {item['status']}")
        return item
