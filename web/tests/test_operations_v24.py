"""V24 regression: production preflight, private monitoring and deployment safety."""
import importlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient
from altron_web import operations


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)
        self.path.chmod(0o700)
        self.env={'ALTRON_SECURE_COOKIES':'1','ALTRON_ORIGIN':'https://altron.example.org',
                  'ALTRON_DATA_DIR':str(self.path),'ALTRON_SETUP_TOKEN':'v24-ci-hardened-token-very-private-ABC123xyz-45689'}

    def test_valid_pre_setup_configuration(self):
        data=operations.inspect_configuration(self.env)
        self.assertTrue(data['ready'],data)
        self.assertNotIn(self.env['ALTRON_SETUP_TOKEN'],str(data))

    def test_rejects_insecure_origin_and_cookie(self):
        env={**self.env,'ALTRON_ORIGIN':'http://altron.example.org/path','ALTRON_SECURE_COOKIES':'0'}
        self.assertFalse(operations.inspect_configuration(env)['ready'])
        self.assertFalse(operations.origin_is_https('https://person:secret@altron.example.org'))
        self.assertFalse(operations.origin_is_https('https://altron.example.org@evil.example.net'))
        self.assertFalse(operations.origin_is_https('https://altron.example.org/path'))
        self.assertFalse(operations.origin_is_https('https://altron.example.org/'))
        self.assertFalse(operations.origin_is_https('https://altron.example.org:444'))
        self.assertTrue(operations.origin_is_https('https://altron.example.org'))

    def test_low_entropy_setup_token_rejected(self):
        env={**self.env,'ALTRON_SETUP_TOKEN':'a'*64}
        self.assertFalse(operations.inspect_configuration(env)['ready'])

    def test_short_bootstrap_secret_rejected_and_never_leaked(self):
        env={**self.env,'ALTRON_SETUP_TOKEN':'short-secret'}
        result=operations.inspect_configuration(env)
        self.assertFalse(result['ready'])
        self.assertNotIn('short-secret',str(result))

    def test_after_admin_setup_token_is_warning_only(self):
        path=self.path/'control_center.sqlite3'
        with sqlite3.connect(path) as conn:
            conn.execute('CREATE TABLE admin (id INTEGER PRIMARY KEY, email TEXT)')
            conn.execute('INSERT INTO admin VALUES(1,?)',('private@email.example',))
        env={**self.env,'ALTRON_SETUP_TOKEN':''}
        self.assertTrue(operations.inspect_configuration(env)['ready'])
        self.assertTrue(operations.inspect_configuration(self.env)['warnings'])
        self.assertNotIn('private@email.example',str(operations.inspect_configuration(self.env)))

    def test_example_placeholders_fail_strict_preflight(self):
        env={**self.env,'ALTRON_ORIGIN':'https://your-real-domain.example'}
        self.assertFalse(operations.inspect_configuration(env)['ready'])
        env={**self.env,'ALTRON_SETUP_TOKEN':'REPLACE_WITH_A_RANDOM_SECRET_AT_LEAST_32_CHARS'}
        self.assertFalse(operations.inspect_configuration(env)['ready'])

    def test_private_directory_is_required(self):
        if os.name!='posix': self.skipTest('Unix permissions only')
        self.path.chmod(0o755)
        self.assertFalse(operations.inspect_configuration(self.env)['ready'])
        self.path.chmod(0o700)

    def test_preflight_cli_denies_unsafe(self):
        env={**os.environ,**self.env,'ALTRON_SECURE_COOKIES':'0'}
        proc=subprocess.run([sys.executable,'-m','altron_web.preflight','--strict'],
                            cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
        self.assertEqual(proc.returncode,1,proc.stderr)
        self.assertNotIn(env['ALTRON_SETUP_TOKEN'],proc.stdout)

    def test_preflight_cli_accepts_safe_local_configuration(self):
        env={**os.environ,**self.env}
        proc=subprocess.run([sys.executable,'-m','altron_web.preflight','--strict'],
                            cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr+proc.stdout)


class HeartbeatTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        operations.install(self.db)
        self.moment=datetime(2026,12,21,8,30,tzinfo=timezone.utc)

    def test_worker_online_and_expired(self):
        operations.heartbeat(self.db,'a'*32,'STARTED',self.moment)
        self.assertTrue(operations.worker_status(self.db,self.moment)['online'])
        status=operations.worker_status(self.db,self.moment+timedelta(minutes=3))
        self.assertFalse(status['online'])
        self.assertEqual(status['active_workers'],0)

    def test_worker_stopped_and_prune(self):
        ident='b'*32
        operations.heartbeat(self.db,ident,'RUNNING',self.moment-timedelta(days=8))
        self.assertEqual(operations.prune(self.db,self.moment),1)
        operations.heartbeat(self.db,ident,'RUNNING',self.moment)
        operations.heartbeat(self.db,ident,'STOPPED',self.moment)
        self.assertFalse(operations.worker_status(self.db,self.moment)['online'])

    def test_malicious_ids_rejected(self):
        for ident in ("' OR 1=1 --",'', 'F'*32, 'c'*100):
            with self.assertRaises(ValueError):operations.heartbeat(self.db,ident)
        with self.assertRaises(ValueError):operations.heartbeat(self.db,'f'*32,'FAKE_SUCCESS')


class OperationsAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.original={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_ORIGIN')}
        os.environ['ALTRON_DATA_DIR']=cls.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v24-test-setup-token-1234567890-abcde'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        os.environ.pop('ALTRON_ORIGIN',None)
        sys.modules.pop('altron_web.app',None)
        cls.m=importlib.import_module('altron_web.app')
        cls.c=TestClient(cls.m.app)
        cls.c.post('/api/setup',json={'email':'admin@altron.example','password':'this is a strong password 345',
                    'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        login=cls.c.post('/api/login',json={'email':'admin@altron.example','password':'this is a strong password 345'})
        cls.csrf=login.json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        for key,v in cls.original.items():
            if v is None:os.environ.pop(key,None)
            else:os.environ[key]=v
        cls.temp.cleanup()

    def test_public_health_is_minimal(self):
        guest=TestClient(self.m.app)
        try:
            self.assertEqual(guest.get('/healthz').json(),{'status':'alive'})
            self.assertEqual(guest.get('/readyz').json(),{'status':'ready'})
            self.assertEqual(guest.get('/api/ops/status').status_code,401)
        finally:guest.close()

    def test_ops_status_authenticated_no_private_data(self):
        res=self.c.get('/api/ops/status')
        self.assertEqual(res.status_code,200)
        data=res.json()
        self.assertTrue(data['database_healthy'])
        self.assertFalse(data['external_platforms_verified'])
        self.assertFalse(data['worker']['online'])
        self.assertIn('PENDING',data['queued_tasks'])
        self.assertNotIn('password',str(data).lower())
        self.assertNotIn(os.environ['ALTRON_SETUP_TOKEN'],str(data))

    def test_ops_worker_heartbeat_and_request_id(self):
        with self.m.database() as db:
            operations.heartbeat(db,'9'*32)
        r=self.c.get('/api/ops/status')
        self.assertTrue(r.json()['worker']['online'])
        rid=r.headers.get('X-Request-ID')
        self.assertRegex(rid,r'^[0-9a-f]{16}$')
        self.assertNotEqual(rid,self.c.get('/api/ops/status',headers={'X-Request-ID':'attacker'}).headers['X-Request-ID'])

    def test_ops_ui_is_accessible_after_login(self):
        html=self.c.get('/').text
        js=self.c.get('/ui.js').text
        self.assertIn('id="ops-health-status"',html)
        self.assertIn('/api/ops/status',js)

    def test_readiness_fails_cleanly_when_db_unavailable(self):
        import unittest.mock as mock
        with mock.patch.object(self.m,'database',side_effect=sqlite3.OperationalError('unavailable')):
            result=self.c.get('/readyz')
        self.assertEqual(result.status_code,503)
        self.assertNotIn('unavailable',result.text)


class DeployStaticTests(unittest.TestCase):
    def test_loopback_bind_nonroot_and_no_secrets_in_container(self):
        root=Path(__file__).resolve().parents[1]
        compose=(root/'compose.yaml').read_text()
        dockerfile=(root/'Dockerfile').read_text()
        dockerignore=(root/'.dockerignore').read_text()
        self.assertIn('127.0.0.1:8765:8765',compose)
        self.assertIn('USER 10001:10001',dockerfile)
        self.assertIn('altron_private_data/',dockerignore)
        self.assertIn('.env.production',dockerignore)
        self.assertNotIn('PASSWORD=',compose)


if __name__=='__main__':unittest.main()
