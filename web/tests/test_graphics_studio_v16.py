"""V16 local PNG/MP4 rendering, workflow, auth and isolation tests."""
import importlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from altron_web import graphics_studio as studio


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='v16-studio-')
        root=Path(self.tmp.name)
        self.env={'ALTRON_DATA_DIR':str(root/'private')}
        self.dbpath=root/'jobs.sqlite'
        with self.db() as db:studio.install(db)

    def tearDown(self):self.tmp.cleanup()

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.dbpath)
        db.row_factory=sqlite3.Row
        try:yield db;db.commit()
        finally:db.close()

    def sample(self,kind='thumbnail'):
        return {'kind':kind,'title':'AI in Digital Marketing','subtitle':'Verified learning resources',
                'brand':'ALTRON','aspect':'16:9','palette':'midnight','rights_checked':True,
                'bullets':['Search','Planning','Content'] if kind=='infographic' else [],
                'slides':[{'title':'Discover AI','subtitle':'Understand real capabilities'},
                          {'title':'Build responsibly','subtitle':'Review before sharing'}] if kind=='animated_explainer' else [],
                'seconds_per_slide':1.0}

    def test_real_png_dimensions_and_integrity(self):
        from PIL import Image
        for aspect,wh in studio.SIZES.items():
            spec=self.sample();spec['aspect']=aspect
            with self.db() as db:job=studio.create(db,spec)
            self.assertEqual(studio.process_one(self.db,self.env),job['id'])
            with self.db() as db:
                result=studio.list_jobs(db)[0]
                self.assertEqual(result['state'],'RENDERED')
                target=studio.get_output(db,job['id'],self.env)
            with Image.open(target) as im:
                self.assertEqual(im.size,wh)
                self.assertEqual(im.format,'PNG')
                self.assertGreater(len(im.getcolors(maxcolors=10_000_000) or []),100)
            self.assertEqual(len(result['output_sha256']),64)

    def test_hindi_devanagari_design_renders(self):
        from PIL import Image
        spec=self.sample()
        spec.update(title='डिजिटल मार्केटिंग में एआई',subtitle='सही जानकारी और बेहतर कंटेंट',brand='ALTRON')
        with self.db() as db:item=studio.create(db,spec)
        self.assertEqual(studio.process_one(self.db,self.env),item['id'])
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        with Image.open(path) as im:self.assertEqual(im.size,(1280,720))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg absent')
    def test_vertical_animated_mp4(self):
        spec=self.sample('animated_explainer')
        spec.update(aspect='9:16',slides=[{'title':'Short reel','subtitle':'One clean motion scene'}])
        with self.db() as db:item=studio.create(db,spec)
        self.assertEqual(studio.process_one(self.db,self.env),item['id'])
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        result=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))
        stream=next(x for x in result['streams'] if x['codec_type']=='video')
        self.assertEqual((stream['width'],stream['height']),(540,960))

    def test_real_infographic_multiple_bullets(self):
        from PIL import Image
        s=self.sample('infographic')
        with self.db() as db:job=studio.create(db,s)
        studio.process_one(self.db,self.env)
        with self.db() as db:path=studio.get_output(db,job['id'],self.env)
        with Image.open(path) as im:self.assertEqual(im.size,(1280,720))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg absent')
    def test_real_animated_explainer_mp4(self):
        s=self.sample('animated_explainer')
        with self.db() as db:job=studio.create(db,s)
        self.assertEqual(studio.process_one(self.db,self.env),job['id'])
        with self.db() as db:
            result=studio.list_jobs(db)[0]
            self.assertEqual(result['state'],'RENDERED',result['error_code'])
            path=studio.get_output(db,job['id'],self.env)
        meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],timeout=15))
        self.assertTrue(1.8<=float(meta['format']['duration'])<=2.5)
        streams=[x for x in meta['streams'] if x['codec_type']=='video']
        self.assertEqual((streams[0]['width'],streams[0]['height']),(960,540))
        self.assertFalse(any(x['codec_type']=='audio' for x in meta['streams']))

    def test_rejects_unauthorized_content_and_untrusted_fields(self):
        s=self.sample()
        for replacement in [dict(rights_checked=False),dict(kind='3d_ai_model'),dict(palette='../../evil'),
                            dict(extra_field='bad'),dict(title=''),dict(title='bad\x00name'),dict(aspect='20:1')]:
            with self.subTest(replacement=replacement):
                with self.assertRaises(studio.StudioError):studio.validate({**s,**replacement})

    def test_validate_infographic_and_slide_fields(self):
        s=self.sample('infographic')
        for replacement in [dict(bullets=[]),dict(bullets=['x']*6),dict(bullets=['x\n>']),
                            dict(slides=[{'title':'Hi'}])]:
            with self.subTest(replacement=replacement):
                with self.assertRaises(studio.StudioError):studio.validate({**s,**replacement})
        s=self.sample('animated_explainer')
        for replacement in [dict(slides=[]),dict(slides=[{'title':'x','script':'bad'}]),
                            dict(slides=[{'title':'ok'}]*7),dict(seconds_per_slide=float('nan')),
                            dict(seconds_per_slide=16),dict(seconds_per_slide=0)]:
            with self.subTest(replacement=replacement):
                with self.assertRaises(studio.StudioError):studio.validate({**s,**replacement})

    def test_duplicate_job_reuses_existing_entry(self):
        with self.db() as db:
            a=studio.create(db,self.sample())
            b=studio.create(db,self.sample())
        self.assertFalse(a['duplicate'])
        self.assertTrue(b['duplicate'])
        self.assertEqual(a['id'],b['id'])

    def test_not_rendered_until_worker_runs(self):
        with self.db() as db:
            item=studio.create(db,self.sample())
            with self.assertRaises(studio.StudioError):studio.get_output(db,item['id'],self.env)
        self.assertFalse((Path(self.env['ALTRON_DATA_DIR'])/'graphics_studio').exists())

    def test_output_tampering_rejected(self):
        with self.db() as db:item=studio.create(db,self.sample())
        studio.process_one(self.db,self.env)
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        with path.open('ab') as fd:fd.write(b'poison')
        with self.db() as db:
            with self.assertRaisesRegex(studio.StudioError,'integrity'):studio.get_output(db,item['id'],self.env)

    def test_symlink_output_rejected(self):
        with self.db() as db:item=studio.create(db,self.sample())
        studio.process_one(self.db,self.env)
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        path.rename(path.with_suffix('.saved'))
        path.symlink_to(path.with_suffix('.saved'))
        with self.db() as db:
            with self.assertRaises(studio.StudioError):studio.get_output(db,item['id'],self.env)

    def test_no_auto_retry_on_worker_failure(self):
        with self.db() as db:job=studio.create(db,self.sample())
        with patch.object(studio,'render',side_effect=studio.StudioError('test')):
            studio.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(studio.list_jobs(db)[0]['state'],'FAILED')
        self.assertIsNone(studio.process_one(self.db,self.env))

    def test_interrupted_jobs_not_automatically_restarted(self):
        with self.db() as db:studio.create(db,self.sample())
        with self.db() as db:studio.claim(db)
        with self.db() as db:studio.recover_interrupted(db)
        with self.db() as db:self.assertEqual(studio.list_jobs(db)[0]['state'],'INTERRUPTED')
        self.assertIsNone(studio.process_one(self.db,self.env))

    def test_missing_ffmpeg_fails_closed(self):
        with self.db() as db:studio.create(db,self.sample('animated_explainer'))
        with patch.object(studio.shutil,'which',return_value=None):
            studio.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(studio.list_jobs(db)[0]['state'],'FAILED')

    def test_does_not_connect_to_network_or_publish(self):
        with self.db() as db:item=studio.create(db,self.sample())
        self.assertFalse(item['external_action'])
        import inspect
        code=inspect.getsource(studio)
        self.assertNotIn('requests.post(',code)
        self.assertNotIn('shell=True',code)


class StudioAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='v16-api-')
        self.old={key:os.environ.get(key) for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=self.tmp.name
        os.environ['ALTRON_SETUP_TOKEN']='v16-authorized-setup-token-123456789'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as mod
        self.web=importlib.reload(mod)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for key,val in self.old.items():
            if val is None:os.environ.pop(key,None)
            else:os.environ[key]=val
        self.tmp.cleanup()

    def auth(self):
        self.client.post('/api/setup',json={'email':'admin@example.com','password':'Local secure password 1234',
            'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        r=self.client.post('/api/login',json={'email':'admin@example.com','password':'Local secure password 1234'})
        return r.json()['csrf']

    def spec(self):
        return {'kind':'thumbnail','title':'My professional thumbnail','subtitle':'Made locally','brand':'ALTRON',
                'aspect':'16:9','palette':'ocean','rights_checked':True}

    def test_auth_and_csrf_required(self):
        self.assertEqual(self.client.get('/api/design/jobs').status_code,401)
        self.assertEqual(self.client.get('/api/design/capabilities').status_code,401)
        self.assertEqual(self.client.post('/api/design/jobs',json=self.spec()).status_code,401)
        csrf=self.auth()
        self.assertEqual(self.client.post('/api/design/jobs',json=self.spec()).status_code,403)
        self.assertEqual(self.client.post('/api/design/jobs',headers={'X-CSRF-Token':'fake'},json=self.spec()).status_code,403)
        data=self.client.post('/api/design/jobs',headers={'X-CSRF-Token':csrf},json=self.spec())
        self.assertEqual(data.status_code,200)
        job=data.json()['id']
        self.assertEqual(self.client.get('/api/design/jobs').json()['items'][0]['state'],'QUEUED')
        self.assertEqual(self.client.get(f'/api/design/jobs/{job}/output').status_code,404)
        self.assertTrue(self.client.get('/api/design/capabilities').json()['pillow_available'])
        self.assertEqual(self.client.post('/api/design/jobs',headers={'X-CSRF-Token':csrf},json={**self.spec(),'rights_checked':False}).status_code,400)

    def test_authenticated_private_png_preview(self):
        csrf=self.auth()
        resp=self.client.post('/api/design/jobs',headers={'X-CSRF-Token':csrf},json=self.spec())
        job=resp.json()['id']
        studio.process_one(self.web.database,{'ALTRON_DATA_DIR':self.tmp.name})
        outcome=self.client.get(f'/api/design/jobs/{job}/output')
        self.assertEqual(outcome.status_code,200)
        self.assertEqual(outcome.headers['content-type'],'image/png')
        self.assertGreater(len(outcome.content),100)
        self.client.post('/api/logout',headers={'X-CSRF-Token':csrf})
        self.assertEqual(self.client.get(f'/api/design/jobs/{job}/output').status_code,401)

    def test_ui_has_actual_design_studio_controls(self):
        self.auth()
        page=self.client.get('/').text
        for key in ['design-form','design-jobs-list','design-kind','design-slides-wrap','data-view="design"']:
            self.assertIn(key,page)
        self.assertIn('design',self.client.get('/ui.js').text)
