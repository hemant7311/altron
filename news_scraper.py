import logging
import urllib.parse
import xml.etree.ElementTree as ET
from typing import List, Dict, Any
import requests

logger = logging.getLogger("AltronNewsRadar")


class NewsRadar:
    """
    Fetches real-time breaking news for AI, Tech Innovations & Digital Marketing
    using Google News RSS feeds.
    """

    def __init__(self):
        self.rss_base = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"

    def fetch_trending_topics(
        self, query: str = "Artificial Intelligence OR Digital Marketing", max_items: int = 5
    ) -> List[Dict[str, Any]]:
        encoded_query = urllib.parse.quote(query)
        url = self.rss_base.format(query=encoded_query)

        articles: List[Dict[str, Any]] = []
        try:
            response = requests.get(
                url,
                timeout=10,
                headers={"User-Agent": "AltronNewsRadar/1.0"},
            )
            if response.status_code != 200:
                logger.warning("Google News RSS returned HTTP %s", response.status_code)
                return []

            root = ET.fromstring(response.content)
            channel = root.find("channel")
            if channel is not None:
                for item in channel.findall("item")[:max_items]:
                    articles.append({
                        "title": item.findtext("title", ""),
                        "link": item.findtext("link", ""),
                        "published": item.findtext("pubDate", ""),
                        "source": item.findtext("source", ""),
                    })
        except Exception as exc:
            logger.error("Failed to fetch Google News RSS: %s", exc)
        return articles


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    radar = NewsRadar()
    news = radar.fetch_trending_topics("Artificial Intelligence Tools")
    print(f"Fetched {len(news)} live news updates:")
    for n in news:
        print(f"- {n['title']} ({n['source']})")
