"""V8 local unit / API tests; all provider HTTP traffic uses fake transports."""
import importlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi.testclient import TestClient
from altron_web import job_feeds,job_leads,job_preparation,application_review,verified_submission as vs

CHECKS={k:True for k in application_review.ATTESTATIONS}
CONSENTS={k:True for k in vs.AUTHORIZE_CHECKS}
POST_ID='8123abcd-1a2b-3c4d-5e6f-123456789abc'
SITE='agencyportal'
JOB_URL=f'https://jobs.lever.co/{SITE}/{POST_ID}'
PROFILE={'full_name':'Real Candidate','email':'candidate@example.test','phone':'12345',
         'current_city':'Delhi','skills':['SEO'], 'target_roles':['SEO Executive'],
         'experience_years':None,'notice_period':'','resume_label':'resume.pdf'}
ENV={'ALTRON_ENABLE_LIVE_APPLY':'1','ALTRON_LEVER_SITE':SITE,
     'ALTRON_LEVER_API_KEY':'this-is-employer-secret','ALTRON_LEVER_CUSTOM_FORM_REVIEWED':'1'}


class FakeResponse:
    status=200
    headers={'Content-Type':'application/json; charset=utf-8'}
    def __init__(self,content):self.content=json.dumps(content).encode('utf-8')
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def read(self,n=-1):return self.content[:n]


class FakeLeverTransport:
    def __init__(self, *, success=True, mismatch=False, error=None):
        self.calls=[]
        self.success=success
        self.mismatch=mismatch
        self.error=error
    def open(self,req,timeout):
        self.calls.append((req.get_method(),req.full_url, req.data))
        if req.get_method()=='GET':
            return FakeResponse({'id': POST_ID, 'hostedUrl': 'https://jobs.lever.co/other/attacker' if self.mismatch else JOB_URL})
        if self.error:
            raise HTTPError(req.full_url,self.error,'rejected',{},None)
        return FakeResponse({'ok':True,'applicationId':'lever-confirmation-9988'} if self.success else {'ok':True})


class SubmissionUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)
        self.path=self.base/'main.sqlite3'
        with self.conn() as db:
            job_leads.install(db)
            job_feeds.install(db)
            job_preparation.install(db)
            application_review.install(db)
            vs.install(db)
            job_preparation.save_profile(db,PROFILE,updated_at='profile-1')
            row=db.execute('''INSERT INTO discovered_jobs
              (provider,board,external_id,url,title,company,location,first_seen,last_seen)
              VALUES (?,?,?,?,?,?,?,?,?)''',('Lever',SITE,POST_ID,JOB_URL,'SEO Executive',SITE,'Delhi','time','time'))
            self.job_id=row.lastrowid
            self.draft_id=job_preparation.prepare(db,'ats',self.job_id,timestamp='draft-1')['id']
            application_review.approve(db,self.draft_id,CHECKS)
        (self.base/'resumes').mkdir(mode=0o700)
        (self.base/'resumes'/'resume.pdf').write_bytes(b'%PDF-1.5\n'+b'X'*150)

    def tearDown(self):self.tmp.cleanup()

    @contextmanager
    def conn(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        finally:db.close()

    def authorize(self):
        with self.conn() as db:return vs.authorize(db,self.draft_id,**CONSENTS)

    def test_01_no_verification_without_provider_receipt(self):
        with self.conn() as db:
            self.assertEqual(vs.count_verified(db),0)
            self.assertEqual(vs.list_submissions(db),[])
            with self.assertRaisesRegex(ValueError,'All three'):
                vs.authorize(db,self.draft_id,**{**CONSENTS,'resume_confirmed':False})
        self.assertFalse(self.authorize()['external_action_performed'])
        with self.conn() as db:
            self.assertEqual(vs.count_verified(db),0)
            self.assertEqual(vs.list_submissions(db)[0]['state'],'AUTHORIZED')
            with self.assertRaisesRegex(ValueError,'already exists'):
                vs.authorize(db,self.draft_id,**CONSENTS)

    def test_02_no_credentials_blocks_before_outgoing_request(self):
        self.authorize()
        with self.assertRaisesRegex(vs.SubmissionError,'not configured'):
            vs.execute(self.conn,self.draft_id,self.base,environ={})
        with self.conn() as db:
            self.assertEqual(vs.list_submissions(db)[0]['state'],'AUTHORIZED')
            self.assertEqual(vs.count_verified(db),0)

    def test_03_manual_user_links_not_eligible(self):
        with self.conn() as db:
            lead=job_leads.add(db,platform='LinkedIn',url='https://www.linkedin.com/jobs/view/1234567890',
                               title='SEO Executive',company='Unknown Org',created_at='test')['id']
            draft=job_preparation.prepare(db,'manual',lead)['id']
            application_review.approve(db,draft,CHECKS)
            with self.assertRaisesRegex(vs.SubmissionError,'Manual job links'):
                vs.authorize(db,draft,**CONSENTS)

    def test_04_profile_mutation_blocks_after_auth(self):
        self.authorize()
        with self.conn() as db:
            job_preparation.save_profile(db,{**PROFILE,'skills':['HTML']},updated_at='profile-2')
        with self.assertRaisesRegex(vs.SubmissionError,'Draft or profile changed'):
            vs.execute(self.conn,self.draft_id,self.base,environ=ENV)

    def test_05_manual_report_mutual_exclusion(self):
        self.authorize()
        with self.conn() as db:
            with self.assertRaisesRegex(ValueError,'External submission path'):
                application_review.record_manual(db,self.draft_id,owner_attests=True)

    def test_06_success_requires_confirmed_provider_receipt(self):
        self.authorize()
        seen=[]
        def authorized_adapter(job,profile,cover,data_dir,*,environ):
            seen.append((job['provider'],profile['full_name'],cover))
            return 'lever-confirmation-9988'
        result=vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=authorized_adapter)
        self.assertTrue(result['provider_verified'])
        self.assertEqual(result['status'],'SUBMITTED_VERIFIED')
        self.assertEqual(result['confirmation_id'],'lever-confirmation-9988')
        self.assertEqual(len(seen),1)
        with self.conn() as db:
            self.assertEqual(vs.count_verified(db),1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM application_external_events").fetchone()[0],3)
            with self.assertRaisesRegex(ValueError,'Existing external submission'):
                job_preparation.prepare(db,'ats',self.job_id)
        with self.assertRaisesRegex(ValueError,'authorization required'):
            vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=authorized_adapter)
        self.assertEqual(len(seen),1)

    def test_07_missing_confirmation_stays_unknown_and_cannot_retry(self):
        self.authorize()
        calls=[]
        def no_receipt(*args,**kwargs):
            calls.append(True)
            raise vs.SubmissionError('Unconfirmed',code='NO_CONFIRMATION',possible_send=True)
        result=vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=no_receipt)
        self.assertEqual(result['status'],'OUTCOME_UNKNOWN')
        self.assertFalse(result['provider_verified'])
        with self.conn() as db:
            self.assertEqual(vs.count_verified(db),0)
        with self.assertRaisesRegex(ValueError,'authorization required'):
            vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=no_receipt)
        self.assertEqual(len(calls),1)

    def test_08_invalid_confirmation_is_not_verified(self):
        self.authorize()
        result=vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=lambda *a,**k:'fake')
        self.assertEqual(result['status'],'OUTCOME_UNKNOWN')
        with self.conn() as db:self.assertEqual(vs.count_verified(db),0)

    def test_09_provider_client_real_request_shape_and_reply_validation(self):
        with self.conn() as db:
            posting=db.execute('SELECT provider,board,external_id,url FROM discovered_jobs WHERE id=?',(self.job_id,)).fetchone()
            profile=job_preparation.get_profile(db)
        client=FakeLeverTransport()
        receipt=vs.lever_submit(dict(posting),profile,'Reviewed cover letter',self.base,environ=ENV,opener=client)
        self.assertEqual(receipt,'lever-confirmation-9988')
        self.assertEqual([call[0] for call in client.calls],['GET','POST'])
        self.assertNotIn('this-is-employer-secret',client.calls[0][1])
        self.assertIn('this-is-employer-secret',client.calls[1][1])
        self.assertIn(b'name="resume"',client.calls[1][2])
        self.assertIn(b'name="email"',client.calls[1][2])

    def test_10_provider_job_changed_prevents_personal_data_send(self):
        with self.conn() as db:
            posting=dict(db.execute('SELECT provider,board,external_id,url FROM discovered_jobs WHERE id=?',(self.job_id,)).fetchone())
            profile=job_preparation.get_profile(db)
        transport=FakeLeverTransport(mismatch=True)
        with self.assertRaisesRegex(vs.SubmissionError,'Posting identity or URL changed'):
            vs.lever_submit(posting,profile,'Letter',self.base,environ=ENV,opener=transport)
        self.assertEqual([c[0] for c in transport.calls],['GET'])

    def test_11_provider_no_application_id_not_a_success(self):
        with self.conn() as db:
            posting=dict(db.execute('SELECT provider,board,external_id,url FROM discovered_jobs WHERE id=?',(self.job_id,)).fetchone())
            profile=job_preparation.get_profile(db)
        transport=FakeLeverTransport(success=False)
        with self.assertRaisesRegex(vs.SubmissionError,'valid applicationId'):
            vs.lever_submit(posting,profile,'Letter',self.base,environ=ENV,opener=transport)
        self.assertEqual(len(transport.calls),2)

    def test_12_rate_limit_unknown_and_not_auto_retried(self):
        with self.conn() as db:
            posting=dict(db.execute('SELECT provider,board,external_id,url FROM discovered_jobs WHERE id=?',(self.job_id,)).fetchone())
            profile=job_preparation.get_profile(db)
        transport=FakeLeverTransport(error=429)
        with self.assertRaises(vs.SubmissionError) as ctx:
            vs.lever_submit(posting,profile,'Letter',self.base,environ=ENV,opener=transport)
        self.assertTrue(ctx.exception.possible_send)
        self.assertEqual(len(transport.calls),2)

    def test_13_invalid_or_symlink_resume_prevents_submit(self):
        path=self.base/'resumes'/'resume.pdf'
        path.write_bytes(b'not a PDF document')
        with self.assertRaisesRegex(vs.SubmissionError,'genuine PDF'):
            vs._resume_file(self.base,'resume.pdf')
        path.unlink()
        target=self.base/'outside.pdf'
        target.write_bytes(b'%PDF-1.4\n'+b'X'*50)
        path.symlink_to(target)
        with self.assertRaisesRegex(vs.SubmissionError,'missing'):
            vs._resume_file(self.base,'resume.pdf')
        for label in ('../evil.pdf','/etc/passwd','nested/resume.pdf','bad.txt'):
            with self.assertRaises(vs.SubmissionError):vs._resume_file(self.base,label)

    def test_14_legacy_review_history_remains_intact(self):
        self.authorize()
        with self.conn() as db:
            self.assertEqual(application_review.list_reviews(db)[0]['status'],'APPROVED_FOR_MANUAL')
            self.assertEqual(application_review.history(db,self.draft_id)[0]['event'],'OWNER_APPROVED_FOR_MANUAL')
            self.assertEqual(len(vs.list_submissions(db)),1)

    def test_19_unsent_authorization_can_be_canceled_safely(self):
        self.authorize()
        with self.conn() as db:
            result=vs.cancel_authorization(db,self.draft_id)
            self.assertEqual(result['state'],'CANCELED_BEFORE_SEND')
            self.assertEqual(vs.list_submissions(db),[])
            self.assertEqual(db.execute('SELECT event FROM application_external_events ORDER BY id DESC LIMIT 1').fetchone()[0],
                             'OWNER_CANCELED_UNSENT_AUTHORIZATION')
            self.assertFalse(application_review.record_manual(db,self.draft_id,owner_attests=True)['provider_verified'])

    def test_20_cannot_cancel_sent_or_ambiguous_application(self):
        self.authorize()
        result=vs.execute(self.conn,self.draft_id,self.base,environ=ENV,adapter=lambda *a,**k:'lever-confirmation-9988')
        self.assertTrue(result['provider_verified'])
        with self.conn() as db:
            with self.assertRaisesRegex(ValueError,'Only unsent'):
                vs.cancel_authorization(db,self.draft_id)

    def test_21_delivery_audit_has_no_candidate_pii_or_credentials(self):
        self.authorize()
        with self.conn() as db:
            log=vs.submission_history(db,self.draft_id)
        self.assertEqual(len(log),1)
        self.assertNotIn('candidate@example.test',str(log))
        self.assertNotIn('this-is-employer-secret',str(log))

    def test_15_provider_access_never_assumed(self):
        self.assertFalse(vs.capabilities({})['lever_enabled'])
        self.assertFalse(vs.capabilities({'ALTRON_ENABLE_LIVE_APPLY':'1'})['lever_enabled'])
        self.assertTrue(vs.capabilities(ENV)['lever_enabled'])
        self.assertEqual(vs.capabilities(ENV)['other_platforms'],'MANUAL_REQUIRED')


class SubmissionApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.original={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ.update(ALTRON_DATA_DIR=cls.temp.name,
                          ALTRON_SETUP_TOKEN='test-submission-token-not-for-production-123456',
                          ALTRON_SECURE_COOKIES='0')
        sys.modules.pop('altron_web.app',None)
        cls.mod=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.mod.app)
        assert cls.client.post('/api/setup',json={'email':'v8@example.test','password':'test-password-over-12chars',
            'setup_token':os.environ['ALTRON_SETUP_TOKEN']}).status_code==200
        r=cls.client.post('/api/login',json={'email':'v8@example.test','password':'test-password-over-12chars'})
        assert r.status_code==200
        cls.headers={'X-CSRF-Token':r.json()['csrf']}

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.temp.cleanup()
        for k,v in cls.original.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

    def test_16_auth_and_csrf_protected_and_no_mock_receipts(self):
        anon=TestClient(self.mod.app)
        self.assertEqual(anon.get('/api/application-submissions').status_code,401)
        self.assertEqual(anon.post('/api/application-submissions/1/authorize',json=CONSENTS).status_code,401)
        self.assertEqual(self.client.post('/api/application-submissions/1/authorize',json=CONSENTS).status_code,403)
        self.assertEqual(self.client.post('/api/application-submissions/1/execute',json={}).status_code,403)
        self.assertEqual(self.client.get('/api/application-submissions').json()['items'],[])
        self.assertEqual(self.client.get('/api/overview').json()['verified_applications'],0)

    def test_17_invalid_draft_never_submitted(self):
        r=self.client.post('/api/application-submissions/99999/authorize',headers=self.headers,json=CONSENTS)
        self.assertEqual(r.status_code,400)
        self.assertEqual(self.client.get('/api/application-submissions').json()['items'],[])

    def test_22_delivery_audit_requires_login(self):
        anonymous=TestClient(self.mod.app)
        self.assertEqual(anonymous.get('/api/application-submissions/1/history').status_code,401)
        self.assertEqual(self.client.get('/api/application-submissions/1/history').status_code,200)

    def test_23_end_to_end_api_authorize_block_and_cancel(self):
        # Real routes, no outgoing network: missing employer creds must block before send.
        self.assertEqual(self.client.put('/api/applicant-profile',headers=self.headers,json=PROFILE).status_code,200)
        with self.mod.database() as db:
            row=db.execute('''INSERT INTO discovered_jobs (provider,board,external_id,url,title,company,location,first_seen,last_seen)
              VALUES (?,?,?,?,?,?,?,?,?)''',('Lever',SITE,POST_ID,JOB_URL,'SEO Executive',SITE,'Delhi','time','time'))
            job_id=row.lastrowid
        prep=self.client.post('/api/application-drafts/prepare',headers=self.headers,
                              json={'job_source':'ats','job_id':job_id})
        self.assertEqual(prep.status_code,200,prep.text)
        draft=prep.json()['id']
        review=self.client.post(f'/api/application-reviews/{draft}/approve',headers=self.headers,json=CHECKS)
        self.assertEqual(review.status_code,200,review.text)
        authorize=self.client.post(f'/api/application-submissions/{draft}/authorize',headers=self.headers,json=CONSENTS)
        self.assertEqual(authorize.status_code,200,authorize.text)
        self.assertFalse(authorize.json()['external_action_performed'])
        with patch.dict(os.environ,{'ALTRON_ENABLE_LIVE_APPLY':'0'},clear=False):
            execute=self.client.post(f'/api/application-submissions/{draft}/execute',headers=self.headers,json={})
        self.assertEqual(execute.status_code,409,execute.text)
        self.assertEqual(self.client.get('/api/overview').json()['verified_applications'],0)
        history=self.client.get(f'/api/application-submissions/{draft}/history')
        self.assertEqual(history.status_code,200)
        self.assertEqual(len(history.json()['events']),1)
        canceled=self.client.post(f'/api/application-submissions/{draft}/cancel',headers=self.headers,json={})
        self.assertEqual(canceled.status_code,200,canceled.text)
        self.assertEqual(canceled.json()['state'],'CANCELED_BEFORE_SEND')
        self.assertEqual(self.client.get('/api/application-submissions').json()['items'],[])

    def test_18_frontend_present_and_bound(self):
        html=self.client.get('/').text
        js=self.client.get('/ui.js').text
        self.assertIn('External application delivery',html)
        self.assertIn('authorize-external',js)
        self.assertIn('execute-external',js)
        self.assertIn('api/application-submissions',js)


if __name__=='__main__':unittest.main()
