import os
import sys
import tempfile
import importlib
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        os.environ['ALTRON_DATA_DIR'] = cls.temp.name
        os.environ['ALTRON_SETUP_TOKEN'] = 'one-time-setup-token-abcdef123456789'
        os.environ['ALTRON_SECURE_COOKIES'] = '0'  # only for local unit tests
        sys.modules.pop('altron_web.app', None)
        cls.m = importlib.import_module('altron_web.app')
        cls.c = TestClient(cls.m.app)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        cls.temp.cleanup()
        for key in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(key,None)

    def test_01_requires_protected_setup(self):
        self.assertEqual(self.c.get('/api/setup-status').json()['needs_setup'],True)
        r=self.c.post('/api/setup',json={'email':'admin@example.org','password':'strong password 123','setup_token':'bad'})
        self.assertEqual(r.status_code,403)
        r=self.c.post('/api/setup',json={'email':'admin@example.org','password':'strong password 123','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        self.assertEqual(r.status_code,200)
        r=self.c.post('/api/setup',json={'email':'other@example.org','password':'another password 123','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        self.assertEqual(r.status_code,409)

    def test_02_session_and_approval(self):
        self.assertEqual(self.c.get('/api/overview').status_code,401)
        login=self.c.post('/api/login',json={'email':'admin@example.org','password':'strong password 123'})
        self.assertEqual(login.status_code,200)
        csrf=login.json()['csrf']
        self.assertTrue(self.c.get('/api/me').json()['csrf']==csrf)
        self.assertEqual(self.c.post('/api/approvals',json={'kind':'Interview','description':'Test interview request'}).status_code,403)
        r=self.c.post('/api/approvals',headers={'X-CSRF-Token':csrf},json={'kind':'Interview','description':'Test interview request'})
        self.assertEqual(r.status_code,200)
        item_id=r.json()['id']
        result=self.c.post(f'/api/approvals/{item_id}/decision',headers={'X-CSRF-Token':csrf},json={'decision':'APPROVED'})
        self.assertEqual(result.json()['external_action_performed'],False)
        self.assertEqual(self.c.get('/api/overview').json()['verified_applications'],0)
        self.assertEqual(self.c.get('/api/overview').json()['pending_approvals'],0)

    def test_03_drafts_and_no_fake_publish(self):
        csrf=self.c.get('/api/me').json()['csrf']
        r=self.c.post('/api/drafts',headers={'X-CSRF-Token':csrf},json={'platform':'YouTube','title':'New AI update','body':'Verified article summary','source_url':'https://example.org/story'})
        self.assertEqual(r.status_code,200)
        self.assertFalse(r.json()['published'])
        overview=self.c.get('/api/overview').json()
        self.assertEqual(overview['content_drafts'],1)
        self.assertEqual(overview['published_posts'],0)
        blocked=self.c.post('/api/drafts',headers={'X-CSRF-Token':csrf},json={'platform':'Unlisted','title':'Demo','body':'Message'})
        self.assertEqual(blocked.status_code,400)

    def test_04_secure_password_rotation(self):
        csrf=self.c.get('/api/me').json()['csrf']
        r=self.c.post('/api/change-password',headers={'X-CSRF-Token':csrf},json={'current_password':'wrong password','new_password':'even stronger password 123'})
        self.assertEqual(r.status_code,403)
        r=self.c.post('/api/change-password',headers={'X-CSRF-Token':csrf},json={'current_password':'strong password 123','new_password':'even stronger password 123'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.c.get('/api/me').status_code,401)
        self.assertEqual(self.c.post('/api/login',json={'email':'admin@example.org','password':'strong password 123'}).status_code,401)
        self.assertEqual(self.c.post('/api/login',json={'email':'admin@example.org','password':'even stronger password 123'}).status_code,200)

    def test_05_security_headers_and_static_ui(self):
        r=self.c.get('/')
        self.assertEqual(r.status_code,200)
        self.assertIn('Content-Security-Policy',r.headers)
        self.assertIn('Job Hunter',r.text)
        self.assertEqual(self.c.get('/ui.css').status_code,200)
        self.assertEqual(self.c.get('/ui.js').status_code,200)

if __name__=='__main__':unittest.main()
