"""Source provenance and dedup for manually or provider-retrieved research."""
from datetime import datetime, timezone
from urllib.parse import urlparse, urlunparse
import hashlib


def normalize_source(url):
    parsed = urlparse(url.strip())
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Use an HTTPS URL with a valid host')
    normalized = urlunparse(('https', parsed.hostname.lower(),parsed.path.rstrip('/') or '/', '', '', ''))
    return normalized


def prepare_research_item(title, source_url, published_at, summary, checked_at=None):
    """Store provenance only; a source URL alone does not verify truth of a claim."""
    if not all(isinstance(x, str) and x.strip() for x in (title, summary, published_at)):
        raise ValueError('Title, dated source and summary are required')
    date = datetime.fromisoformat(published_at.replace('Z','+00:00'))
    if date.tzinfo is None:
        raise ValueError('Published date needs timezone')
    if date > datetime.now(timezone.utc):
        raise ValueError('Future publication date invalid')
    normalized = normalize_source(source_url)
    return {'title': title.strip(), 'source_url': normalized,
            'published_at': date.isoformat(), 'summary': summary.strip(),
            'source_id': hashlib.sha256(normalized.encode('utf8')).hexdigest()[:24],
            'verified': False, 'verification_note': 'Manual/editorial verification required',
            'checked_at': checked_at}


def deduplicate(items):
    unique = {}
    for item in items:
        unique.setdefault(item['source_id'], item)
    return list(unique.values())
