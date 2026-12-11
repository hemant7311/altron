import logging
from typing import Dict, Any, List
from datetime import datetime
import config

logger = logging.getLogger("AltronMeta")


class MetaConnector:
    """
    Queues Instagram & Facebook content drafts for human review prior to Meta Graph API dispatch.
    """

    def __init__(self):
        self.queue_file = config.BASE_DIR / "meta_post_queue.json"

    def publish_instagram_reel(self, caption: str, hashtags: List[str], audio_style: str = "") -> Dict[str, Any]:
        full_caption = f"{caption}\n\n" + " ".join(hashtags)
        post = {
            "id": f"ig_{int(datetime.now().timestamp() * 1000)}",
            "platform": "instagram",
            "format": "reel",
            "caption": full_caption,
            "audio_style": audio_style,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PENDING_REVIEW",
        }
        config.atomic_append_json(self.queue_file, post, prepend=True)
        logger.info("Instagram Reel draft saved: %s", post["id"])
        return post

    def publish_facebook_post(self, content: str) -> Dict[str, Any]:
        post = {
            "id": f"fb_{int(datetime.now().timestamp() * 1000)}",
            "platform": "facebook",
            "format": "post",
            "content": content,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "PENDING_REVIEW",
        }
        config.atomic_append_json(self.queue_file, post, prepend=True)
        logger.info("Facebook post draft saved: %s", post["id"])
        return post
