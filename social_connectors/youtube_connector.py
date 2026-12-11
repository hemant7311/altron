import logging
from typing import Dict, Any, List
from datetime import datetime
import config

logger = logging.getLogger("AltronYouTube")


class YouTubeConnector:
    """
    Queues YouTube metadata drafts for review/upload via the Node YouTube Data API v3 backend.
    """

    def __init__(self):
        self.output_queue = config.BASE_DIR / "youtube_post_queue.json"

    def queue_upload(self, title: str, description: str, tags: List[str], video_type: str = "short") -> Dict[str, Any]:
        item = {
            "id": f"yt_{int(datetime.now().timestamp() * 1000)}",
            "type": video_type,
            "title": str(title)[:100],
            "description": description,
            "tags": tags,
            "scheduled_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "READY_FOR_REVIEW",
        }
        config.atomic_append_json(self.output_queue, item, prepend=True)
        logger.info("YouTube (%s): '%s' queued for review", video_type.upper(), item["title"])
        return item
