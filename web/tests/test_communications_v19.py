"""V19 communication policy, safe local approvals and private API regression."""
import importlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from fastapi.testclient import TestClient
from altron_web import communications as comm

class CommunicationPolicyTests(unittest.TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:')
        self.conn.row_factory=sqlite3.Row
        comm.install(self.conn)

    def tearDown(self): self.conn.close()

    def inbound(self, **kwargs):
        params={'channel':'email','source_id':'email-1','sender':'hiring@company.example',
                'subject':'Hi','body':'I have a quick question about your work.'}
        params.update(kwargs)
        return comm.import_message(self.conn,**params)

    def test_saved_friends_are_notify_only_even_when_recruiting(self):
        for cat in ('friend','family','personal'):
            with self.subTest(category=cat):
                addr=f'{cat}@example.com'
                comm.save_contact(self.conn,'email',addr,cat)
                r=self.inbound(source_id=cat,sender=addr,subject='Interview scheduled',body='Hi, are you free?')
                self.assertEqual(r['decision'],'NOTIFY_ONLY')
                with self.assertRaises(comm.CommunicationError): comm.draft_reply(self.conn,r['id'],'Reply')

    def test_contact_policy_update_revokes_previously_approved_draft(self):
        id=self.inbound()['id']
        comm.draft_reply(self.conn,id,'Drafted response')
        comm.authorize(self.conn,id,owner_approved=True,recipient_checked=True,text_checked=True)
        self.assertEqual(comm.summary(self.conn)['approved_unsent'],1)
        comm.save_contact(self.conn,'email','hiring@company.example','family')
        msg=comm.list_messages(self.conn)[0]
        self.assertEqual((msg['decision'],msg['draft_state']),('NOTIFY_ONLY','CANCELLED'))
        self.assertEqual(comm.summary(self.conn)['approved_unsent'],0)
        with self.assertRaises(comm.CommunicationError):comm.draft_reply(self.conn,id,'Another reply')
        self.assertIn('CONTACT_POLICY_CHANGED',[e['event'] for e in comm.history(self.conn,id)])

    def test_unknown_requires_manual_review(self):
        r=self.inbound()
        self.assertEqual((r['category'],r['decision']),('unknown','REVIEW_REQUIRED'))
        self.assertFalse(r['sent'])

    def test_recruiter_is_always_approval_required(self):
        r=self.inbound(subject='You are shortlisted for interview')
        self.assertEqual(r['decision'],'APPROVAL_REQUIRED')
        self.assertEqual(r['category'],'recruiter')

    def test_known_company_generates_no_unapproved_acknowledgment(self):
        comm.save_contact(self.conn,'email','hiring@company.example','company')
        r=self.inbound()
        self.assertEqual(r['decision'],'ACK_DRAFT_ONLY')
        self.assertEqual(comm.summary(self.conn)['approved_unsent'],0)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM communication_outbox').fetchone()[0],0)

    def test_sensitive_content_overrides_company_contact(self):
        comm.save_contact(self.conn,'email','hiring@company.example','company')
        r=self.inbound(body='Send your one-time password to verify.')
        self.assertEqual((r['category'],r['decision']),('sensitive','REVIEW_REQUIRED'))

    def test_recruiter_overrides_company_with_no_auto_ack(self):
        comm.save_contact(self.conn,'email','hiring@company.example','company')
        r=self.inbound(body='Are you available for a job interview?')
        self.assertEqual((r['category'],r['decision']),('recruiter','APPROVAL_REQUIRED'))

    def test_whatsapp_requires_e164_and_email_checks(self):
        valid=comm.save_contact(self.conn,'whatsapp','+919876543210','personal')
        self.assertEqual(valid['sender'],'+919876543210')
        for channel,addr in (('whatsapp','9876543210'),('whatsapp','+000'),('email','Name <one@example.com>'),
                             ('email','two@example.com,three@example.com'),('email','user@localhost')):
            with self.subTest(addr=addr),self.assertRaises(comm.CommunicationError):
                comm.normalize_sender(channel,addr)

    def test_duplicate_id_keeps_original_record(self):
        first=self.inbound()
        second=self.inbound(body='Modified body not allowed',sender='other@example.org')
        self.assertTrue(second['duplicate'])
        self.assertEqual(second['id'],first['id'])
        self.assertEqual(comm.get_message(self.conn,first['id'])['body'],'I have a quick question about your work.')
        self.assertEqual(comm.summary(self.conn)['inbox'],1)

    def test_spam_no_reply(self):
        comm.save_contact(self.conn,'email','hiring@company.example','spam')
        r=self.inbound()
        self.assertEqual(r['decision'],'NO_REPLY')
        with self.assertRaises(comm.CommunicationError):comm.draft_reply(self.conn,r['id'],'No')

    def test_authorization_requires_all_checkboxes(self):
        id=self.inbound()['id']
        comm.draft_reply(self.conn,id,'Thanks for reaching out.')
        for fields in ({'owner_approved':False,'recipient_checked':True,'text_checked':True},
                       {'owner_approved':True,'recipient_checked':False,'text_checked':True},
                       {'owner_approved':True,'recipient_checked':True,'text_checked':False}):
            with self.subTest(fields=fields),self.assertRaises(comm.CommunicationError):
                comm.authorize(self.conn,id,**fields)
        self.assertEqual(comm.authorize(self.conn,id,owner_approved=True,recipient_checked=True,text_checked=True)['state'],'APPROVED')
        self.assertEqual(comm.summary(self.conn)['sent_verified'],0)
        self.assertEqual(comm.summary(self.conn)['approved_unsent'],1)

    def test_edit_invalidates_prior_approval(self):
        id=self.inbound()['id']
        comm.draft_reply(self.conn,id,'Old reply')
        comm.authorize(self.conn,id,owner_approved=True,recipient_checked=True,text_checked=True)
        comm.draft_reply(self.conn,id,'Changed reply')
        self.assertEqual(comm.list_messages(self.conn)[0]['draft_state'],'DRAFT')
        self.assertEqual(comm.summary(self.conn)['approved_unsent'],0)

    def test_cancel_and_audit(self):
        id=self.inbound()['id']
        comm.draft_reply(self.conn,id,'A reply')
        comm.cancel(self.conn,id)
        self.assertEqual(comm.list_messages(self.conn)[0]['draft_state'],'CANCELLED')
        self.assertEqual([x['event'] for x in comm.history(self.conn,id)],['RECEIVED','DRAFT_SAVED','CANCELLED'])

    def test_long_or_malformed_input_rejected(self):
        for kw in ({'body':'x'*12001},{'subject':'z'*251},{'source_id':'s'*151},{'channel':'sms'}):
            with self.subTest(kw=list(kw)),self.assertRaises(comm.CommunicationError):self.inbound(**kw)
        self.assertEqual(comm.summary(self.conn)['inbox'],0)

    def test_no_external_provider_or_send_capability(self):
        self.assertFalse(comm.summary(self.conn)['external_sending_enabled'])
        self.assertFalse(hasattr(comm,'send_message'))
        self.assertEqual(comm.summary(self.conn)['sent_verified'],0)

class CommunicationsAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old={key:os.environ.get(key) for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=self.tmp.name
        os.environ['ALTRON_SETUP_TOKEN']='v19-setup-token-long-enough-123456'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as web
        self.app=importlib.reload(web)
        self.client=TestClient(self.app.app)

    def tearDown(self):
        self.client.close()
        for key,value in self.old.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value
        self.tmp.cleanup()

    def auth(self):
        self.assertEqual(self.client.post('/api/setup',json={'email':'owner@example.org',
              'password':'really-safe-password-12345','setup_token':os.environ['ALTRON_SETUP_TOKEN']}).status_code,200)
        result=self.client.post('/api/login',json={'email':'owner@example.org','password':'really-safe-password-12345'})
        self.assertEqual(result.status_code,200)
        return {'X-CSRF-Token':result.json()['csrf']}

    def test_no_auth_or_csrf(self):
        payload=dict(channel='email',source_id='mail-1',sender='hr@example.org',body='Interview tomorrow')
        self.assertEqual(self.client.get('/api/communications/messages').status_code,401)
        self.assertEqual(self.client.post('/api/communications/messages/import',json=payload).status_code,401)
        headers=self.auth()
        self.assertEqual(self.client.post('/api/communications/messages/import',json=payload).status_code,403)
        self.assertEqual(self.client.post('/api/communications/messages/import',headers=headers,json=payload).status_code,200)
        self.assertEqual(self.client.get('/api/communications/messages').json()['items'][0]['decision'],'APPROVAL_REQUIRED')

    def test_api_policy_draft_approval_and_cancel(self):
        headers=self.auth()
        self.assertEqual(self.client.post('/api/communications/contacts',headers=headers,json={
            'channel':'whatsapp','sender':'+919876543210','category':'friend','display_name':'My friend'}).status_code,200)
        r=self.client.post('/api/communications/messages/import',headers=headers,json={
            'channel':'whatsapp','source_id':'m1','sender':'+919876543210','body':'Please call tomorrow'}).json()
        self.assertEqual(r['decision'],'NOTIFY_ONLY')
        self.assertEqual(self.client.post(f"/api/communications/messages/{r['id']}/draft",headers=headers,
                                         json={'body':'auto reply'}).status_code,400)
        r=self.client.post('/api/communications/messages/import',headers=headers,json={
            'channel':'email','source_id':'e1','sender':'hr@example.org','body':'Can we schedule your interview?'}).json()
        self.assertEqual(r['decision'],'APPROVAL_REQUIRED')
        id=r['id']
        self.assertEqual(self.client.post(f'/api/communications/messages/{id}/draft',headers=headers,
                           json={'body':'Please share details'}).status_code,200)
        self.assertEqual(self.client.post(f'/api/communications/messages/{id}/authorize',headers=headers,
                           json={'owner_approved':True,'recipient_checked':True,'text_checked':True}).status_code,200)
        self.assertEqual(self.client.get('/api/communications/summary').json()['approved_unsent'],1)
        self.assertEqual(self.client.post(f'/api/communications/messages/{id}/cancel',headers=headers).status_code,200)
        self.assertEqual(self.client.get('/api/communications/summary').json()['sent_verified'],0)
        self.assertEqual(self.client.get(f'/api/communications/messages/{id}/history').status_code,200)
        self.assertEqual(self.client.get('/api/communications/messages/9999/history').status_code,404)

    def test_frontend_is_wired_and_no_send_button(self):
        self.auth()
        html=self.client.get('/').text
        javascript=self.client.get('/ui.js').text
        self.assertIn('data-view="communications"',html)
        self.assertIn('comm-message-list',html)
        self.assertIn('refreshCommunications()',javascript)
        self.assertIn('Save local reply draft',javascript)
        self.assertNotIn('/api/communications/send',javascript)

if __name__=='__main__':unittest.main()
