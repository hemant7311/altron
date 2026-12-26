"""V23 controls: durable auth limiting, lease fencing, online backup and API access."""
import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient

from altron_web import security_store, maintenance, task_queue


class DurableLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=sqlite3.connect(Path(self.tmp.name)/'rates.sqlite3')
        self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE sessions(token_hash TEXT, csrf TEXT, expires TEXT)')
        security_store.install(self.db)

    def tearDown(self):
        self.db.close()

    def test_persists_limit_across_connections(self):
        peer='203.0.113.14'
        for _ in range(5):
            security_store.failure(self.db, peer)
            self.db.commit()
        self.assertTrue(security_store.is_blocked(self.db,peer))
        second=sqlite3.connect(Path(self.tmp.name)/'rates.sqlite3')
        second.row_factory=sqlite3.Row
        try:
            self.assertTrue(security_store.is_blocked(second,peer))
        finally:
            second.close()
        self.assertFalse(security_store.is_blocked(self.db,'203.0.113.15'))
        self.assertFalse('203.0.113.14' in str(self.db.execute('SELECT client_key FROM auth_failures').fetchall()))

    def test_expiration_and_cleanup(self):
        before=datetime.now(timezone.utc)-timedelta(minutes=12)
        security_store.failure(self.db,'peer',before)
        self.db.commit()
        self.assertFalse(security_store.is_blocked(self.db,'peer'))
        security_store.cleanup(self.db)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM auth_failures').fetchone()[0],0)

    def test_success_clears_attempts(self):
        security_store.failure(self.db,'peer')
        security_store.success(self.db,'peer')
        self.assertFalse(security_store.is_blocked(self.db,'peer'))


class LeaseFencingTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        task_queue.install(self.db)
    def tearDown(self):
        self.db.close()

    def test_stale_worker_cannot_finalize_new_attempt(self):
        ident=task_queue.enqueue(self.db,'draft_review',{'draft_id':1})
        self.db.commit()
        first=task_queue.claim(self.db)
        self.db.commit()
        yesterday=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        self.db.execute('UPDATE tasks SET lease_until=? WHERE id=?',(yesterday,ident))
        self.db.commit()
        second=task_queue.claim(self.db)
        self.assertNotEqual(first['lease_token'],second['lease_token'])
        with self.assertRaises(ValueError):
            task_queue.finish(self.db,ident,result={'fake':'success'},lease_token=first['lease_token'])
        task_queue.finish(self.db,ident,result={'real':'local'},lease_token=second['lease_token'])
        row=self.db.execute('SELECT state,result FROM tasks WHERE id=?',(ident,)).fetchone()
        self.assertEqual(row['state'],'COMPLETED')
        self.assertIn('real',row['result'])

    def test_expired_lease_cannot_finalize_before_reclaim(self):
        ident=task_queue.enqueue(self.db,'draft_review',{'draft_id':3})
        self.db.commit()
        claim=task_queue.claim(self.db)
        self.db.execute('UPDATE tasks SET lease_until=? WHERE id=?',
                        ((datetime.now(timezone.utc)-timedelta(seconds=10)).isoformat(),ident))
        self.db.commit()
        with self.assertRaises(ValueError):
            task_queue.finish(self.db,ident,result={'unsafe':'late'},lease_token=claim['lease_token'])
        self.assertEqual(self.db.execute('SELECT state FROM tasks WHERE id=?',(ident,)).fetchone()[0],'RUNNING')

    def test_expired_attempt_limit_is_failed(self):
        ident=task_queue.enqueue(self.db,'source_triage',{'url':'https://example.com'})
        self.db.execute('UPDATE tasks SET max_attempts=1 WHERE id=?',(ident,))
        self.db.commit()
        claim=task_queue.claim(self.db)
        self.assertEqual(claim['attempt'],1)
        self.db.execute('UPDATE tasks SET lease_until=? WHERE id=?',
                        ((datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),ident))
        self.db.commit()
        self.assertIsNone(task_queue.claim(self.db))
        row=self.db.execute('SELECT state,error FROM tasks WHERE id=?',(ident,)).fetchone()
        self.assertEqual(row['state'],'FAILED')
        self.assertEqual(row['error'],'LEASE_RETRY_EXHAUSTED')

    def test_migrates_old_database(self):
        db=sqlite3.connect(':memory:')
        db.executescript('''CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_type TEXT NOT NULL,
            payload TEXT NOT NULL, state TEXT NOT NULL, priority INTEGER NOT NULL,
            attempt INTEGER NOT NULL, max_attempts INTEGER NOT NULL,
            available_at TEXT NOT NULL, lease_until TEXT,
            result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            unique_key TEXT UNIQUE
        );''')
        db.execute("INSERT INTO tasks(task_type,payload,state,priority,attempt,max_attempts,available_at,created_at,updated_at) VALUES('draft_review','{}','PENDING',0,0,3,'2026-01-01','2026-01-01','2026-01-01')")
        task_queue.install(db)
        self.assertIn('lease_token',{r[1] for r in db.execute('PRAGMA table_info(tasks)')})
        self.assertEqual(db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],1)
        db.close()


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.path=self.base/'control_center.sqlite3'
        with sqlite3.connect(self.path) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE private_info(value TEXT)')
            db.execute('INSERT INTO private_info VALUES(?)',('owner record',))

    def test_backup_is_consistent_private_and_non_destructive(self):
        saved=maintenance.backup_private_data(self.base)
        self.assertEqual(len(saved),1)
        out=saved[0]
        self.assertTrue(out.exists())
        self.assertEqual(out.stat().st_mode & 0o777,0o600)
        self.assertEqual(out.parent.stat().st_mode & 0o777,0o700)
        self.assertEqual(maintenance.check_database(out)['integrity'],'ok')
        with sqlite3.connect(out) as db:
            self.assertEqual(db.execute('SELECT value FROM private_info').fetchone()[0],'owner record')
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT INTO private_info VALUES(?)',('not in old backup',))
        with sqlite3.connect(out) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM private_info').fetchone()[0],1)

    def test_rejects_symlink_backup_dir(self):
        link=self.base/'symlink'
        try:
            link.symlink_to(self.base, target_is_directory=True)
        except (OSError,NotImplementedError):
            self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):
            maintenance.backup_database(self.path,link)


class SecurityFrontendTests(unittest.TestCase):
    def test_security_dashboard_controls_exist(self):
        base=Path(__file__).resolve().parents[1]/'altron_web'/'static'
        html=(base/'index.html').read_text(encoding='utf-8')
        js=(base/'ui.js').read_text(encoding='utf-8')
        self.assertIn('id="security-health-status"',html)
        self.assertIn('id="revoke-other-sessions"',html)
        self.assertIn("/api/security/health",js)
        self.assertIn("/api/security/revoke-other-sessions",js)


class SecurityAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.original={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=cls.tmp.name
        os.environ['ALTRON_SETUP_TOKEN']='v23-test-private-one-time-setup-token-abcdef'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        sys.modules.pop('altron_web.app',None)
        cls.m=importlib.import_module('altron_web.app')
        cls.owner=TestClient(cls.m.app)
        cls.owner.post('/api/setup',json={'email':'admin@altron.example','password':'not a trivial password 123',
                'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        cls.csrf=cls.owner.post('/api/login',json={'email':'admin@altron.example','password':'not a trivial password 123'}).json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.owner.close()
        for k,v in cls.original.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v
        cls.tmp.cleanup()

    def test_health_authenticated(self):
        unauth=TestClient(self.m.app)
        self.assertEqual(unauth.get('/api/security/health').status_code,401)
        data=self.owner.get('/api/security/health').json()
        self.assertEqual(data['database_integrity'],'ok')
        self.assertTrue(data['persistent_rate_limit'])
        self.assertGreaterEqual(data['active_sessions'],1)
        self.assertFalse(data['live_backups_scheduled'])

    def test_revoke_others_requires_csrf(self):
        other=TestClient(self.m.app)
        other.post('/api/login',json={'email':'admin@altron.example','password':'not a trivial password 123'})
        self.assertEqual(self.owner.post('/api/security/revoke-other-sessions').status_code,403)
        result=self.owner.post('/api/security/revoke-other-sessions',
                headers={'X-CSRF-Token':self.csrf}).json()
        self.assertGreaterEqual(result['revoked'],1)
        self.assertEqual(other.get('/api/me').status_code,401)
        self.assertEqual(self.owner.get('/api/me').status_code,200)
        other.close()

    def test_z_login_throttling_survives_new_client(self):
        bad={'email':'admin@altron.example','password':'wrong-password-123'}
        client=TestClient(self.m.app)
        try:
            for i in range(4):
                self.assertEqual(client.post('/api/login',json=bad).status_code,401)
            self.assertEqual(client.post('/api/login',json=bad).status_code,429)
            second=TestClient(self.m.app)
            self.assertEqual(second.post('/api/login',json={
                'email':'admin@altron.example','password':'not a trivial password 123'}).status_code,429)
            second.close()
        finally:
            client.close()


if __name__=='__main__':unittest.main()
