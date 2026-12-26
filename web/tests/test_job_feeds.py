import importlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from altron_web import job_feeds


class FakeResponse:
    def __init__(self, data, content_type='application/json'):
        self.data = io.BytesIO(json.dumps(data).encode())
        self.headers = {'Content-Type': content_type}
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def read(self, n): return self.data.read(n)


class FakeOpener:
    def __init__(self, data): self.data=data; self.urls=[]
    def open(self, req, timeout=8):
        self.urls.append(req.full_url)
        return FakeResponse(self.data)


GH_JOB={'id':123,'title':'SEO Specialist',
        'absolute_url':'https://boards.greenhouse.io/example/jobs/123',
        'location':{'name':'Remote'}}
LV_JOB={'id':'abc','text':'Marketing Executive',
        'hostedUrl':'https://jobs.lever.co/example/abc',
        'categories':{'location':'India'}}


class JobFeedsTests(unittest.TestCase):
    def test_greenhouse_feed_and_fixed_host(self):
        opener=FakeOpener({'jobs':[GH_JOB]})
        items=job_feeds.fetch_feed('Greenhouse','example',opener=opener)
        self.assertEqual(items[0]['title'],'SEO Specialist')
        self.assertFalse(items[0]['submitted'])
        self.assertEqual(opener.urls,['https://boards-api.greenhouse.io/v1/boards/example/jobs'])

    def test_lever_feed(self):
        opener=FakeOpener([LV_JOB])
        self.assertEqual(job_feeds.fetch_feed('Lever','example',opener=opener)[0]['location'],'India')
        self.assertTrue(opener.urls[0].startswith('https://api.lever.co/'))

    def test_blocks_malicious_board_tokens(self):
        for board in ('https://localhost','../../secret','x?mode=evil','', 'a'*81,'x.y'):
            with self.assertRaises(job_feeds.JobFeedError):
                job_feeds.fetch_feed('Lever',board,opener=FakeOpener([]))

    def test_ignores_bad_provider_links(self):
        bad=[{**GH_JOB,'absolute_url':'https://boards.greenhouse.io.evil.test/jobs/123'},
             {**GH_JOB,'absolute_url':'http://boards.greenhouse.io/example/jobs/123'},
             {**GH_JOB,'absolute_url':'https://127.0.0.1/jobs/123'}]
        self.assertEqual(job_feeds.fetch_feed('Greenhouse','example',opener=FakeOpener({'jobs':bad})),[])

    def test_idempotent_sync_no_fake_submissions(self):
        db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
        job_feeds.install(db)
        feed=FakeOpener({'jobs':[GH_JOB]})
        first=job_feeds.sync(db,'Greenhouse','example','now',opener=feed)
        second=job_feeds.sync(db,'Greenhouse','example','later',opener=feed)
        self.assertEqual((first['new'],second['new']), (1,0))
        self.assertFalse(first['submitted'])
        self.assertEqual(job_feeds.list_jobs(db)[0]['last_seen'],'later')

    def test_rejects_non_json_and_oversize_and_wrong_shape(self):
        with self.assertRaises(job_feeds.JobFeedError):
            job_feeds.fetch_feed('Greenhouse','example',opener=FakeOpener({'oops':'x'}))
        with self.assertRaises(job_feeds.JobFeedError):
            job_feeds.fetch_feed('Lever','example',opener=FakeOpener({'oops':'x'}))


class JobFeedAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ.update(ALTRON_DATA_DIR=cls.temp.name,
           ALTRON_SETUP_TOKEN='strong-local-setup-token-with-length-12345', ALTRON_SECURE_COOKIES='0')
        sys.modules.pop('altron_web.app',None)
        cls.api=importlib.import_module('altron_web.app')
        cls.c=TestClient(cls.api.app)
        r=cls.c.post('/api/setup',json={'email':'admin@local.test',
          'password':'correct horse battery staple','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        assert r.status_code==200, r.text
        r=cls.c.post('/api/login',json={'email':'admin@local.test','password':'correct horse battery staple'})
        assert r.status_code==200,r.text
        cls.csrf=r.json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.c.close();cls.temp.cleanup()
        for k in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(k,None)

    def test_01_auth_and_csrf(self):
        self.assertEqual(TestClient(self.api.app).get('/api/discovered-jobs').status_code,401)
        self.assertEqual(self.c.post('/api/discovered-jobs/sync',json={'provider':'Greenhouse','board':'example'}).status_code,403)

    def test_02_sync_public_feed_without_application(self):
        with patch.object(self.api.job_feeds,'fetch_feed',return_value=[{
              'provider':'Greenhouse','board':'example','external_id':'123',
              'url':GH_JOB['absolute_url'],'title':'SEO Specialist','company':'example','location':'Remote',
              'source_state':'PUBLIC_ATS_FEED_UNVERIFIED','submitted':False}]):
            r=self.c.post('/api/discovered-jobs/sync',json={'provider':'Greenhouse','board':'example'},headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['new'],1)
        self.assertFalse(r.json()['submitted'])
        self.assertEqual(len(self.c.get('/api/discovered-jobs').json()['items']),1)
        self.assertEqual(self.c.get('/api/overview').json()['verified_applications'],0)

    def test_03_invalid_board_rejected(self):
        r=self.c.post('/api/discovered-jobs/sync',json={'provider':'Lever','board':'../../internal'},headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,400)


if __name__=='__main__':unittest.main()
