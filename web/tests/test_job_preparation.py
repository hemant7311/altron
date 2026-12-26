import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from fastapi.testclient import TestClient
from altron_web import job_leads, job_feeds, job_preparation


PROFILE = dict(full_name='Asha Test',email='asha@example.test',phone='',current_city='Delhi',
               skills=['SEO','Meta Ads'],target_roles=['SEO Specialist'],experience_years=None,
               notice_period='',resume_label='')


class PreparationUnitTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        job_leads.install(self.db)
        job_feeds.install(self.db)
        job_preparation.install(self.db)

    def tearDown(self):
        self.db.close()

    def make_lead(self, *, skills=None):
        return job_leads.add(self.db, platform='LinkedIn',
           url='https://www.linkedin.com/jobs/view/12345',
           title='SEO Specialist',company='Real Company To Verify',created_at='today',
           required_skills=skills if skills is not None else ['SEO','Python','Google Ads'])['id']

    def test_01_empty_profile_and_no_draft(self):
        self.assertFalse(job_preparation.get_profile(self.db)['configured'])
        job_id=self.make_lead()
        with self.assertRaisesRegex(ValueError,'Save your real applicant profile'):
            job_preparation.prepare(self.db,'manual',job_id)
        self.assertEqual(job_preparation.list_drafts(self.db),[])

    def test_02_save_profile_and_explicit_skill_gap(self):
        job_preparation.save_profile(self.db,PROFILE)
        lead=self.make_lead()
        item=job_preparation.prepare(self.db,'manual',lead,timestamp='2026-12-17')
        self.assertFalse(item['submitted'])
        self.assertFalse(item['external_action_performed'])
        self.assertEqual(item['state'],'REVIEW_REQUIRED')
        self.assertEqual(item['match_score'],33)
        draft=job_preparation.list_drafts(self.db)[0]
        self.assertEqual(draft['matched_skills'],['SEO'])
        self.assertEqual(draft['missing_skills'],['Python','Google Ads'])
        self.assertIn('Asha Test',draft['cover_letter'])
        self.assertNotIn('2 years',draft['cover_letter'])
        self.assertNotIn('experience_years',draft['cover_letter'])
        self.assertTrue(any('unverified' not in note.lower() for note in draft['review_notes']))

    def test_03_duplicate_draft_reuse_refresh(self):
        job_preparation.save_profile(self.db,PROFILE)
        lead=self.make_lead()
        first=job_preparation.prepare(self.db,'manual',lead,timestamp='earlier')
        updated={**PROFILE,'skills':['Python']}
        job_preparation.save_profile(self.db,updated)
        second=job_preparation.prepare(self.db,'manual',lead,timestamp='later')
        self.assertEqual(first['id'],second['id'])
        self.assertEqual(len(job_preparation.list_drafts(self.db)),1)
        self.assertEqual(job_preparation.list_drafts(self.db)[0]['updated_at'],'later')
        self.assertEqual(second['match_score'],33)

    def test_04_ats_unknown_score_and_no_qualifications_invented(self):
        job_preparation.save_profile(self.db,PROFILE)
        self.db.execute('''INSERT INTO discovered_jobs
           (provider,board,external_id,url,title,company,location,first_seen,last_seen)
           VALUES (?,?,?,?,?,?,?,?,?)''',('Lever','org','1','https://jobs.lever.co/org/123','Digital Marketing','org','','t','t'))
        item=job_preparation.prepare(self.db,'ats',1)
        self.assertIsNone(item['match_score'])
        draft=job_preparation.list_drafts(self.db)[0]
        self.assertIn('no validated skill requirements',' '.join(draft['review_notes']))
        self.assertNotIn('years of experience',draft['cover_letter'])

    def test_05_rejects_forged_source_reference_and_fake_profile(self):
        for source,job_id in [('fake',1),('manual',True),('ats',-3),('manual',999)]:
            with self.assertRaises(ValueError):
                job_preparation.prepare(self.db,source,job_id)
        for fake in [{**PROFILE,'email':'not-an-email'},
                     {**PROFILE,'skills':['SEO\nI have 20 years experience']},
                     {**PROFILE,'experience_years':-1},
                     {**PROFILE,'full_name':'X\r\nBcc: victim@example.test'},
                     {**PROFILE,'target_roles':['']*41}]:
            with self.assertRaises(ValueError):
                job_preparation.save_profile(self.db,fake)
        self.assertFalse(job_preparation.get_profile(self.db)['configured'])


class PreparationApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ.update(ALTRON_DATA_DIR=cls.temp.name,
           ALTRON_SETUP_TOKEN='test-token-only-never-use-in-prod-long-enough',
           ALTRON_SECURE_COOKIES='0')
        sys.modules.pop('altron_web.app',None)
        cls.module=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.module.app)
        r=cls.client.post('/api/setup',json={'email':'admin@local.test',
               'password':'a strong test password 123',
               'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        assert r.status_code==200,r.text
        login=cls.client.post('/api/login',json={'email':'admin@local.test','password':'a strong test password 123'})
        assert login.status_code==200,login.text
        cls.csrf=login.json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.client.close();cls.temp.cleanup()
        for key in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(key,None)

    def test_01_auth_and_csrf_protect_profile_and_drafts(self):
        self.assertEqual(TestClient(self.module.app).get('/api/applicant-profile').status_code,401)
        self.assertEqual(self.client.put('/api/applicant-profile',json=PROFILE).status_code,403)
        self.assertEqual(self.client.post('/api/application-drafts/prepare',json={'job_source':'manual','job_id':1}).status_code,403)
        self.assertEqual(TestClient(self.module.app).get('/api/application-drafts').status_code,401)

    def test_02_save_real_profile_and_safe_manual_application_draft(self):
        r=self.client.put('/api/applicant-profile',json=PROFILE,headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(r.json()['submitted'])
        lead=self.client.post('/api/job-leads',headers={'X-CSRF-Token':self.csrf},json={
             'platform':'LinkedIn','url':'https://www.linkedin.com/jobs/view/987654',
             'title':'SEO Expert','company':'Example Hiring Co','required_skills':['SEO','JavaScript']})
        self.assertEqual(lead.status_code,200,lead.text)
        prepared=self.client.post('/api/application-drafts/prepare',headers={'X-CSRF-Token':self.csrf},json={
             'job_source':'manual','job_id':lead.json()['id']})
        self.assertEqual(prepared.status_code,200,prepared.text)
        self.assertEqual(prepared.json()['match_score'],50)
        self.assertFalse(prepared.json()['submitted'])
        drafts=self.client.get('/api/application-drafts').json()['items']
        self.assertEqual(len(drafts),1)
        self.assertIn('Example Hiring Co',drafts[0]['cover_letter'])
        self.assertEqual(self.client.get('/api/overview').json()['verified_applications'],0)

    def test_03_bad_profile_and_bogus_job_ref_rejected(self):
        changed=self.client.put('/api/applicant-profile',json={**PROFILE,'full_name':'a\nb'},headers={'X-CSRF-Token':self.csrf})
        self.assertEqual(changed.status_code,400)
        forged=self.client.post('/api/application-drafts/prepare',headers={'X-CSRF-Token':self.csrf},json={'job_source':'fake','job_id':1})
        self.assertEqual(forged.status_code,400)
        missing=self.client.post('/api/application-drafts/prepare',headers={'X-CSRF-Token':self.csrf},json={'job_source':'ats','job_id':999})
        self.assertEqual(missing.status_code,400)

    def test_04_ui_contains_profile_and_draft_reviews(self):
        r=self.client.get('/')
        self.assertIn('applicant-profile-form',r.text)
        self.assertIn('application-drafts-list',r.text)
        self.assertIn('prepare-application',self.client.get('/ui.js').text)


if __name__=='__main__':unittest.main()
