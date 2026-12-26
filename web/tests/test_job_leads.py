import importlib
import os
import sys
import tempfile
import unittest
from fastapi.testclient import TestClient
from altron_web import job_leads

class JobLeadAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        os.environ.update(ALTRON_DATA_DIR=cls.temp.name,
                          ALTRON_SETUP_TOKEN='strong-local-setup-token-with-length-12345',
                          ALTRON_SECURE_COOKIES='0')
        sys.modules.pop('altron_web.app', None)
        cls.api = importlib.import_module('altron_web.app')
        cls.c = TestClient(cls.api.app)
        cls.c.post('/api/setup', json={'email':'admin@local.test',
            'password':'correct horse battery staple','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        cls.csrf = cls.c.post('/api/login',json={'email':'admin@local.test',
            'password':'correct horse battery staple'}).json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        cls.temp.cleanup()
        for k in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(k,None)

    def sample(self):
        return {'platform':'LinkedIn','url':'https://www.linkedin.com/jobs/view/12345678/',
                'title':'SEO Executive','company':'Real job provided by user',
                'required_skills':['SEO','Google Ads'], 'profile_skills':['SEO']}

    def test_01_requires_auth_and_csrf(self):
        self.assertEqual(TestClient(self.api.app).get('/api/job-leads').status_code,401)
        self.assertEqual(self.c.post('/api/job-leads',json=self.sample()).status_code,403)

    def test_02_saves_unverified_lead_without_submission(self):
        r=self.c.post('/api/job-leads',json=self.sample(),headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['match_score'],50)
        self.assertFalse(r.json()['submitted'])
        self.assertEqual(r.json()['source_state'],'USER_SUPPLIED_UNVERIFIED')
        self.assertEqual(len(self.c.get('/api/job-leads').json()['items']),1)
        self.assertEqual(self.c.get('/api/overview').json()['verified_applications'],0)

    def test_03_duplicate_rejected(self):
        r=self.c.post('/api/job-leads',json=self.sample(),headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,400)

    def test_04_phishing_hosts_rejected(self):
        for host in ['linkedin.com.attacker.example','evil-linkedin.com','127.0.0.1','linkedin.com:8080']:
            d={**self.sample(),'url':'https://'+host+'/jobs/view/888'}
            self.assertEqual(self.c.post('/api/job-leads',json=d,headers={'X-CSRF-Token':self.csrf}).status_code,400)

    def test_05_unknown_match_not_invented(self):
        self.assertIsNone(job_leads.score([],['SEO']))
        self.assertIsNone(job_leads.score(['SEO'],[]))

if __name__=='__main__': unittest.main()
