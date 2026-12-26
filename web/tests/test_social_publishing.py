"""V10 provider-safe Facebook Page integration tests. No live posts are sent."""
import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from altron_web import social_publishing as pub
from altron_web import trending

SOURCE='https://developers.google.com/search/blog/post-verified-by-owner'
ENV={'ALTRON_FB_PAGE_ID':'12345678',
     'ALTRON_FB_PAGE_ACCESS_TOKEN':'mock-token-for-local-tests-not-a-real-secret-123456',
     'ALTRON_FB_GRAPH_VERSION':'v27.0'}
POST_ID='12345678_987654321'


class FakeTransport:
    def __init__(self, *, result='confirmed'):
        self.result=result
        self.calls=[]

    def __call__(self, method,url,token,form=None):
        self.calls.append((method,url,token,form))
        if self.result=='network_error':
            raise OSError('provider response lost')
        if method=='POST':
            return {'id': POST_ID} if self.result!='no_post_id' else {'success':True}
        return {'id': POST_ID if self.result=='confirmed' else '12345678_11111111'}


class SocialPublishingUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'db.sqlite3'
        with self.conn() as db:
            db.executescript('''CREATE TABLE drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,
                source_url TEXT NOT NULL,created_at TEXT NOT NULL,state TEXT DEFAULT 'DRAFT');''')
            trending.install(db)
            pub.install(db)
            db.execute('''INSERT INTO research_articles
                (source_key,publisher,title,summary,url,published_at,fetched_at,category,
                 relevance_score,freshness_score,priority_score,editorial_status,editorial_note)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                 ('google_search','Google Search Central','Update','Source summary',SOURCE,
                  '2026-12-16T10:00:00+00:00','2026-12-16T10:00:00+00:00','SEO',40,30,70,
                  'EDITOR_REVIEWED','Read and checked primary source'))
            self.draft=db.execute('''INSERT INTO drafts(platform,title,body,source_url,created_at,state)
                VALUES ('Facebook','Search update',?,?,?, 'DRAFT')''',
                ('Based on this publisher update, here is my review. Original source: '+SOURCE,
                 SOURCE,'2026-12-17T10:00:00+00:00')).lastrowid

    @contextmanager
    def conn(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def tearDown(self):self.tmp.cleanup()

    def approve(self):
        with self.conn() as db:
            db.execute("UPDATE drafts SET state='APPROVED' WHERE id=?",(self.draft,))

    def authorize(self):
        with self.conn() as db:
            return pub.authorize(db,self.draft,True,True,True)

    def test_01_strict_capabilities_no_secret_leak(self):
        self.assertFalse(pub.capabilities({})['facebook_page_text_enabled'])
        self.assertTrue(pub.capabilities(ENV)['facebook_page_text_enabled'])
        self.assertNotIn(ENV['ALTRON_FB_PAGE_ACCESS_TOKEN'],str(pub.capabilities(ENV)))
        self.assertFalse(pub.capabilities({**ENV,'ALTRON_FB_PAGE_ID':'123.evil'})['facebook_page_text_enabled'])
        self.assertFalse(pub.capabilities({**ENV,'ALTRON_FB_GRAPH_VERSION':'../../secret'})['facebook_page_text_enabled'])

    def test_02_require_editorial_review(self):
        self.approve()
        with self.conn() as db:
            db.execute("UPDATE research_articles SET editorial_status='NEEDS_FACT_CHECK'")
            with self.assertRaisesRegex(pub.PublicationError,'Editorially reviewed'):
                pub.authorize(db,self.draft,True,True,True)
            self.assertEqual(pub.count_verified(db),0)

    def test_03_require_exact_source_url_and_no_internal_notes(self):
        self.approve()
        with self.conn() as db:
            db.execute("UPDATE drafts SET body='This is new content without its source' WHERE id=?",(self.draft,))
            with self.assertRaisesRegex(pub.PublicationError,'original source URL'):
                pub.authorize(db,self.draft,True,True,True)
            db.execute('UPDATE drafts SET body=? WHERE id=?',('Editorial reminder: add your own analysis. '+SOURCE,self.draft))
            with self.assertRaisesRegex(pub.PublicationError,'internal drafting instructions'):
                pub.authorize(db,self.draft,True,True,True)

    def test_04_consent_and_approved_draft_gate(self):
        with self.conn() as db:
            with self.assertRaisesRegex(pub.PublicationError,'owner confirmations'):
                pub.authorize(db,self.draft,True,False,True)
            with self.assertRaisesRegex(pub.PublicationError,'Owner-approved'):
                pub.authorize(db,self.draft,True,True,True)
        self.approve()
        self.assertEqual(self.authorize()['state'],'AUTHORIZED')
        with self.conn() as db:
            with self.assertRaisesRegex(pub.PublicationError,'already authorized'):
                pub.authorize(db,self.draft,True,True,True)

    def test_05_save_copy_only_before_owner_approval(self):
        with self.conn() as db:
            result=pub.update_draft(db,self.draft,'Updated heading','Reviewed text and source: '+SOURCE)
            self.assertTrue(result['saved_locally'])
        self.approve()
        with self.conn() as db:
            with self.assertRaisesRegex(pub.PublicationError,'Only unapproved'):
                pub.update_draft(db,self.draft,'Changed','Changed content')

    def test_06_cancellation_before_send(self):
        self.approve();self.authorize()
        with self.conn() as db:
            self.assertEqual(pub.cancel(db,self.draft)['state'],'CANCELLED')
        transport=FakeTransport()
        with self.assertRaisesRegex(pub.PublicationError,'authorization'):
            pub.execute(self.conn,self.draft,transport=transport,environ=ENV)
        self.assertEqual(transport.calls,[])
        # User can explicitly authorize again after cancellation.
        self.assertEqual(self.authorize()['state'],'AUTHORIZED')

    def test_07_success_really_requires_readback(self):
        self.approve();self.authorize()
        transport=FakeTransport()
        result=pub.execute(self.conn,self.draft,transport=transport,environ=ENV)
        self.assertTrue(result['provider_verified'])
        self.assertEqual(result['post_id'],POST_ID)
        self.assertEqual([x[0] for x in transport.calls],['POST','GET'])
        self.assertEqual(transport.calls[0][3]['published'],'true')
        self.assertEqual(transport.calls[0][2],ENV['ALTRON_FB_PAGE_ACCESS_TOKEN'])
        with self.conn() as db:
            self.assertEqual(pub.count_verified(db),1)
            self.assertEqual(pub.list_deliveries(db)[0]['state'],'PUBLISHED_VERIFIED')
            self.assertEqual(len(pub.events(db,self.draft)),3)
        with self.assertRaisesRegex(pub.PublicationError,'authorization'):
            pub.execute(self.conn,self.draft,transport=transport,environ=ENV)
        self.assertEqual(len(transport.calls),2)

    def test_08_provider_mismatch_unknown_and_no_retry(self):
        self.approve();self.authorize()
        transport=FakeTransport(result='mismatch')
        result=pub.execute(self.conn,self.draft,transport=transport,environ=ENV)
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN')
        self.assertFalse(result['retry_allowed'])
        with self.conn() as db:
            self.assertEqual(pub.count_verified(db),0)
            self.assertEqual(pub.list_deliveries(db)[0]['error_code'],'PROVIDER_NOT_VERIFIED')
        with self.assertRaisesRegex(pub.PublicationError,'authorization'):
            pub.execute(self.conn,self.draft,transport=transport,environ=ENV)

    def test_09_timeout_does_not_retry(self):
        self.approve();self.authorize()
        res=pub.execute(self.conn,self.draft,transport=FakeTransport(result='network_error'),environ=ENV)
        self.assertEqual(res['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(res['provider_verified'],False)

    def test_10_post_without_id_unverified(self):
        self.approve();self.authorize()
        res=pub.execute(self.conn,self.draft,transport=FakeTransport(result='no_post_id'),environ=ENV)
        self.assertEqual(res['state'],'OUTCOME_UNKNOWN')

    def test_11_no_credentials_never_starts_send(self):
        self.approve();self.authorize()
        transport=FakeTransport()
        with self.assertRaisesRegex(pub.PublicationError,'not configured'):
            pub.execute(self.conn,self.draft,transport=transport,environ={})
        self.assertEqual(transport.calls,[])
        with self.conn() as db:self.assertEqual(pub.list_deliveries(db)[0]['state'],'AUTHORIZED')

    def test_12_only_facebook_text_supported(self):
        with self.conn() as db:
            db.execute("UPDATE drafts SET state='APPROVED',platform='Instagram' WHERE id=?",(self.draft,))
            with self.assertRaisesRegex(pub.PublicationError,'Only Facebook'):
                pub.authorize(db,self.draft,True,True,True)


class SocialPublishingApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ['ALTRON_DATA_DIR']=cls.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='a-setup-token-long-enough-for-testing-0123456789'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        sys.modules.pop('altron_web.app',None)
        cls.mod=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.mod.app)
        cls.client.post('/api/setup',json={'email':'owner@example.test','password':'long secure password for tests','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        cls.csrf=cls.client.post('/api/login',json={'email':'owner@example.test','password':'long secure password for tests'}).json()['csrf']
        cls.headers={'X-CSRF-Token':cls.csrf}

    @classmethod
    def tearDownClass(cls):
        cls.client.close();cls.temp.cleanup()
        for name in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES'):
            os.environ.pop(name,None)

    def test_13_auth_and_csrf(self):
        anon=TestClient(self.mod.app)
        self.assertEqual(anon.get('/api/social-publishing').status_code,401)
        self.assertEqual(anon.post('/api/social-publishing/1/execute').status_code,401)
        self.assertEqual(self.client.post('/api/social-publishing/1/authorize',json={}).status_code,403)

    def test_14_draft_edit_endpoint_and_access(self):
        created=self.client.post('/api/drafts',headers=self.headers,json={'platform':'Facebook','title':'Original title','body':'Original text','source_url':SOURCE})
        self.assertEqual(created.status_code,200)
        draft_id=created.json()['id']
        self.assertEqual(self.client.put(f'/api/drafts/{draft_id}',json={'title':'Edit title','body':'new content'}).status_code,403)
        changed=self.client.put(f'/api/drafts/{draft_id}',headers=self.headers,json={'title':'Edited','body':'Edited original commentary '+SOURCE})
        self.assertEqual(changed.status_code,200)
        self.assertFalse(changed.json()['published'])
        self.assertEqual(self.client.get('/api/overview').json()['published_posts'],0)
        self.assertFalse(self.client.get('/api/social-publishing').json()['capabilities']['facebook_page_text_enabled'])

    def test_15_api_fails_before_external_action_without_editorial_review(self):
        drafts=self.client.get('/api/drafts').json()['items']
        assert drafts
        target=drafts[0]['id']
        approval=self.client.post(f'/api/content-drafts/{target}/approve',headers=self.headers,
            json={'source_checked':True,'text_checked':True,'rights_checked':True})
        self.assertEqual(approval.status_code,200)
        denied=self.client.post(f'/api/social-publishing/{target}/authorize',headers=self.headers,
            json={'fact_checked':True,'rights_checked':True,'send_consent':True})
        self.assertEqual(denied.status_code,409)
        self.assertEqual(self.client.get('/api/overview').json()['published_posts'],0)
        self.assertEqual(self.client.post(f'/api/social-publishing/{target}/execute',headers=self.headers).status_code,409)

    def test_16_ui_source_controls(self):
        page=self.client.get('/').text
        script=self.client.get('/ui.js').text
        self.assertIn('social-publishing-note',page)
        self.assertIn('social-authorize',script)
        self.assertIn('social-execute',script)
        self.assertIn('social-edit',script)
        self.assertNotIn('ALTRON_FB_PAGE_ACCESS_TOKEN',page)


    def test_17_complete_mocked_api_delivery_and_verified_metric(self):
        with self.mod.database() as db:
            db.execute("""INSERT OR IGNORE INTO research_articles
                (source_key,publisher,title,summary,url,published_at,fetched_at,category,
                 relevance_score,freshness_score,priority_score,editorial_status,editorial_note)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 ('google_search','Google Search Central','Sample publisher update','Sample notes',SOURCE,
                  '2026-12-16T10:00:00+00:00','2026-12-16T10:00:00+00:00','SEO',40,30,70,
                  'EDITOR_REVIEWED','Owner checked source facts'))
        draft=self.client.post('/api/drafts',headers=self.headers,json={
            'platform':'Facebook','title':'Original commentary',
            'body':'My original overview of this report. Read the source here: '+SOURCE,
            'source_url':SOURCE})
        self.assertEqual(draft.status_code,200)
        target=draft.json()['id']
        approved=self.client.post(f'/api/content-drafts/{target}/approve',headers=self.headers,
            json={'source_checked':True,'text_checked':True,'rights_checked':True})
        self.assertEqual(approved.status_code,200)
        consent=self.client.post(f'/api/social-publishing/{target}/authorize',headers=self.headers,
            json={'fact_checked':True,'rights_checked':True,'send_consent':True})
        self.assertEqual(consent.status_code,200)
        self.assertFalse(consent.json()['externally_published'])
        fake=FakeTransport()
        with patch.dict(os.environ,ENV),patch.object(self.mod.social_publishing,'_request',side_effect=fake):
            sent=self.client.post(f'/api/social-publishing/{target}/execute',headers=self.headers)
        self.assertEqual(sent.status_code,200)
        self.assertTrue(sent.json()['provider_verified'])
        self.assertEqual(self.client.get('/api/overview').json()['published_posts'],1)
        self.assertEqual(self.client.get('/api/social-publishing').json()['verified_count'],1)
        self.assertEqual(len(fake.calls),2)
        self.assertEqual(self.client.post(f'/api/social-publishing/{target}/execute',headers=self.headers).status_code,409)
        self.assertEqual(self.client.get(f'/api/social-publishing/{target}/history').status_code,200)
        self.assertEqual(self.client.get('/api/overview').json()['published_posts'],1)


if __name__=='__main__':unittest.main()
