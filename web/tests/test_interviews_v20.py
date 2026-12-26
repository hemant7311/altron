"""V20 verifies local interview approval, Google Calendar idempotency, and API security."""
import importlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from altron_web import interviews, communications


TZ=ZoneInfo('Asia/Kolkata')


def appointment(days=3, hour=11):
    dt=(datetime.now(TZ)+timedelta(days=days)).replace(hour=hour,minute=0,second=0,microsecond=0)
    return dt.isoformat(),(dt+timedelta(minutes=45)).isoformat()


def defaults(**changes):
    start,end=appointment()
    data=dict(company='Company ABC',title='Digital Marketer Interview',contact='hr@example.org',
              start_at=start,end_at=end,time_zone='Asia/Kolkata',meeting_url='https://meet.google.com/abc-xyz',
              notes='Technical discussion')
    data.update(changes)
    return data


class DBTests(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:')
        self.con.row_factory=sqlite3.Row
        communications.install(self.con)
        interviews.install(self.con)

    def tearDown(self):
        self.con.close()

    def create(self,**kw):
        return interviews.create(self.con,**defaults(**kw))

    def approve(self, id):
        return interviews.approve(self.con,id,owner_approved=True,date_checked=True,contact_checked=True)

    def test_draft_does_not_schedule(self):
        row=self.create()
        self.assertEqual(row['state'],'DRAFT')
        self.assertIsNone(row['calendar_event_id'])
        self.assertEqual(len(interviews.list_reminders(self.con)),0)

    def test_approval_requires_all_checks_and_generates_local_reminders(self):
        row=self.create()
        for kw in ({},{'owner_approved':True},{'owner_approved':True,'date_checked':True}):
            with self.subTest(kw=kw),self.assertRaises(interviews.InterviewError):
                interviews.approve(self.con,row['id'],**kw)
        approved=self.approve(row['id'])
        self.assertEqual(approved['state'],'APPROVED')
        self.assertEqual([r['offset_minutes'] for r in interviews.list_reminders(self.con)],[15,60,1440])

    def test_approved_local_overlap_blocked(self):
        first=self.create()
        self.approve(first['id'])
        same=self.create(company='Second company')
        self.assertTrue(interviews.availability(self.con,same['id'])['local_busy'])
        with self.assertRaisesRegex(interviews.InterviewError,'overlaps'):
            self.approve(same['id'])
        start,end=appointment(hour=14)
        other=self.create(company='Second company',start_at=start,end_at=end)
        self.assertFalse(interviews.availability(self.con,other['id'])['local_busy'])
        self.approve(other['id'])

    def test_cancel_draft_or_approved_prevents_sync(self):
        row=self.create()
        self.assertEqual(interviews.cancel(self.con,row['id'])['state'],'CANCELLED')
        with self.assertRaises(interviews.InterviewError):self.approve(row['id'])
        other=self.create(company='Other firm')
        self.approve(other['id'])
        interviews.cancel(self.con,other['id'])
        self.assertTrue(all(r['state']=='CANCELLED' for r in interviews.list_reminders(self.con)))

    def test_protected_contact_cannot_link(self):
        msg=communications.import_message(self.con,channel='email',source_id='m1',sender='a@example.org',
                                          body='Please join interview next week')
        communications.save_contact(self.con,'email','a@example.org','friend')
        with self.assertRaisesRegex(interviews.InterviewError,'unprotected'):
            self.create(source_message_id=msg['id'])

    def test_recruiter_source_reclassification_invalidates_future_sync(self):
        msg=communications.import_message(self.con,channel='email',source_id='m1',sender='a@example.org',
                                          body='Your interview invitation is here')
        row=self.create(source_message_id=msg['id'])
        self.approve(row['id'])
        communications.save_contact(self.con,'email','a@example.org','personal')
        with self.assertRaisesRegex(interviews.InterviewError,'unprotected'):
            interviews.sync_google(self.factory,row['id'],self.fake_google(),owner_consent=True)

    def test_duplicate_recruiter_link_rejected(self):
        msg=communications.import_message(self.con,channel='email',source_id='m1',sender='a@example.org',
                                          body='Interview at 11AM')
        self.create(source_message_id=msg['id'])
        with self.assertRaisesRegex(interviews.InterviewError,'already exists'):
            self.create(source_message_id=msg['id'])

    def test_input_validation(self):
        start,end=appointment()
        bad=[dict(start_at=start[:16]),dict(end_at=start),dict(end_at=(datetime.fromisoformat(start)+timedelta(hours=5)).isoformat()),
             dict(start_at=start.replace('+05:30','+00:00'),end_at=end.replace('+05:30','+00:00')),
             dict(meeting_url='javascript:alert(1)'),dict(meeting_url='http://example.org'),dict(company='\x00')]
        for entry in bad:
            with self.subTest(entry=entry),self.assertRaises(interviews.InterviewError):self.create(**entry)
        self.assertEqual(len(interviews.list_interviews(self.con)),0)

    def test_reschedule_revokes_approval_and_rebuilds_reminders(self):
        row=self.create();self.approve(row['id'])
        start,end=appointment(hour=15)
        updated=interviews.reschedule(self.con,row['id'],start_at=start,end_at=end)
        self.assertEqual(updated['state'],'DRAFT')
        self.assertIsNone(updated['approval_digest'])
        self.assertEqual(interviews.list_reminders(self.con),[])
        self.approve(row['id'])
        self.assertEqual(len(interviews.list_reminders(self.con)),3)
        self.assertIn('RESCHEDULED_REAPPROVAL_REQUIRED',[x['event'] for x in interviews.history(self.con,row['id'])])

    def test_reschedule_never_changes_confirmed_google_event(self):
        row=self.create();self.approve(row['id'])
        interviews.sync_google(self.factory,row['id'],self.fake_google(),owner_consent=True)
        start,end=appointment(hour=15)
        with self.assertRaisesRegex(interviews.InterviewError,'reconcile'):
            interviews.reschedule(self.con,row['id'],start_at=start,end_at=end)

    def test_no_auto_send_or_external_booking(self):
        self.assertFalse(interviews.capabilities()['external_invites_enabled'])
        self.assertFalse(interviews.capabilities()['outbound_recruiter_messages_enabled'])
        row=self.create(); self.approve(row['id'])
        self.assertEqual(interviews.list_interviews(self.con)[0]['state'],'APPROVED')

    def test_local_reminders_are_not_external_notifications(self):
        row=self.create()
        self.approve(row['id'])
        moment=datetime.fromisoformat(row['start_at'])-timedelta(minutes=14)
        self.assertGreaterEqual(interviews.poll_reminders(self.con,moment),1)
        due=[r for r in interviews.list_reminders(self.con) if r['state']=='DUE']
        result=interviews.acknowledge_reminder(self.con,due[0]['id'])
        self.assertFalse(result['external_notification'])
        with self.assertRaises(interviews.InterviewError):interviews.acknowledge_reminder(self.con,due[0]['id'])

    @contextmanager
    def factory(self):
        yield self.con
        self.con.commit()

    def fake_google(self, *, readback='valid', busy=False, fail_insert=False):
        self.calls=[]
        def transport(method,path,payload,token):
            self.calls.append((method,path))
            if path=='/freeBusy':
                return {'calendars':{'primary':{'busy':[{'start':payload['timeMin'],'end':payload['timeMax']} ] if busy else []}}}
            if method=='POST':
                if fail_insert:raise interviews.InterviewError('Simulated network error')
                return {'id':'provider-event-123'}
            row=interviews.list_interviews(self.con)[0]
            if readback=='wrong':
                return {'id':'provider-event-123','status':'cancelled'}
            return {'id':'provider-event-123','status':'confirmed',
                'start':{'dateTime':row['start_at']},'end':{'dateTime':row['end_at']},
                'extendedProperties':{'private':{'altron_interview_id':str(row['id'])}}}
        return interviews.GoogleCalendarClient('fake-private-token',transport=transport)

    def test_explicit_consent_required(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google()
        with self.assertRaisesRegex(interviews.InterviewError,'consent'):
            interviews.sync_google(self.factory,row['id'],gateway)
        self.assertEqual(self.calls,[])

    def test_google_busy_prevents_event_creation(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google(busy=True)
        with self.assertRaisesRegex(interviews.InterviewError,'busy'):
            interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(interviews.detail(self.con,row['id'])['state'],'APPROVED')

    def test_google_confirmation_must_read_back_exact_event(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google()
        result=interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertTrue(result['verified'])
        self.assertEqual([m for m,_ in self.calls],['POST','POST','GET'])
        self.assertEqual(interviews.detail(self.con,row['id'])['state'],'GOOGLE_CONFIRMED')
        with self.assertRaises(interviews.InterviewError):interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        with self.assertRaises(interviews.InterviewError):interviews.cancel(self.con,row['id'])

    def test_unknown_outcome_never_retried(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google(fail_insert=True)
        result=interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN')
        self.assertEqual([m for m,_ in self.calls],['POST','POST'])
        with self.assertRaises(interviews.InterviewError):
            interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertEqual([m for m,_ in self.calls],['POST','POST'])

    def test_readback_mismatch_is_unknown(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google(readback='wrong')
        result=interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(result['provider_event_id'],'provider-event-123')

    def test_calendar_invalid_freebusy_is_rejected_before_post(self):
        g=interviews.GoogleCalendarClient('fake',transport=lambda *args:{'calendars':{'primary':{'errors':[{}]}}})
        with self.assertRaises(interviews.InterviewError):g.freebusy(*appointment())

    def test_calendar_token_not_in_audit_or_sqlite(self):
        row=self.create();self.approve(row['id']);gateway=self.fake_google()
        interviews.sync_google(self.factory,row['id'],gateway,owner_consent=True)
        self.assertNotIn('fake-private-token',str(interviews.detail(self.con,row['id'])))
        self.assertNotIn('fake-private-token',str(interviews.history(self.con,row['id'])))


class APITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN')}
        os.environ['ALTRON_DATA_DIR']=self.tmp.name
        os.environ['ALTRON_SETUP_TOKEN']='v20-setup-token-123456789012'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        os.environ.pop('ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN',None)
        import altron_web.app as m
        self.module=importlib.reload(m)
        self.client=TestClient(self.module.app)

    def tearDown(self):
        self.client.close()
        for k,v in self.old.items():
            if v is None: os.environ.pop(k,None)
            else:os.environ[k]=v
        self.tmp.cleanup()

    def auth(self):
        self.assertEqual(self.client.post('/api/setup',json={'email':'owner@example.org','password':'safe-long-password-12345',
            'setup_token':os.environ['ALTRON_SETUP_TOKEN']}).status_code,200)
        login=self.client.post('/api/login',json={'email':'owner@example.org','password':'safe-long-password-12345'})
        self.assertEqual(login.status_code,200)
        return {'X-CSRF-Token':login.json()['csrf']}

    def test_api_auth_csrf_and_no_provider_without_config(self):
        entry=defaults()
        self.assertEqual(self.client.get('/api/interviews').status_code,401)
        self.assertEqual(self.client.post('/api/interviews',json=entry).status_code,401)
        hdr=self.auth()
        self.assertEqual(self.client.post('/api/interviews',json=entry).status_code,403)
        created=self.client.post('/api/interviews',headers=hdr,json=entry)
        self.assertEqual(created.status_code,200,created.text)
        id=created.json()['id']
        self.assertEqual(self.client.get('/api/interviews').json()['items'][0]['state'],'DRAFT')
        self.assertEqual(self.client.post(f'/api/interviews/{id}/approve',json={'owner_approved':True,'date_checked':True,'contact_checked':True}).status_code,403)
        approved=self.client.post(f'/api/interviews/{id}/approve',headers=hdr,json={'owner_approved':True,'date_checked':True,'contact_checked':True})
        self.assertEqual(approved.status_code,200,approved.text)
        failed=self.client.post(f'/api/interviews/{id}/sync-google',headers=hdr,json={'owner_consent':True})
        self.assertEqual(failed.status_code,400)
        self.assertEqual(self.client.get('/api/interviews').json()['items'][0]['state'],'APPROVED')
        self.assertFalse(self.client.get('/api/interviews/capabilities').json()['google_connected'])

    def test_api_reschedule_revokes_local_approval(self):
        hdr=self.auth()
        r=self.client.post('/api/interviews',headers=hdr,json=defaults())
        self.assertEqual(r.status_code,200,r.text)
        id=r.json()['id']
        self.assertEqual(self.client.post(f'/api/interviews/{id}/approve',headers=hdr,json={
          'owner_approved':True,'date_checked':True,'contact_checked':True}).status_code,200)
        start,end=appointment(hour=15)
        self.assertEqual(self.client.post(f'/api/interviews/{id}/reschedule',json={
          'start_at':start,'end_at':end}).status_code,403)
        result=self.client.post(f'/api/interviews/{id}/reschedule',headers=hdr,json={
          'start_at':start,'end_at':end})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['state'],'DRAFT')

    def test_frontend_visible_and_remote_action_gated(self):
        self.auth()
        html=self.client.get('/').text
        js=self.client.get('/ui.js').text
        self.assertIn('data-view="interviews"',html)
        self.assertIn('interview-proposal-form',html)
        self.assertIn('interview-reminder-list',html)
        self.assertIn('refreshInterviews()',js)
        self.assertIn('owner_consent',js)
        self.assertNotIn('fake-google-secret',js)

    def test_invalid_iso_and_protected_messages_rejected(self):
        hdr=self.auth()
        bad=defaults(start_at='2027-05-05T10:00:00',end_at='2027-05-05T11:00:00')
        self.assertEqual(self.client.post('/api/interviews',headers=hdr,json=bad).status_code,400)
        self.assertEqual(self.client.get('/api/interviews/reminders').status_code,200)

    def test_api_local_approve_cancel_and_audit(self):
        hdr=self.auth()
        r=self.client.post('/api/interviews',headers=hdr,json=defaults())
        self.assertEqual(r.status_code,200,r.text)
        id=r.json()['id']
        self.assertFalse(self.client.get(f'/api/interviews/{id}/availability').json()['google_checked'])
        self.assertEqual(self.client.post(f'/api/interviews/{id}/approve',headers=hdr,json={}).status_code,400)
        self.assertEqual(self.client.post(f'/api/interviews/{id}/approve',headers=hdr,json={
            'owner_approved':True,'date_checked':True,'contact_checked':True}).status_code,200)
        self.assertEqual(self.client.post(f'/api/interviews/{id}/cancel',headers=hdr).status_code,200)
        self.assertIn('CANCELLED',[x['event'] for x in self.client.get(f'/api/interviews/{id}/history').json()['items']])

if __name__=='__main__':unittest.main()
