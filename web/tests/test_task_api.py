import importlib
import os
import sys
import tempfile
import unittest
from fastapi.testclient import TestClient


class TaskAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        os.environ['ALTRON_DATA_DIR'] = cls.temp.name
        os.environ['ALTRON_SETUP_TOKEN'] = 'a-protected-token-with-enough-entropy-12345'
        os.environ['ALTRON_SECURE_COOKIES'] = '0'
        sys.modules.pop('altron_web.app', None)
        cls.module = importlib.import_module('altron_web.app')
        cls.client = TestClient(cls.module.app)
        cls.client.post('/api/setup', json={'email':'test@altron.example','password':'very strong passphrase 123','setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        cls.csrf = cls.client.post('/api/login',json={'email':'test@altron.example','password':'very strong passphrase 123'}).json()['csrf']

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.temp.cleanup()
        for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES'):
            os.environ.pop(key,None)

    def test_auth_csrf_and_allowlist(self):
        client = self.client
        self.assertEqual(client.post('/api/tasks',json={'task_type':'draft_review','payload':{'draft_id':1}}).status_code,403)
        response=client.post('/api/tasks',headers={'X-CSRF-Token':self.csrf},json={'task_type':'auto_apply','payload':{}})
        self.assertEqual(response.status_code,400)
        response=client.post('/api/tasks',headers={'X-CSRF-Token':self.csrf},json={'task_type':'draft_review','payload':{'draft_id':1}})
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.json()['external_action_performed'])
        self.assertEqual(client.get('/api/tasks').json()['items'][0]['state'],'PENDING')

    def test_worker_processes_local_record(self):
        with self.module.database() as connection:
            task_id = self.module.task_queue.process_one(connection)
        self.assertIsNotNone(task_id)
        result=self.client.get('/api/tasks').json()['items'][0]
        self.assertEqual(result['state'],'COMPLETED')
        self.assertIn('NEEDS_HUMAN_REVIEW', result['result'])
