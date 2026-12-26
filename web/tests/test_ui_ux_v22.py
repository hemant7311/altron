"""V22 frontend structural/a11y/security contract tests, no live providers."""
import re
import shutil
import subprocess
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/'altron_web'/'static'

class Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements=[]
    def handle_starttag(self,tag,attrs):
        self.elements.append((tag,dict(attrs)))

class UIUXV22Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html=(ROOT/'index.html').read_text(encoding='utf-8')
        cls.css=(ROOT/'ui.css').read_text(encoding='utf-8')
        cls.js=(ROOT/'ui.js').read_text(encoding='utf-8')
        cls.parser=Markup();cls.parser.feed(cls.html)
        cls.attrs={attrs['id']:attrs for _,attrs in cls.parser.elements if 'id' in attrs}

    def test_navigation_exposes_every_existing_view_once(self):
        views=[a['id'] for _,a in self.parser.elements if 'view' in a.get('class','').split()]
        links=[a['data-view'] for tag,a in self.parser.elements if tag=='button' and 'nav-btn' in a.get('class','').split()]
        self.assertEqual(len(views),17)
        self.assertCountEqual(views,links)
        self.assertEqual(len(set(links)),len(links))

    def test_no_duplicate_ids(self):
        ids=[a['id'] for _,a in self.parser.elements if 'id' in a]
        self.assertEqual([key for key,count in Counter(ids).items() if count>1],[])

    def test_mobile_drawer_controls_aria(self):
        for name in ('app-sidebar','nav-open','nav-close','nav-backdrop','sidebar-nav','nav-search','nav-empty'):
            self.assertIn(name,self.attrs)
        self.assertEqual(self.attrs['nav-open']['aria-controls'],'app-sidebar')
        self.assertEqual(self.attrs['nav-open']['aria-expanded'],'false')
        self.assertIn('hidden',self.attrs['nav-backdrop'])
        for token in ("closeNav(true)","event.key==='Escape'", "event.key==='Tab'", "setAttribute('aria-expanded','true')"):
            self.assertIn(token,self.js)

    def test_skip_link_and_focus_support(self):
        self.assertIn('class="skip-link"',self.html)
        self.assertIn('href="#main-content"',self.html)
        self.assertEqual(self.attrs['main-content']['tabindex'],'-1')
        self.assertIn('focus-visible',self.css)
        self.assertIn('prefers-reduced-motion:reduce',self.css)

    def test_sidebar_search_avoids_html_injection(self):
        self.assertIn("button.textContent.toLocaleLowerCase().includes(q)",self.js)
        self.assertIn("filterNavigation('')",self.js)
        self.assertIn("event.key.toLowerCase()==='k'",self.js)
        self.assertNotIn('innerHTML=query',self.js)
        self.assertNotIn('eval(',self.js)

    def test_loading_state_and_accessible_errors(self):
        self.assertEqual(self.attrs['ui-progress']['aria-live'],'polite')
        self.assertEqual(self.attrs['alert']['aria-atomic'],'true')
        self.assertIn("panel.setAttribute('aria-busy','true')",self.js)
        self.assertIn("panel.removeAttribute('aria-busy')",self.js)
        self.assertIn('pendingMutations',self.js)
        self.assertIn("'Saving changes…'",self.js)

    def test_mobile_css_and_overflow(self):
        self.assertIn('@media(max-width:760px)',self.css)
        self.assertIn('.mobile-nav-open .sidebar',self.css)
        self.assertIn('overflow-y:auto',self.css)
        self.assertIn('max-width:100%',self.css)

    def test_existing_private_backend_and_modules_preserved(self):
        for name in ('Job Hunter','Content Studio','Dubbing Studio','Communications','Interviews','Notifications','Security'):
            self.assertIn(name,self.html)
        self.assertIn('X-CSRF-Token',self.js)
        self.assertIn("credentials:'same-origin'",self.js)
        self.assertIn("data-view=\"tasks\"",self.html)

    def test_js_syntax_node_when_available(self):
        node=shutil.which('node')
        if not node:self.skipTest('Node runtime unavailable')
        proc=subprocess.run([node,'--check',str(ROOT/'ui.js')],capture_output=True,text=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_no_remote_frontend_assets(self):
        self.assertEqual(re.findall(r'<script[^>]+src="https?://',self.html),[])
        self.assertEqual(re.findall(r'<link[^>]+href="https?://',self.html),[])

if __name__=='__main__':unittest.main()
