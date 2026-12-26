"""V25 external-link URL scheme defense in dashboard HTML rendering."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

JS=Path(__file__).parents[1]/'altron_web/static/ui.js'

class ExternalLinkTests(unittest.TestCase):
    def test_all_dynamic_external_href_paths_use_scheme_validation(self):
        source=JS.read_text(encoding='utf-8')
        self.assertNotIn('href="${escapeHtml(',source)
        for name in ('j.url','a.url','d.source_url','d.application_url','r.meeting_url'):
            self.assertIn('href="${safeExternalHref('+name+')}"',source)

    def test_rejects_javascript_data_and_credential_urls(self):
        node=shutil.which('node')
        if not node:self.skipTest('Node unavailable')
        source=JS.read_text(encoding='utf-8')
        block=source.split('function safeExternalHref(value) {',1)[1].split('let pendingMutations=0;',1)[0]
        code=("const escapeHtml=v=>String(v).replace(/[&<>\\\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"+
            'function safeExternalHref(value) {'+block+"\nconst values=['javascript:alert(1)','data:text/html,bad','http://insecure.example','https://u:pw@evil.example','https://safe.example/ok','https://safe.example/?q=\\\"'];\nconsole.log(JSON.stringify(values.map(safeExternalHref)));\n")
        result=subprocess.run([node,'-e',code],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        values=json.loads(result.stdout)
        self.assertEqual(values[:4],['#']*4)
        self.assertEqual(values[4],'https://safe.example/ok')
        self.assertIn('%22',values[5])
        self.assertNotIn('\"',values[5])

if __name__=='__main__':unittest.main()
