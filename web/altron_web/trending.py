"""V9: allowlisted RSS/Atom ingestion, local editorial ranking and content plans.

Publisher identity is inferred from configured HTTPS feed host, NOT independent
verification of article claims. No publishing, social authentication, or LLM call.
"""
from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import re
import sqlite3
from datetime import datetime, timedelta, timezone, date, time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, Request
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

MAX_BYTES = 1_000_000
MAX_ITEMS = 75
MAX_DESCRIPTION = 850
LOCAL_TZ = ZoneInfo('Asia/Kolkata')
SUPPORTED_PLATFORMS = {'YouTube', 'Instagram', 'Facebook', 'Pinterest', 'LinkedIn', 'Quora'}
# Hard-coded publisher-owned feeds: no arbitrary URL fetching or local network access.
SOURCES = {
    'google_search': {
        'publisher': 'Google Search Central',
        'url': 'https://developers.google.com/search/blog/feed.xml',
        'host': 'developers.google.com', 'category': 'SEO',
    },
    'google_docs': {
        'publisher': 'Google Search Documentation',
        'url': 'https://developers.google.com/search/updates/search_docs_updates.rss',
        'host': 'developers.google.com', 'category': 'SEO',
    },
    'github_changelog': {
        'publisher': 'GitHub Changelog',
        'url': 'https://github.blog/changelog/feed/',
        'host': 'github.blog', 'category': 'Coding',
    },
}

KEYWORDS = {
    'AI': ('artificial intelligence', 'machine learning', 'generative ai', 'ai model', 'llm', 'openai', 'gemini', 'copilot', 'agentic'),
    'SEO': ('seo', 'search console', 'search ranking', 'google search', 'indexing', 'crawler', 'structured data'),
    'Digital Marketing': ('digital marketing', 'google ads', 'meta ads', 'conversion', 'paid search', 'advertising', 'analytics'),
    'Coding': ('github', 'programming', 'developer', 'python', 'javascript', 'code', 'api', 'software', 'security'),
}


class ResearchError(ValueError):
    pass


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(text):
    parser = _Text()
    parser.feed(str(text or '')[:8000])
    return re.sub(r'\s+', ' ', ''.join(parser.parts)).strip()


def normalized_link(value, expected_host):
    if not isinstance(value, str) or len(value) > 2048:
        raise ResearchError('Invalid article link')
    try:
        pieces = urlsplit(value)
        safe_port = pieces.port in (None, 443)
    except ValueError as exc:
        raise ResearchError('Invalid article URL') from exc
    if (pieces.scheme != 'https' or pieces.hostname != expected_host or
            pieces.username or pieces.password or not safe_port):
        raise ResearchError('Article link must be HTTPS on its publisher host')
    return urlunsplit(('https', pieces.netloc.lower(), pieces.path or '/', '', ''))


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_https(url, max_bytes=MAX_BYTES, timeout=8):
    """Fetch only registered HTTPS feed URLs, never follow redirects."""
    if url not in {x['url'] for x in SOURCES.values()}:
        raise ResearchError('Source URL is not on the allowlist')
    opener = build_opener(HTTPSHandler(), _NoRedirects())
    request = Request(url, headers={'User-Agent': 'ALTRON-Research/0.9', 'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml'})
    try:
        with opener.open(request, timeout=timeout) as response:
            ct = response.headers.get('Content-Type', '').lower()
            if ct and not any(value in ct for value in ('xml', 'rss', 'atom', 'text/plain')):
                raise ResearchError('Unexpected feed content type')
            data = response.read(max_bytes + 1)
    except ResearchError:
        raise
    except Exception as exc:
        raise ResearchError('Unable to fetch publisher feed') from exc
    if len(data) > max_bytes:
        raise ResearchError('Feed response too large')
    return data


def _date(text):
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.strip().replace('Z', '+00:00'))
    except ValueError:
        try:
            dt = parsedate_to_datetime(text.strip())
        except (TypeError, ValueError, IndexError):
            return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _text(element, names):
    for name in names:
        child = element.find(name)
        if child is not None and child.text:
            return child.text.strip()
    return ''


def _topic(title, summary, fallback):
    corpus = f'{title} {summary}'.lower()
    counts = {topic: sum(1 for w in words if w in corpus) for topic, words in KEYWORDS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else fallback


def score_article(title, summary, published_at, category, now=None):
    """Heuristic relevance+recency, explicitly not a real trend/audience metric."""
    now = now or datetime.now(timezone.utc)
    age_hours = max(0, (now - published_at).total_seconds() / 3600)
    if age_hours < 24:
        freshness = 35
    elif age_hours < 72:
        freshness = 28
    elif age_hours < 7 * 24:
        freshness = 20
    elif age_hours < 30 * 24:
        freshness = 10
    else:
        freshness = 0
    category_hits = sum(1 for word in KEYWORDS.get(category, ()) if word in (title+' '+summary).lower())
    relevance = min(55, 15 + category_hits * 10)
    return relevance, freshness, relevance + freshness


def parse_feed(xml_bytes, key, now=None):
    """Parse RSS2 or Atom; skip malformed/unsafe articles without trusting claims."""
    if key not in SOURCES:
        raise ResearchError('Unknown feed key')
    if not isinstance(xml_bytes, bytes) or len(xml_bytes) > MAX_BYTES:
        raise ResearchError('Invalid feed response')
    prefix = xml_bytes[:MAX_BYTES].upper()
    if b'<!DOCTYPE' in prefix or b'<!ENTITY' in prefix:
        raise ResearchError('XML with DTD/entities is unsupported')
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ResearchError('Invalid feed XML') from exc
    publisher = SOURCES[key]
    now = now or datetime.now(timezone.utc)
    if root.tag.lower().endswith('rss'):
        entries = root.findall('./channel/item')
        atom = False
    elif root.tag == '{http://www.w3.org/2005/Atom}feed':
        entries = root.findall('{http://www.w3.org/2005/Atom}entry')
        atom = True
    else:
        raise ResearchError('Unsupported feed format')
    output = []
    seen = set()
    for entry in entries[:MAX_ITEMS]:
        if atom:
            ns = '{http://www.w3.org/2005/Atom}'
            title = plain(_text(entry, [ns+'title']))
            summary = plain(_text(entry, [ns+'summary', ns+'content']))
            stamp = _date(_text(entry, [ns+'published', ns+'updated']))
            candidates = [el.get('href', '') for el in entry.findall(ns+'link') if el.get('rel', 'alternate') == 'alternate']
            url = candidates[0] if candidates else ''
        else:
            title = plain(_text(entry, ['title']))
            summary = plain(_text(entry, ['description', '{http://purl.org/rss/1.0/modules/content/}encoded']))
            stamp = _date(_text(entry, ['pubDate', '{http://purl.org/dc/elements/1.1/}date']))
            url = _text(entry, ['link'])
        if not title or not stamp or stamp > now + timedelta(minutes=10):
            continue
        try:
            canonical = normalized_link(url, publisher['host'])
        except ResearchError:
            continue
        if canonical in seen:
            continue
        seen.add(canonical)
        category = _topic(title, summary, publisher['category'])
        relevance, freshness, score = score_article(title, summary, stamp, category, now)
        output.append({
            'source_key': key, 'publisher': publisher['publisher'], 'title': title[:250],
            'summary': summary[:MAX_DESCRIPTION], 'url': canonical,
            'published_at': stamp.isoformat(), 'category': category,
            'relevance_score': relevance, 'freshness_score': freshness,
            'priority_score': score, 'editorial_status': 'NEEDS_FACT_CHECK',
            'publisher_feed': True, 'claims_verified': False,
        })
    return output


def install(conn):
    conn.executescript('''
      CREATE TABLE IF NOT EXISTS research_articles (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       source_key TEXT NOT NULL, publisher TEXT NOT NULL,
       title TEXT NOT NULL, summary TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
       published_at TEXT NOT NULL, fetched_at TEXT NOT NULL, category TEXT NOT NULL,
       relevance_score INTEGER NOT NULL, freshness_score INTEGER NOT NULL,
       priority_score INTEGER NOT NULL,
       editorial_status TEXT NOT NULL DEFAULT 'NEEDS_FACT_CHECK'
         CHECK(editorial_status IN ('NEEDS_FACT_CHECK','EDITOR_REVIEWED')),
       editorial_note TEXT NOT NULL DEFAULT ''
      );
      CREATE INDEX IF NOT EXISTS research_priority_idx ON research_articles(priority_score DESC,published_at DESC);
      CREATE TABLE IF NOT EXISTS content_plans (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       draft_id INTEGER NOT NULL UNIQUE,
       planned_for_utc TEXT NOT NULL,
       local_time_zone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
       state TEXT NOT NULL DEFAULT 'PLANNED_LOCAL_ONLY'
          CHECK(state='PLANNED_LOCAL_ONLY'),
       created_at TEXT NOT NULL
      );
    ''')


def source_catalog():
    return [{'key': key, **value} for key, value in SOURCES.items()]


def import_articles(conn, key, payload, now=None):
    """Parsed feed is a publisher feed, not factual claim verification."""
    now = now or datetime.now(timezone.utc)
    articles = parse_feed(payload, key, now)
    added = 0
    for article in articles:
        cur = conn.execute('''INSERT OR IGNORE INTO research_articles
            (source_key,publisher,title,summary,url,published_at,fetched_at,category,
             relevance_score,freshness_score,priority_score)
             VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
             (article['source_key'], article['publisher'], article['title'],article['summary'],
              article['url'],article['published_at'],now.isoformat(),article['category'],
              article['relevance_score'],article['freshness_score'],article['priority_score']))
        added += cur.rowcount
    return {'source': key, 'found': len(articles), 'imported': added,
            'deduplicated': len(articles) - added,
            'publisher_feed': True, 'claims_verified': False, 'published': False}


def list_articles(conn, category=None, limit=100):
    if category and category not in (*KEYWORDS,):
        raise ResearchError('Unknown category')
    query = '''SELECT * FROM research_articles'''
    args = []
    if category:
        query += ' WHERE category=?'
        args.append(category)
    query += ' ORDER BY priority_score DESC,published_at DESC,id DESC LIMIT ?'
    args.append(max(1, min(200, int(limit))))
    return [dict(row) for row in conn.execute(query, args)]


def approve_research(conn, article_id, checked, note):
    """A manual editorial review marker, not independent proof of all claims."""
    if checked is not True or not isinstance(note, str) or not (10 <= len(note.strip()) <= 1000):
        raise ResearchError('Editorial review and a 10+ character note are required')
    cursor = conn.execute('''UPDATE research_articles SET editorial_status='EDITOR_REVIEWED',editorial_note=?
                  WHERE id=?''', (note.strip(), article_id))
    if cursor.rowcount != 1:
        raise ResearchError('Research item not found')
    return {'id': article_id, 'status': 'EDITOR_REVIEWED', 'claims_independently_verified': False}


def make_content_draft(conn, article_id, platform, timestamp):
    if platform not in SUPPORTED_PLATFORMS:
        raise ResearchError('Unsupported social platform')
    article = conn.execute('SELECT * FROM research_articles WHERE id=?', (article_id,)).fetchone()
    if article is None:
        raise ResearchError('Research article not found')
    if article['editorial_status'] != 'EDITOR_REVIEWED':
        raise ResearchError('Editorial review required before source-based drafting')
    title = article['title'][:190]
    publisher = article['publisher']
    summary = article['summary'] or 'Read the original source for full details.'
    url = article['url']
    if platform == 'YouTube':
        body = (f'VIDEO OUTLINE — NOT A RENDERED VIDEO\nHook: {title}\n'
                f'Publisher-reported summary: {summary}\n'
                f'Suggested segments: introduction, source context, implications, closing.\n'
                f'Check every claim and add original commentary before publication.\nSource: {url}')
    elif platform == 'Instagram':
        body = (f'REEL / CAROUSEL DRAFT\n{title}\n'
                f'{publisher} reports: {summary}\n'
                f'Review for accuracy and add your own creative visuals.\nSource: {url}')
    else:
        body = (f'{title}\n\nAccording to {publisher}: {summary}\n\n'
                f'Original source: {url}\n'
                'Editorial reminder: add your own analysis and verify claims before publishing.')
    # A draft is a text template, not an LLM-generation result or a social post.
    cur = conn.execute('''INSERT INTO drafts(platform,title,body,source_url,created_at)
                          VALUES(?,?,?,?,?)''', (platform,title,body[:10000],url,timestamp))
    return {'id': cur.lastrowid, 'state': 'DRAFT', 'published': False,
            'source_article_id': article_id, 'content_kind': 'SOURCE_BASED_TEMPLATE'}


def approve_draft(conn, draft_id, source_checked, text_checked, rights_checked):
    if not all(value is True for value in (source_checked, text_checked, rights_checked)):
        raise ResearchError('Source, text, and media rights checklist required')
    row = conn.execute('SELECT id,state FROM drafts WHERE id=?', (draft_id,)).fetchone()
    if not row:
        raise ResearchError('Draft not found')
    if row['state'] == 'APPROVED':
        return {'id': draft_id, 'state': 'APPROVED', 'published': False}
    conn.execute('UPDATE drafts SET state=? WHERE id=?',('APPROVED', draft_id))
    return {'id': draft_id, 'state': 'APPROVED', 'published': False}


def plan_draft(conn, draft_id, day, hour, now=None):
    """Plan in daily 18:00–19:00 IST window. Planning does not publish."""
    if not isinstance(day, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        raise ResearchError('Date must be YYYY-MM-DD')
    if not isinstance(hour, str) or not re.fullmatch(r'\d{2}:\d{2}', hour):
        raise ResearchError('Time must be HH:MM')
    try:
        local_dt = datetime.combine(date.fromisoformat(day), time.fromisoformat(hour), tzinfo=LOCAL_TZ)
    except ValueError as exc:
        raise ResearchError('Invalid calendar date/time') from exc
    if not (time(18, 0) <= local_dt.time() < time(19, 0)):
        raise ResearchError('Daily planning window is 18:00–18:59 IST')
    now = now or datetime.now(timezone.utc)
    if local_dt.astimezone(timezone.utc) <= now:
        raise ResearchError('Time must be in the future')
    row = conn.execute('SELECT state FROM drafts WHERE id=?', (draft_id,)).fetchone()
    if row is None or row['state'] != 'APPROVED':
        raise ResearchError('An approved draft is required')
    existing = conn.execute('SELECT id FROM content_plans WHERE draft_id=?', (draft_id,)).fetchone()
    if existing:
        raise ResearchError('Draft is already planned')
    timestamp = now.isoformat()
    cur = conn.execute('''INSERT INTO content_plans(draft_id,planned_for_utc,created_at)
                          VALUES (?,?,?)''', (draft_id,local_dt.astimezone(timezone.utc).isoformat(),timestamp))
    return {'id': cur.lastrowid, 'draft_id': draft_id, 'planned_for_ist': local_dt.isoformat(),
            'state': 'PLANNED_LOCAL_ONLY', 'published': False,
            'external_scheduler_connected': False}


def list_plans(conn):
    return [dict(row) for row in conn.execute('''SELECT p.*,d.platform,d.title,d.source_url
         FROM content_plans p JOIN drafts d ON d.id=p.draft_id
         ORDER BY p.planned_for_utc ASC LIMIT 200''')]
