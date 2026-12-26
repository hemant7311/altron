"""Offline tests only: no news claims or social posts are externally verified."""
import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from altron_web import trending

RSS = b'''<?xml version="1.0"?><rss version="2.0"><channel><title>Google Search Central</title>
<item><title>Google Search indexing AI features</title><link>https://developers.google.com/search/blog/feature-a?utm_source=x</link>
<pubDate>Tue, 10 Nov 2026 11:00:00 GMT</pubDate><description>&lt;p&gt;SEO update from publisher.&lt;/p&gt;</description></item>
<item><title>Google Search indexing AI features</title><link>https://developers.google.com/search/blog/feature-a?tracking=other</link>
<pubDate>Tue, 10 Nov 2026 11:00:00 GMT</pubDate></item>
<item><title>Malicious link</title><link>https://evil.example/other</link>
<pubDate>Tue, 10 Nov 2026 11:00:00 GMT</pubDate></item>
</channel></rss>'''
ATOM = b'''<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>GitHub developer API update</title><link rel="alternate" href="https://github.blog/changelog/2026-11-10-api" />
<updated>2026-11-10T12:00:00+00:00</updated><summary>Updated developer workflow</summary></entry></feed>'''
FIXED_NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


class TrendingUnitTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        trending.install(self.db)
        self.db.execute('CREATE TABLE drafts (id INTEGER PRIMARY KEY AUTOINCREMENT,platform TEXT,title TEXT,body TEXT,source_url TEXT,created_at TEXT,state TEXT DEFAULT "DRAFT")')

    def tearDown(self):
        self.db.close()

    def test_01_dedupe_and_unsafe_articles(self):
        records = trending.parse_feed(RSS, 'google_search', FIXED_NOW)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['url'], 'https://developers.google.com/search/blog/feature-a')
        self.assertFalse(records[0]['claims_verified'])
        self.assertEqual(records[0]['editorial_status'], 'NEEDS_FACT_CHECK')
        self.assertIn('SEO update', records[0]['summary'])

    def test_02_ingestion_idempotency(self):
        self.assertEqual(trending.import_articles(self.db,'google_search',RSS,FIXED_NOW)['imported'],1)
        self.assertEqual(trending.import_articles(self.db,'google_search',RSS,FIXED_NOW)['imported'],0)
        self.assertEqual(len(trending.list_articles(self.db)),1)

    def test_03_atom_feed(self):
        articles=trending.parse_feed(ATOM,'github_changelog',FIXED_NOW)
        self.assertEqual(len(articles),1)
        self.assertEqual(articles[0]['category'],'Coding')

    def test_04_xml_bomb_and_malformed_rejected(self):
        for value in (b'<!DOCTYPE foo [<!ENTITY x "bad">]><rss/>', b'<rss>', b'not-xml'):
            with self.assertRaises(trending.ResearchError):
                trending.parse_feed(value,'google_search',FIXED_NOW)
        with self.assertRaises(trending.ResearchError):
            trending.parse_feed(b'<rss/>','invalid_source',FIXED_NOW)
        with self.assertRaises(trending.ResearchError):
            trending.parse_feed(b'x'*(trending.MAX_BYTES+1),'google_search',FIXED_NOW)

    def test_05_ssrf_disallowed(self):
        for url in ['http://developers.google.com/search/blog/article',
                    'https://localhost/path', 'https://developers.google.com.evil.test/x',
                    'https://user:pass@developers.google.com/x', 'https://developers.google.com:8888/x']:
            with self.assertRaises(trending.ResearchError):
                trending.normalized_link(url, 'developers.google.com')
        with self.assertRaises(trending.ResearchError):
            trending.fetch_https('https://127.0.0.1:8888/private')

    def test_06_time_relevance_is_heuristic(self):
        score=trending.score_article('Google Search indexing update','SEO notes',FIXED_NOW,'SEO',FIXED_NOW)
        self.assertEqual(score[1],35)
        old=trending.score_article('Google Search indexing update','SEO notes',datetime(2020,1,1,tzinfo=timezone.utc),'SEO',FIXED_NOW)
        self.assertEqual(old[1],0)
        self.assertLess(old[2],score[2])

    def test_07_editorial_gate(self):
        trending.import_articles(self.db,'google_search',RSS,FIXED_NOW)
        with self.assertRaises(trending.ResearchError):
            trending.make_content_draft(self.db,1,'YouTube',FIXED_NOW.isoformat())
        with self.assertRaises(trending.ResearchError):
            trending.approve_research(self.db,1,False,'I reviewed it')
        trending.approve_research(self.db,1,True,'I read the original publisher article.')
        draft=trending.make_content_draft(self.db,1,'YouTube',FIXED_NOW.isoformat())
        self.assertFalse(draft['published'])
        self.assertEqual(draft['content_kind'],'SOURCE_BASED_TEMPLATE')
        self.assertIn('NOT A RENDERED VIDEO',self.db.execute('SELECT body FROM drafts').fetchone()['body'])

    def test_08_approval_and_scheduler_guards(self):
        trending.import_articles(self.db,'google_search',RSS,FIXED_NOW)
        trending.approve_research(self.db,1,True,'I read the publisher announcement.')
        draft=trending.make_content_draft(self.db,1,'LinkedIn',FIXED_NOW.isoformat())
        with self.assertRaises(trending.ResearchError):
            trending.plan_draft(self.db,draft['id'],'2030-01-10','18:30',FIXED_NOW)
        with self.assertRaises(trending.ResearchError):
            trending.approve_draft(self.db,draft['id'],True,True,False)
        trending.approve_draft(self.db,draft['id'],True,True,True)
        for day,hour in [('2030-01-10','19:15'),('2030-01-10','17:59'),('2030-13-01','18:30'),('2030-01-10','bad')]:
            with self.assertRaises(trending.ResearchError):
                trending.plan_draft(self.db,draft['id'],day,hour,FIXED_NOW)
        planned=trending.plan_draft(self.db,draft['id'],'2030-01-10','18:30',FIXED_NOW)
        self.assertFalse(planned['published'])
        self.assertEqual(planned['planned_for_ist'][-6:],'+05:30')
        with self.assertRaises(trending.ResearchError):
            trending.plan_draft(self.db,draft['id'],'2030-01-11','18:30',FIXED_NOW)
        self.assertEqual(len(trending.list_plans(self.db)),1)

    def test_09_url_too_large(self):
        with self.assertRaises(trending.ResearchError):
            trending.normalized_link('https://developers.google.com/'+'a'*4000,'developers.google.com')

    def test_10_allowed_sources_fixed(self):
        self.assertTrue(all(s['url'].startswith('https://') for s in trending.SOURCES.values()))
        self.assertEqual(len(trending.source_catalog()),3)
        with self.assertRaises(trending.ResearchError):
            trending.list_articles(self.db,'not-a-category')


class TrendingApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ['ALTRON_DATA_DIR']=cls.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='sample-setup-token-for-tests-123456789'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        sys.modules.pop('altron_web.app',None)
        cls.module=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.module.app)
        cls.client.post('/api/setup',json={'email':'admin@example.org','password':'strong secure passphrase 123','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        cls.csrf=cls.client.post('/api/login',json={'email':'admin@example.org','password':'strong secure passphrase 123'}).json()['csrf']
        cls.headers={'X-CSRF-Token':cls.csrf}

    @classmethod
    def tearDownClass(cls):
        cls.client.close();cls.temp.cleanup()
        for key in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(key,None)

    def test_11_login_and_csrf_required(self):
        self.assertEqual(TestClient(self.module.app).get('/api/research/articles').status_code,401)
        self.assertEqual(self.client.post('/api/research/sync',json={'source_key':'google_search'}).status_code,403)
        self.assertEqual(self.client.post('/api/research/sync',headers=self.headers,json={'source_key':'unknown'}).status_code,400)

    def test_12_authenticated_sync_no_fictitious_verification(self):
        with patch.object(self.module.trending,'fetch_https',return_value=RSS) as fake:
            result=self.client.post('/api/research/sync',json={'source_key':'google_search'},headers=self.headers)
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json()['claims_verified'])
        fake.assert_called_once()
        items=self.client.get('/api/research/articles').json()['items']
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['editorial_status'],'NEEDS_FACT_CHECK')

    def test_13_editorial_draft_plan_and_no_external_publish(self):
        denied=self.client.post('/api/research/articles/1/draft',json={'platform':'YouTube'},headers=self.headers)
        self.assertEqual(denied.status_code,400)
        reject=self.client.post('/api/research/articles/1/review',json={'checked':False,'note':'I read the source and compared the data'},headers=self.headers)
        self.assertEqual(reject.status_code,400)
        accepted=self.client.post('/api/research/articles/1/review',json={'checked':True,'note':'I read and checked the original article'},headers=self.headers)
        self.assertEqual(accepted.status_code,200)
        draft=self.client.post('/api/research/articles/1/draft',json={'platform':'YouTube'},headers=self.headers)
        self.assertEqual(draft.status_code,200)
        draft_id=draft.json()['id']
        self.assertFalse(draft.json()['published'])
        no_approval=self.client.post(f'/api/content-drafts/{draft_id}/plan',json={'day':'2030-01-10','local_time':'18:30'},headers=self.headers)
        self.assertEqual(no_approval.status_code,400)
        approved=self.client.post(f'/api/content-drafts/{draft_id}/approve',json={'source_checked':True,'text_checked':True,'rights_checked':True},headers=self.headers)
        self.assertEqual(approved.json()['state'],'APPROVED')
        planned=self.client.post(f'/api/content-drafts/{draft_id}/plan',json={'day':'2030-01-10','local_time':'18:30'},headers=self.headers)
        self.assertEqual(planned.status_code,200)
        self.assertFalse(planned.json()['published'])
        self.assertEqual(self.client.get('/api/overview').json()['published_posts'],0)
        self.assertFalse(self.client.get('/api/content-plans').json()['auto_publish_connected'])
        self.assertEqual(self.client.post(f'/api/content-drafts/{draft_id}/plan',json={'day':'2030-01-11','local_time':'18:30'},headers=self.headers).status_code,400)

    def test_14_frontend_research_controls(self):
        html=self.client.get('/').text
        js=self.client.get('/ui.js').text
        self.assertIn('research-feed-form',html)
        self.assertIn('content-plans-list',html)
        self.assertIn('/api/research/sync',js)
        self.assertIn('No auto publishing',html)

    def test_15_unknown_category_blocked(self):
        self.assertEqual(self.client.get('/api/research/articles?category=bad').status_code,400)
        self.assertTrue(len(self.client.get('/api/research/sources').json()['sources'])>0)


if __name__ == '__main__':
    unittest.main()
