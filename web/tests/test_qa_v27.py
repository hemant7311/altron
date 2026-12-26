"""V27 QA: static a11y, read-only status and private access controls."""
import json
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from altron_web import qa_v27


class V27UIAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir=Path(self.temp.name)
        original=Path(qa_v27.__file__).parent/'static'
        for name in ('index.html','ui.css','ui.js'):
            (self.dir/name).write_bytes((original/name).read_bytes())

    def test_current_static_dashboard_passes(self):
        report=qa_v27.inspect_ui()
        self.assertEqual(report['status'],'passed',report)
        self.assertEqual(report['module_count'],17)
        self.assertFalse(report['browser_visual_tested'])

    def test_duplicate_ids_detected(self):
        p=self.dir/'index.html'
        p.write_text(p.read_text()+'<div id="auth-form"></div>')
        self.assertIn('unique ids',qa_v27.inspect_ui(self.dir)['issues'])

    def test_missing_view_navigation_detected(self):
        p=self.dir/'index.html'
        p.write_text(p.read_text().replace('data-view="security"','data-view="unknown"'))
        self.assertIn('module navigation matches views',qa_v27.inspect_ui(self.dir)['issues'])

    def test_inline_handlers_detected(self):
        p=self.dir/'index.html'
        p.write_text(p.read_text()+'<button onclick="alert(1)">X</button>')
        self.assertIn('no inline script handlers',qa_v27.inspect_ui(self.dir)['issues'])

    def test_remote_assets_detected(self):
        p=self.dir/'index.html'
        p.write_text(p.read_text()+'<script src="https://fake.invalid/payload.js"></script>')
        self.assertIn('local assets only',qa_v27.inspect_ui(self.dir)['issues'])

    def test_wrapped_labels_are_valid(self):
        report=qa_v27.inspect_ui(self.dir)
        self.assertNotIn('id bound labels',report['issues'])
        self.assertEqual(report['status'],'passed')

    def test_unlabeled_form_control_detected(self):
        p=self.dir/'index.html'
        p.write_text(p.read_text()+'<input id="unlabeled-v27">')
        self.assertIn('id bound labels',qa_v27.inspect_ui(self.dir)['issues'])

    def test_missing_asset_fails_without_trace(self):
        (self.dir/'ui.js').unlink()
        r=qa_v27.inspect_ui(self.dir)
        self.assertEqual(r['status'],'failed')
        self.assertFalse(r['browser_visual_tested'])

    def test_env_credentials_never_returned(self):
        secret='v27-private-access-token-123456789'
        env={'ALTRON_FB_PAGE_ACCESS_TOKEN':secret,'ALTRON_FB_PAGE_ID':'987654'}
        r=qa_v27.inspect_runtime(env)
        self.assertEqual(r['provider_summary']['configured_unverified'],1)
        self.assertEqual(r['live_integrations_verified'],0)
        self.assertFalse(r['external_actions_performed'])
        self.assertNotIn(secret,json.dumps(r))

    def test_no_browser_qa_false_claim(self):
        r=qa_v27.inspect_runtime({})
        self.assertFalse(r['production_ready'])
        self.assertFalse(r['ui']['browser_visual_tested'])
        self.assertEqual(r['mode'],'READ_ONLY')


class V27ProtectedApiTests(unittest.TestCase):
    def test_private_endpoint_requires_login(self):
        from altron_web.app import app
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/qa/readiness').status_code,401)

    def test_endpoint_read_only_and_no_external_activity(self):
        import os, importlib, sys
        with tempfile.TemporaryDirectory() as private:
            prev={key:os.environ.get(key) for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
            try:
                os.environ.update(ALTRON_DATA_DIR=private,ALTRON_SETUP_TOKEN='v27-safe-setup-token-abcdefghijklmnopqrstuvwxyz123456',ALTRON_SECURE_COOKIES='0')
                # Isolate only module import, like the existing dashboard tests.
                sys.modules.pop('altron_web.app',None)
                module=importlib.import_module('altron_web.app')
                with TestClient(module.app) as client:
                    self.assertEqual(client.get('/api/qa/readiness').status_code,401)
                    res=client.post('/api/setup',json={
                        'email':'v27@example.org','password':'unique local password 123456',
                        'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
                    self.assertEqual(res.status_code,200,res.text)
                    login=client.post('/api/login',json={'email':'v27@example.org','password':'unique local password 123456'})
                    self.assertEqual(login.status_code,200,login.text)
                    report=client.get('/api/qa/readiness')
                    self.assertEqual(report.status_code,200,report.text)
                    self.assertEqual(report.json()['ui']['checks_total'],13)
                    self.assertFalse(report.json()['external_actions_performed'])
                    self.assertEqual(report.json()['live_integrations_verified'],0)
                    self.assertNotIn('unique local password',report.text)
                    self.assertNotIn(os.environ['ALTRON_SETUP_TOKEN'],report.text)
            finally:
                for key,val in prev.items():
                    if val is None:os.environ.pop(key,None)
                    else:os.environ[key]=val
                sys.modules.pop('altron_web.app',None)

    def test_static_dashboard_has_qa_panel_and_safe_rendering(self):
        root=Path(__file__).resolve().parents[1]
        html=(root/'altron_web/static/index.html').read_text()
        js=(root/'altron_web/static/ui.js').read_text()
        self.assertIn('qa-readiness-summary',html)
        self.assertIn('qa-readiness-details',html)
        self.assertIn("api('/api/qa/readiness')",js)
        self.assertIn("escapeHtml(name.replaceAll('_',' '))",js)

    def test_browser_script_uses_isolated_database(self):
        script=Path(__file__).resolve().parents[1]/'tools/browser_qa_v27.py'
        text=script.read_text()
        self.assertIn('TemporaryDirectory(',text)
        self.assertIn('ALTRON_DATA_DIR=data',text)
        self.assertIn('visual_test_executed',text)

if __name__=='__main__':unittest.main()
