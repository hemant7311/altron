"""Run real local HTTP server, no external provider connections or mail sends."""
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPCookieProcessor, Request


class RealLocalHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        root=Path(cls.temp.name)
        (root/'private').mkdir(mode=0o700)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        cls.base=f'http://127.0.0.1:{port}'
        cls.setup_token='v25-private-test-token-1234567890-abcde'
        env={**os.environ,'ALTRON_DATA_DIR':str(root/'private'),
             'ALTRON_SETUP_TOKEN':cls.setup_token,'ALTRON_SECURE_COOKIES':'0',
             'ALTRON_ORIGIN':cls.base,'ALTRON_WORKER_ENABLED':'0'}
        cls.proc=subprocess.Popen([sys.executable,'-m','uvicorn','altron_web.app:app',
                                  '--host','127.0.0.1','--port',str(port),'--log-level','warning'],
                                 cwd=Path(__file__).resolve().parents[1],env=env,
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        cls.jar=http.cookiejar.CookieJar()
        cls.client=build_opener(HTTPCookieProcessor(cls.jar))
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            if cls.proc.poll() is not None:break
            try:
                with cls.client.open(cls.base+'/healthz',timeout=.5) as response:
                    if response.status==200:return
            except (URLError,OSError):time.sleep(.15)
        cls.tearDownClass()
        raise RuntimeError('Local HTTP server failed to start')

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls,'proc') and cls.proc.poll() is None:
            cls.proc.terminate()
            try:cls.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                cls.proc.kill();cls.proc.wait()
        if hasattr(cls,'temp'):cls.temp.cleanup()

    @classmethod
    def req(cls,path,body=None,csrf=None,origin=None):
        headers={'Accept':'application/json'}
        if body is not None:headers['Content-Type']='application/json'
        if csrf:headers['X-CSRF-Token']=csrf
        if origin:headers['Origin']=origin
        payload=None if body is None else json.dumps(body).encode()
        request=Request(cls.base+path,data=payload,headers=headers)
        try:
            with cls.client.open(request,timeout=8) as reply:
                return reply.status,json.load(reply)
        except HTTPError as err:
            return err.code,json.load(err)

    def test_local_protected_full_admin_lifecycle(self):
        self.assertEqual(self.req('/healthz')[0],200)
        self.assertEqual(self.req('/readyz')[0],200)
        self.assertEqual(self.req('/api/me')[0],401)
        status,_=self.req('/api/setup',{'email':'owner@example.test','password':'newStrong-V25-TestPassword!',
                                         'setup_token':'incorrect-token'})
        self.assertEqual(status,403)
        status,_=self.req('/api/setup',{'email':'owner@example.test','password':'newStrong-V25-TestPassword!',
                                         'setup_token':self.setup_token})
        self.assertEqual(status,200)
        status,body=self.req('/api/login',{'email':'owner@example.test','password':'newStrong-V25-TestPassword!'})
        self.assertEqual(status,200,body)
        csrf=body['csrf']
        self.assertEqual(self.req('/api/me')[0],200)
        self.assertEqual(self.req('/api/security/health')[0],200)
        self.assertEqual(self.req('/api/ops/status')[0],200)
        self.assertEqual(self.req('/api/logout',{},origin='https://evil.example',csrf=csrf)[0],403)
        self.assertEqual(self.req('/api/logout',{},origin=self.base,csrf='bad')[0],403)
        self.assertEqual(self.req('/api/logout',{},origin=self.base,csrf=csrf)[0],200)
        self.assertEqual(self.req('/api/me')[0],401)

if __name__=='__main__':unittest.main()
