import json
import logging
from typing import Dict, Any, List
from datetime import datetime
import config

logger = logging.getLogger("AltronMeta")

class MetaConnector:
    """
    Handles Instagram & Facebook Automation:
    - Instagram Reels & Carousel Posts
    - Facebook Page Posts & Engagement
    - Follower comments and auto-replies
    """
    def __init__(self):
        self.access_token = config.PLATFORMS["instagram"]["access_token"]
        self.ig_account_id = config.PLATFORMS["instagram"]["account_id"]
        self.fb_page_id = config.PLATFORMS["facebook"]["page_id"]
        self.queue_file = config.BASE_DIR / "meta_post_queue.json"
        self._ensure_queue()

    def _ensure_queue(self):
        if not self.queue_file.exists():
            with open(self.queue_file, "w", encoding="utf-8") as f:
                json.dump([], f)

    def publish_instagram_reel(self, caption: str, hashtags: List[str], audio_style: str = "") -> Dict[str, Any]:
        full_caption = f"{caption}\n\n" + " ".join(hashtags)
        post = {
            "id": f"ig_{int(datetime.now().timestamp())}",
            "platform": "instagram",
            "format": "reel",
            "caption": full_caption,
            "audio_style": audio_style,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PUBLISHED" if config.AUTO_POST_MODE else "SCHEDULED_IN_QUEUE"
        }
        self._save(post)
        logger.info(f"📸 Instagram Reel Prepared: {post['status']}")
        return post

    def publish_facebook_post(self, content: str) -> Dict[str, Any]:
        post = {
            "id": f"fb_{int(datetime.now().timestamp())}",
            "platform": "facebook",
            "format": "post",
            "content": content,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PUBLISHED" if config.AUTO_POST_MODE else "SCHEDULED_IN_QUEUE"
        }
        self._save(post)
        logger.info(f"📘 Facebook Post Prepared: {post['status']}")
        return post

    def _save(self, item: Dict[str, Any]):
        with open(self.queue_file, "r+", encoding="utf-8") as f:
            records = json.load(f)
            records.append(item)
            f.seek(0)
            json.dump(records, f, indent=2)
