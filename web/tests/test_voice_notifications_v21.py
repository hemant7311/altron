"""V21 tests: local-only alert reconciliation and deterministic read-only commands."""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from altron_web import (voice_notifications as v, communications, interviews,
                        task_queue, job_preparation, verified_submission, trending)


class NotificationServiceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE approvals(id INTEGER PRIMARY KEY, kind TEXT,state TEXT)')
        communications.install(self.db)
        interviews.install(self.db)
        task_queue.install(self.db)
        job_preparation.install(self.db)
        verified_submission.install(self.db)
        trending.install(self.db)
        v.install(self.db)

    def tearDown(self):self.db.close()

    def test_01_empty_status_no_fabrication(self):
        self.assertEqual(v.sync(self.db)['unread'],0)
        result=v.interpret(self.db,'ALTRON status')
        self.assertEqual(result['intent'],'overview')
        self.assertFalse(result['external_action_performed'])
        self.assertIn('0 approvals',result['response'])

    def test_02_pending_approval_deduplicated_and_resolves(self):
        self.db.execute("INSERT INTO approvals VALUES(4,'Recruiter','PENDING')")
        self.assertEqual(v.sync(self.db)['unread'],1)
        self.assertEqual(v.sync(self.db)['unread'],1)
        notifications=v.list_notifications(self.db)
        self.assertEqual(len(notifications),1)
        self.assertEqual(notifications[0]['source_key'] if 'source_key' in notifications[0] else notifications[0]['category'],'approval')
        self.assertEqual(v.acknowledge(self.db,notifications[0]['id'])['state'],'READ')
        self.assertEqual(v.sync(self.db)['unread'],0)
        self.db.execute("UPDATE approvals SET state='APPROVED' WHERE id=4")
        v.sync(self.db)
        self.assertEqual(len(v.list_notifications(self.db)),0)

    def test_03_protected_contacts_alert_no_auto_reply(self):
        communications.save_contact(self.db,'email','friend@example.org','friend')
        message=communications.import_message(self.db,channel='email',source_id='x1',sender='friend@example.org',subject='Secret note',body='Private details about me')
        self.assertEqual(message['decision'],'NOTIFY_ONLY')
        summary=v.sync(self.db)
        self.assertEqual(summary['unread'],1)
        notification=v.list_notifications(self.db)[0]
        self.assertEqual(notification['severity'],'info')
        self.assertNotIn('Private details',str(notification))
        self.assertNotIn('friend@example.org',str(notification))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM communication_outbox').fetchone()[0],0)

    def test_04_recruiter_and_sensitive_priority(self):
        communications.import_message(self.db,channel='email',source_id='z1',sender='hr@firm.example',subject='Interview invitation',body='Please attend an interview')
        communications.import_message(self.db,channel='email',source_id='z2',sender='unknown@firm.example',subject='Password',body='Send your password')
        v.sync(self.db)
        a=v.list_notifications(self.db)
        self.assertEqual(len(a),2)
        self.assertEqual(a[0]['severity'],'urgent')
        self.assertEqual(a[1]['severity'],'important')
        self.assertEqual(v.summary(self.db)['urgent'],1)

    def test_05_reminder_reconciliation_and_cancel(self):
        start=(datetime.now(timezone.utc)+timedelta(days=3)).isoformat()
        self.db.execute("""INSERT INTO interview_requests
        (id,company,title,contact,start_at,end_at,time_zone,state,created_at,updated_at)
        VALUES(12,'Test Company','Interview','hr@example.org',?,?,'Asia/Kolkata','APPROVED',?,?)""",
        (start,start,start,start))
        self.db.execute("INSERT INTO interview_reminders(interview_id,offset_minutes,due_at,state) VALUES(12,60,?,'DUE')",(start,))
        v.sync(self.db)
        self.assertEqual(v.list_notifications(self.db)[0]['severity'],'urgent')
        self.db.execute("UPDATE interview_reminders SET state='ACKNOWLEDGED'")
        v.sync(self.db)
        self.assertEqual(v.summary(self.db)['unread'],0)
        self.assertEqual(len(v.list_notifications(self.db)),0)

    def test_06_failed_tasks_reported_without_execution(self):
        self.db.execute("INSERT INTO tasks(task_type,payload,state,priority,available_at,created_at,updated_at) VALUES('source_triage','{}','FAILED',0,?,?,?)",('2026-01-01',)*3)
        v.sync(self.db)
        self.assertEqual(v.list_notifications(self.db)[0]['category'],'task')
        self.db.execute("UPDATE tasks SET state='COMPLETED'")
        v.sync(self.db)
        self.assertEqual(v.summary(self.db)['unread'],0)

    def test_07_local_voice_domains(self):
        expectations={
          'आज के इंटरव्यू बताओ':'interviews',
          'मेरे व्हाट्सएप मैसेज बताओ':'communications',
          'job application status':'jobs',
          'कितने टास्क हैं':'tasks',
          'AI news research':'research',
          'approvals report':'approvals',
          'help':'help',
          'altron status':'overview'
        }
        for command,expected in expectations.items():
            with self.subTest(command=command):
                result=v.interpret(self.db,command)
                self.assertEqual(result['intent'],expected)
                self.assertFalse(result['executed'])
                if any('\u0900' <= c <= '\u097f' for c in command): self.assertTrue(any('\u0900' <= c <= '\u097f' for c in result['response']))

    def test_08_voice_prohibited_actions_fail_closed(self):
        for command in ('delete all jobs','send recruiter email','publish my reel','पासवर्ड बताओ','इंटरव्यू कैंसल करो'):
            with self.subTest(command=command):
                result=v.interpret(self.db,command)
                self.assertEqual(result['intent'],'restricted')
                self.assertFalse(result['external_action_performed'])
        self.assertEqual(v.interpret(self.db,'unrecognized phrase')['intent'],'unknown')

    def test_09_voice_invalid_inputs(self):
        for command in ('', 'x'*241,'status\x00'):
            with self.subTest(command=command),self.assertRaises(v.VoiceCommandError):
                v.interpret(self.db,command)
        with self.assertRaises(v.VoiceCommandError):v.interpret(self.db,'status',language='xx-XX')
        with self.assertRaises(v.VoiceCommandError):v.acknowledge(self.db,999)

    def test_10_notifications_bounded_without_content_exposure(self):
        for i in range(205):
            self.db.execute("INSERT INTO approvals VALUES(?, 'Other','PENDING')",(i+1,))
        v.sync(self.db)
        self.assertEqual(len(v.list_notifications(self.db)),200)
        self.assertEqual(v.summary(self.db)['unread'],205)

    def test_11_read_status_uses_real_db_counts(self):
        self.db.execute("INSERT INTO approvals VALUES(8,'Interview','PENDING')")
        self.assertIn('1 approvals',v.interpret(self.db,'ALTRON status')['response'])
        self.assertIn('0 provider-confirmed',v.interpret(self.db,'jobs')['response'])


class APITests(unittest.TestCase):
    def setUp(self):
        import importlib
        self.temp=tempfile.TemporaryDirectory()
        self.env={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=self.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v21-test-setup-token-of-sufficient-length'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        app_module=importlib.import_module('altron_web.app')
        self.app=importlib.reload(app_module)
        self.client=TestClient(self.app.app)
        self.client.post('/api/setup',json={'email':'admin@example.org','password':'secure long password 123','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        self.csrf=self.client.post('/api/login',json={'email':'admin@example.org','password':'secure long password 123'}).json()['csrf']

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()
        for k,v0 in self.env.items():
            if v0 is None:os.environ.pop(k,None)
            else:os.environ[k]=v0

    def test_12_auth_and_csrf_protection(self):
        unauth=TestClient(self.app.app)
        for url in ('/api/notifications','/api/voice/capabilities'):
            self.assertEqual(unauth.get(url).status_code,401)
        self.assertEqual(unauth.post('/api/voice/command',json={'command':'status'}).status_code,401)
        self.assertEqual(self.client.post('/api/notifications/sync').status_code,403)
        self.assertEqual(self.client.post('/api/voice/command',json={'command':'status'}).status_code,403)
        unauth.close()

    def test_13_notification_api_end_to_end(self):
        headers={'X-CSRF-Token':self.csrf}
        r=self.client.post('/api/approvals',headers=headers,json={'kind':'Other','description':'Please review request'})
        self.assertEqual(r.status_code,200)
        sync=self.client.post('/api/notifications/sync',headers=headers)
        self.assertFalse(sync.json()['external_action_performed'])
        content=self.client.get('/api/notifications').json()
        self.assertEqual(content['summary']['unread'],1)
        nid=content['items'][0]['id']
        self.assertEqual(self.client.post(f'/api/notifications/{nid}/acknowledge',headers=headers).status_code,200)
        self.assertEqual(self.client.get('/api/notifications').json()['summary']['unread'],0)
        caps=self.client.get('/api/voice/capabilities').json()
        self.assertFalse(caps['automatic_actions_enabled'])

    def test_14_command_api_no_external_action(self):
        headers={'X-CSRF-Token':self.csrf}
        for command in ('jobs status','मेरे इंटरव्यू बताओ','publish reel now'):
            r=self.client.post('/api/voice/command',headers=headers,json={'command':command,'language':'auto'})
            self.assertEqual(r.status_code,200)
            self.assertFalse(r.json()['external_action_performed'])
        bad=self.client.post('/api/voice/command',headers=headers,json={'command':'jobs','language':'broken'})
        self.assertEqual(bad.status_code,400)

    def test_15_frontend_controls_present(self):
        html=self.client.get('/').text
        js=self.client.get('/ui.js').text
        self.assertIn('id="voice-command-form"',html)
        self.assertIn('id="notification-list"',html)
        self.assertIn('browser',html)
        self.assertIn('SpeechRecognition',js)
        self.assertIn('escapeHtml(n.title)',js)
        self.assertIn('window.speechSynthesis',js)


if __name__=='__main__':unittest.main()
