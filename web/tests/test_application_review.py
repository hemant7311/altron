"""No tests call real job platforms. All job and receipt data are fixtures."""
import importlib
import os
import sqlite3
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient
from altron_web import job_leads,job_feeds,job_preparation,application_review

PROFILE={
    'full_name':'Candidate Example','email':'candidate@example.test',
    'phone':'','current_city':'Delhi','skills':['SEO','Python'],
    'target_roles':['SEO Executive'],'experience_years':None,
    'notice_period':'','resume_label':'my-resume.pdf',
}
CHECKS={k:True for k in application_review.ATTESTATIONS}


class ApplicationReviewUnitTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        job_leads.install(self.db)
        job_feeds.install(self.db)
        job_preparation.install(self.db)
        application_review.install(self.db)
        job_preparation.save_profile(self.db,PROFILE,updated_at='profile-1')
        self.lead=job_leads.add(self.db,platform='LinkedIn',
            url='https://www.linkedin.com/jobs/view/888777666',
            title='SEO Executive',company='Unverified Employer',
            required_skills=['SEO'],created_at='now')['id']
        self.draft=job_preparation.prepare(self.db,'manual',self.lead,timestamp='draft-1')['id']

    def tearDown(self):
        self.db.close()

    def review(self):
        return application_review.list_reviews(self.db)[0]

    def test_01_requires_all_owner_checks_and_never_sends(self):
        self.assertEqual(self.review()['status'],'REVIEW_REQUIRED')
        with self.assertRaisesRegex(ValueError,'All four'):
            application_review.approve(self.db,self.draft,{**CHECKS,'resume_handled':False})
        self.assertEqual(application_review.history(self.db,self.draft),[])
        result=application_review.approve(self.db,self.draft,CHECKS,at='approval-time')
        self.assertEqual(result['state'],'APPROVED_FOR_MANUAL')
        self.assertFalse(result['submitted'])
        self.assertFalse(result['provider_verified'])
        self.assertEqual(self.review()['status'],'APPROVED_FOR_MANUAL')
        self.assertEqual(len(application_review.history(self.db,self.draft)),1)
        with self.assertRaisesRegex(ValueError,'already approved'):
            application_review.approve(self.db,self.draft,CHECKS)

    def test_02_owner_report_is_not_provider_verified_and_duplicate_blocked(self):
        with self.assertRaisesRegex(ValueError,'approved draft'):
            application_review.record_manual(self.db,self.draft,owner_attests=True)
        application_review.approve(self.db,self.draft,CHECKS)
        with self.assertRaisesRegex(ValueError,'Explicit owner'):
            application_review.record_manual(self.db,self.draft,owner_attests=False)
        result=application_review.record_manual(self.db,self.draft,
             owner_attests=True,reference='human entered code',notes='Applied manually on website',at='reported')
        self.assertFalse(result['provider_verified'])
        self.assertFalse(result['submitted_by_system'])
        self.assertFalse(result['external_action_performed'])
        item=self.review()
        self.assertEqual(item['status'],'USER_REPORTED_UNVERIFIED')
        self.assertEqual(item['user_reference'],'human entered code')
        self.assertEqual([e['event'] for e in application_review.history(self.db,self.draft)],
            ['OWNER_APPROVED_FOR_MANUAL','USER_REPORTED_UNVERIFIED'])
        with self.assertRaisesRegex(ValueError,'already reported'):
            application_review.record_manual(self.db,self.draft,owner_attests=True)
        with self.assertRaisesRegex(ValueError,'already reported'):
            application_review.approve(self.db,self.draft,CHECKS)

    def test_03_profile_changed_invalidates_approval_until_fresh_preparation(self):
        application_review.approve(self.db,self.draft,CHECKS)
        job_preparation.save_profile(self.db,{**PROFILE,'skills':['Python']},updated_at='profile-2')
        self.assertEqual(self.review()['status'],'REPREPARE_REQUIRED')
        with self.assertRaisesRegex(ValueError,'prepare a fresh'):
            application_review.record_manual(self.db,self.draft,owner_attests=True)
        with self.assertRaisesRegex(ValueError,'prepare a fresh'):
            application_review.approve(self.db,self.draft,CHECKS)
        latest=job_preparation.prepare(self.db,'manual',self.lead,timestamp='draft-2')
        self.assertEqual(latest['id'],self.draft)
        self.assertEqual(self.review()['status'],'REVIEW_REQUIRED')
        application_review.approve(self.db,self.draft,CHECKS)
        self.assertEqual(self.review()['status'],'APPROVED_FOR_MANUAL')
        self.assertEqual([e['revision'] for e in application_review.history(self.db,self.draft)], [1,2])

    def test_04_job_changed_invalidates_approval(self):
        application_review.approve(self.db,self.draft,CHECKS)
        self.db.execute('UPDATE job_leads SET title=? WHERE id=?',('New job title',self.lead))
        self.assertEqual(self.review()['status'],'REPREPARE_REQUIRED')
        with self.assertRaises(ValueError):
            application_review.record_manual(self.db,self.draft,owner_attests=True)

    def test_05_invalid_data_and_forged_ids_rejected(self):
        for bogus in [0,True,-12,999999]:
            with self.assertRaises(ValueError):
                application_review.approve(self.db,bogus,CHECKS)
        application_review.approve(self.db,self.draft,CHECKS)
        for reference,notes in [('A\nB',''),('A'*201,''),('','X'*1001)]:
            with self.assertRaises(ValueError):
                application_review.record_manual(self.db,self.draft,owner_attests=True,reference=reference,notes=notes)
        self.assertEqual(self.review()['status'],'APPROVED_FOR_MANUAL')

    def test_06_regeneration_does_not_erase_submission_history(self):
        application_review.approve(self.db,self.draft,CHECKS)
        application_review.record_manual(self.db,self.draft,owner_attests=True)
        job_preparation.prepare(self.db,'manual',self.lead,timestamp='another-revision')
        self.assertEqual(self.review()['status'],'USER_REPORTED_UNVERIFIED')
        with self.assertRaisesRegex(ValueError,'already reported'):
            application_review.approve(self.db,self.draft,CHECKS)
        self.assertEqual(len(application_review.history(self.db,self.draft)),2)

    def test_07_non_destructive_legacy_v6_migration(self):
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        db.executescript('''CREATE TABLE application_drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_source TEXT NOT NULL, source_job_id INTEGER NOT NULL,
        job_title TEXT NOT NULL, company TEXT NOT NULL, application_url TEXT NOT NULL,
        cover_letter TEXT NOT NULL, match_score INTEGER, matched_skills TEXT NOT NULL,
        missing_skills TEXT NOT NULL, review_notes TEXT NOT NULL, state TEXT NOT NULL,
        updated_at TEXT NOT NULL, UNIQUE(job_source,source_job_id));
        INSERT INTO application_drafts
        (job_source,source_job_id,job_title,company,application_url,cover_letter,
         match_score,matched_skills,missing_skills,review_notes,state,updated_at)
        VALUES ('manual',1,'Old job','Old Company','https://example.org/j/1','old letter',
                NULL,'[]','[]','[]','REVIEW_REQUIRED','old');''')
        try:
            job_preparation.install(db)
            application_review.install(db)
            row=db.execute('SELECT cover_letter,revision,profile_updated_at FROM application_drafts').fetchone()
            self.assertEqual(row['cover_letter'],'old letter')
            self.assertEqual(row['revision'],1)
            self.assertEqual(row['profile_updated_at'],'')
            self.assertEqual(application_review.list_reviews(db)[0]['status'],'REPREPARE_REQUIRED')
        finally:
            db.close()


class ApplicationReviewApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        os.environ.update(ALTRON_DATA_DIR=cls.temp.name,
           ALTRON_SETUP_TOKEN='test-secret-not-for-production-1234567890',
           ALTRON_SECURE_COOKIES='0')
        sys.modules.pop('altron_web.app',None)
        cls.mod=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.mod.app)
        created=cls.client.post('/api/setup',json={'email':'review@test.local',
                  'password':'strong password for tests','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        assert created.status_code==200,created.text
        login=cls.client.post('/api/login',json={'email':'review@test.local','password':'strong password for tests'})
        assert login.status_code==200,login.text
        cls.csrf=login.json()['csrf']
        cls.headers={'X-CSRF-Token':cls.csrf}

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.temp.cleanup()
        for key in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES']:
            os.environ.pop(key,None)

    def test_08_auth_and_csrf_enforced(self):
        anon=TestClient(self.mod.app)
        self.assertEqual(anon.get('/api/application-reviews').status_code,401)
        self.assertEqual(anon.get('/api/application-reviews/1/history').status_code,401)
        self.assertEqual(anon.post('/api/application-reviews/1/approve',json=CHECKS).status_code,401)
        self.assertEqual(self.client.post('/api/application-reviews/1/approve',json=CHECKS).status_code,403)
        self.assertEqual(self.client.post('/api/application-reviews/1/manual-report',json={'owner_attests':True}).status_code,403)

    def test_09_end_to_end_approval_then_unverified_report(self):
        r=self.client.put('/api/applicant-profile',json=PROFILE,headers=self.headers)
        self.assertEqual(r.status_code,200,r.text)
        r=self.client.post('/api/job-leads',headers=self.headers,json={
            'platform':'LinkedIn','url':'https://www.linkedin.com/jobs/view/111222333',
            'title':'SEO Executive','company':'Employer Under Review','required_skills':['SEO']})
        self.assertEqual(r.status_code,200,r.text)
        lead=r.json()['id']
        r=self.client.post('/api/application-drafts/prepare',headers=self.headers,
            json={'job_source':'manual','job_id':lead})
        self.assertEqual(r.status_code,200,r.text)
        draft_id=r.json()['id']
        r=self.client.post(f'/api/application-reviews/{draft_id}/approve',headers=self.headers,
            json={**CHECKS,'job_checked':False})
        self.assertEqual(r.status_code,400)
        r=self.client.post(f'/api/application-reviews/{draft_id}/approve',headers=self.headers,json=CHECKS)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['state'],'APPROVED_FOR_MANUAL')
        r=self.client.post(f'/api/application-reviews/{draft_id}/manual-report',headers=self.headers,
            json={'owner_attests':True,'reference':'User-provided token','notes':'I clicked submit on the website'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(r.json()['provider_verified'])
        self.assertEqual(self.client.get('/api/overview').json()['verified_applications'],0)
        self.assertEqual(self.client.get('/api/application-reviews').json()['items'][0]['status'],
                         'USER_REPORTED_UNVERIFIED')
        self.assertEqual(len(self.client.get(f'/api/application-reviews/{draft_id}/history').json()['events']),2)

    def test_10_duplicate_and_untrusted_report_cannot_create_verified_count(self):
        draft=self.client.get('/api/application-drafts').json()['items'][0]['id']
        again=self.client.post(f'/api/application-reviews/{draft}/manual-report',headers=self.headers,
            json={'owner_attests':True,'reference':'fabricated value'})
        self.assertEqual(again.status_code,400)
        self.assertEqual(self.client.get('/api/overview').json()['verified_applications'],0)
        self.assertEqual(self.client.get('/api/jobs').json()['jobs'],[])
        r=self.client.post('/api/application-reviews/888/approve',headers=self.headers,json=CHECKS)
        self.assertEqual(r.status_code,400)

    def test_11_dashboard_has_real_approval_controls(self):
        self.assertIn('Owner verification checklist',self.client.get('/ui.js').text)
        self.assertIn('approve-application',self.client.get('/ui.js').text)
        self.assertIn('report-manual',self.client.get('/ui.js').text)
        self.assertIn('review-state',self.client.get('/ui.css').text)


if __name__=='__main__': unittest.main()
