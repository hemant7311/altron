"""V26 isolated original checkout and live provider readiness tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from altron_web import staging_integration as si, integration_readiness as ir


class V26StagingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.original=self.root/'original';self.original.mkdir()
        for relative in si.integration_audit.LEGACY_REQUIRED:
            file=self.original/relative
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text('# legacy '+relative+'\n')
        self.original.joinpath('.env').write_text('SECRET=DONOTCOPY')
        self.original.joinpath('user_profile.json').write_text('{"secret":"DONOTCOPY"}')
        self.web=Path(__file__).resolve().parents[1]

    def test_isolated_staging_preserves_original_and_excludes_data(self):
        before={str(p.relative_to(self.original)):p.read_bytes() for p in self.original.rglob('*') if p.is_file()}
        out=self.root/'stage'
        report=si.stage(self.original,out,self.web)
        after={str(p.relative_to(self.original)):p.read_bytes() for p in self.original.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        self.assertTrue((out/'legacy/social_connectors/youtube_connector.py').exists())
        self.assertTrue((out/'web/altron_web/app.py').exists())
        self.assertFalse((out/'legacy/.env').exists())
        self.assertFalse((out/'legacy/user_profile.json').exists())
        self.assertFalse(report['production_ready'])
        self.assertFalse(report['legacy_job_auto_apply_safe_to_run'])
        entry=next(x for x in report['files'] if x['path']=='legacy/agent_core.py')
        self.assertEqual(entry['sha256'],si.digest((out/entry['path']).read_bytes()))

    def test_does_not_overwrite_existing_stage(self):
        output=self.root/'stage';output.mkdir()
        (output/'keep').write_text('untouched')
        with self.assertRaises(ValueError):si.stage(self.original,output,self.web)
        self.assertEqual((output/'keep').read_text(),'untouched')

    def test_does_not_stage_inside_original(self):
        with self.assertRaises(ValueError):si.stage(self.original,self.original/'stage',self.web)

    def test_missing_legacy_source_aborts_cleanly(self):
        (self.original/'agent_core.py').unlink()
        with self.assertRaises(ValueError):si.stage(self.original,self.root/'stage',self.web)
        self.assertFalse((self.root/'stage').exists())

    def test_symlink_source_aborts(self):
        file=self.original/'agent_core.py';file.unlink()
        try:file.symlink_to(self.original/'main.py')
        except (OSError,NotImplementedError):self.skipTest('symlink unsupported')
        with self.assertRaises(ValueError):si.stage(self.original,self.root/'stage',self.web)

    def test_detects_hardcoded_key_without_exposing_value(self):
        (self.original/'config.py').write_text('GOOGLE_API_KEY = "sk-super-secret-value-1234567"\n')
        with self.assertRaisesRegex(ValueError,'Possible hardcoded credential') as error:
            si.stage(self.original,self.root/'stage',self.web)
        self.assertNotIn('sk-super-secret',str(error.exception))

    def test_cli_success_reports_only_nonsecret_metadata(self):
        result=subprocess.run([sys.executable,'-m','altron_web.staging_integration',
            '--original',str(self.original),'--output',str(self.root/'stage')],
            cwd=self.web, capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(json.loads(result.stdout)['original_unchanged'])
        self.assertNotIn('DONOTCOPY',result.stdout)


class V26ProviderReadinessTests(unittest.TestCase):
    def test_missing_config_never_verified(self):
        r=ir.inspect({})
        self.assertEqual(r['verified_provider_count'],0)
        self.assertEqual(r['providers']['facebook_page']['status'],'not_configured')
        self.assertFalse(r['live_actions_executed'])

    def test_configured_token_not_leaked_and_still_unverified(self):
        secret='secret-access-token-23456789'
        r=ir.inspect({'ALTRON_FB_PAGE_ID':'123456', 'ALTRON_FB_PAGE_ACCESS_TOKEN':secret})
        self.assertEqual(r['providers']['facebook_page']['status'],'configured_unverified')
        self.assertNotIn(secret,json.dumps(r))
        self.assertEqual(r['verified_provider_count'],0)

    def test_placeholder_never_configured(self):
        r=ir.inspect({'ALTRON_YOUTUBE_ACCESS_TOKEN':'replace_me'})
        self.assertEqual(r['providers']['youtube_private_upload']['status'],'not_configured')

    def test_unsupported_platforms_not_claimed_working(self):
        r=ir.inspect({})
        for name in ir.MANUAL:self.assertEqual(r['providers'][name]['status'],'manual_only')
        for name in ir.NOT_IMPLEMENTED:self.assertEqual(r['providers'][name]['status'],'not_implemented')

if __name__=='__main__':unittest.main()

# Regression: provider readiness endpoint must never expose token values.
class V26IntegrationApiTests(unittest.TestCase):
    def test_private_readiness_endpoint_requires_auth(self):
        from fastapi.testclient import TestClient
        from altron_web.app import app
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/integrations/readiness').status_code,401)

    def test_frontend_has_readiness_panel_and_safe_rendering(self):
        root=Path(__file__).resolve().parents[1]
        html=(root/'altron_web/static/index.html').read_text()
        js=(root/'altron_web/static/ui.js').read_text()
        self.assertIn('integration-readiness-list',html)
        self.assertIn("api('/api/integrations/readiness')",js)
        self.assertIn('escapeHtml(info.status)',js)
