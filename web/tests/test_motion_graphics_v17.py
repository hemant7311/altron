"""V17: genuine frame motion, timeline, private API and fail-closed tests."""
import hashlib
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
from PIL import Image
from altron_web import graphics_studio as studio
from altron_web import motion_graphics as motion


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='altron-v17-')
        self.folder=Path(self.temp.name)
        self.environ={'ALTRON_DATA_DIR':str(self.folder/'private')}
        self.dbpath=self.folder/'db.sqlite'
        with self.db() as db:studio.install(db)

    def tearDown(self):self.temp.cleanup()

    @contextmanager
    def db(self):
        conn=sqlite3.connect(self.dbpath)
        conn.row_factory=sqlite3.Row
        try:yield conn;conn.commit()
        finally:conn.close()

    def spec(self, **updates):
        payload={'kind':'animated_explainer','title':'Motion Story','subtitle':'Animated typography',
                 'brand':'ALTRON','aspect':'16:9','palette':'midnight','bullets':[],
                 'slides':[{'title':'Introduction','subtitle':'One clear opening scene'},
                           {'title':'Strong follow-up','subtitle':'A meaningful transition'}],
                 'seconds_per_slide':1,'template':'cinematic','text_effect':'rise',
                 'camera_motion':'drift','transition':'crossfade','transition_duration':0.4,
                 'rights_checked':True}
        payload.update(updates)
        return payload

    def test_all_motion_options_are_allowed(self):
        for key,values in [('template',motion.TEMPLATES),('text_effect',motion.TEXT_EFFECTS),
                           ('camera_motion',motion.CAMERA_MOTIONS),('transition',motion.TRANSITIONS)]:
            for value in values:
                with self.subTest(key=key,value=value):
                    self.assertEqual(studio.validate(self.spec(**{key:value}))[key],value)

    def test_invalid_motion_options_rejected(self):
        inputs={'template':'../../etc','text_effect':'<script>','camera_motion':'shell',
                'transition':'movie', 'transition_duration':float('nan')}
        for field,value in inputs.items():
            with self.subTest(field=field),self.assertRaises(studio.StudioError):
                studio.validate(self.spec(**{field:value}))
        for value in (-.1,1.1,True,'0.4'):
            with self.subTest(duration=value),self.assertRaises(studio.StudioError):
                studio.validate(self.spec(transition_duration=value))

    def test_static_png_rejects_motion_fields(self):
        inp=self.spec(kind='thumbnail',slides=[],template='cinematic')
        with self.assertRaisesRegex(studio.StudioError,'Motion settings'):
            studio.validate(inp)

    def test_frame_budget_includes_nominal_duration(self):
        segment,overlap,starts,total=motion.build_timeline(3,1,15,.4,'crossfade')
        self.assertEqual(total,45)
        self.assertEqual(starts,[0,15,30])
        self.assertGreater(overlap,0)
        self.assertEqual(motion.build_timeline(3,1,15,.4,'cut')[1],0)
        self.assertEqual(motion.build_timeline(2,1,15,0,'wipe')[1],0)
        with self.assertRaises(ValueError):
            motion.build_timeline(6,20,15,.4,'crossfade')

    def test_transition_blending_is_real(self):
        a=Image.new('RGB',(128,72),(250,0,0))
        b=Image.new('RGB',(128,72),(0,0,250))
        blend=motion._transition(a,b,'crossfade',.5)
        self.assertEqual(blend.getpixel((64,36)),(125,0,125))
        wipe=motion._transition(a,b,'wipe',.5)
        self.assertEqual(wipe.getpixel((2,36)),(0,0,250))
        self.assertEqual(wipe.getpixel((126,36)),(250,0,0))
        slide=motion._transition(a,b,'slide',.5)
        self.assertEqual(slide.getpixel((2,36)),(250,0,0))
        self.assertEqual(slide.getpixel((126,36)),(0,0,250))

    def test_animated_typography_changes_pixels_in_text_region(self):
        plan=studio.validate(self.spec(text_effect='rise',camera_motion='none'))
        scene=motion.MotionScene({**plan,'palette_colors':studio.PALETTES[plan['palette']]},
                                   plan['slides'][0],0,2,(960,540))
        start=scene.frame(0,15,15).crop((40,140,550,450))
        later=scene.frame(10,15,15).crop((40,140,550,450))
        self.assertNotEqual(hashlib.sha256(start.tobytes()).hexdigest(),
                            hashlib.sha256(later.tobytes()).hexdigest())

    def test_long_unspaced_title_does_not_overflow_layout(self):
        plan=studio.validate(self.spec(slides=[{'title':'Z'*110,'subtitle':'Readable layout'}]))
        scene=motion.MotionScene({**plan,'palette_colors':studio.PALETTES[plan['palette']]},
                                   plan['slides'][0],0,1,(960,540))
        image=scene.frame(12,15,15)
        self.assertEqual(image.size,(960,540))
        self.assertTrue(scene.title_layer.getbbox())

    def test_typewriter_reveals_more_characters(self):
        plan=studio.validate(self.spec(text_effect='typewriter',camera_motion='none'))
        scene=motion.MotionScene({**plan,'palette_colors':studio.PALETTES[plan['palette']]},
                                   plan['slides'][0],0,2,(960,540))
        first=scene.frame(1,15,15)
        last=scene.frame(12,15,15)
        self.assertNotEqual(first.tobytes(),last.tobytes())

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg missing')
    def test_real_render_mp4_duration_and_integrity(self):
        with self.db() as db:created=studio.create(db,self.spec())
        self.assertEqual(studio.process_one(self.db,self.environ),created['id'])
        with self.db() as db:
            result=studio.list_jobs(db)[0]
            self.assertEqual(result['state'],'RENDERED',result['error_code'])
            output=studio.get_output(db,created['id'],self.environ)
        data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(output)],timeout=12))
        self.assertEqual((data['streams'][0]['width'],data['streams'][0]['height']),(960,540))
        self.assertAlmostEqual(float(data['format']['duration']),2.0,delta=.2)
        self.assertEqual(output.suffix,'.mp4')
        self.assertFalse(any(x.get('codec_type')=='audio' for x in data['streams']))

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg missing')
    def test_real_vertical_kinetic_slide_motion(self):
        with self.db() as db:
            item=studio.create(db,self.spec(aspect='9:16',template='kinetic',transition='slide',text_effect='slide'))
        studio.process_one(self.db,self.environ)
        with self.db() as db:path=studio.get_output(db,item['id'],self.environ)
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))
        self.assertEqual((probe['streams'][0]['width'],probe['streams'][0]['height']),(540,960))

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg missing')
    def test_real_wipe_and_typewriter(self):
        with self.db() as db:
            item=studio.create(db,self.spec(transition='wipe',text_effect='typewriter',template='minimal'))
        self.assertEqual(studio.process_one(self.db,self.environ),item['id'])
        with self.db() as db:path=studio.get_output(db,item['id'],self.environ)
        self.assertGreater(path.stat().st_size,1500)

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg missing')
    def test_real_hindi_square_animation(self):
        inp=self.spec(aspect='1:1',template='minimal',camera_motion='none',
                      slides=[{'title':'डिजिटल मार्केटिंग','subtitle':'एआई से बेहतर रचनात्मक कार्य'}])
        with self.db() as db:item=studio.create(db,inp)
        studio.process_one(self.db,self.environ)
        with self.db() as db:path=studio.get_output(db,item['id'],self.environ)
        stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams'][0]
        self.assertEqual((stream['width'],stream['height']),(720,720))

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg missing')
    def test_real_clean_cut_preserves_nominal_duration(self):
        with self.db() as db:item=studio.create(db,self.spec(transition='cut',transition_duration=0))
        studio.process_one(self.db,self.environ)
        with self.db() as db:path=studio.get_output(db,item['id'],self.environ)
        duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration',
                      '-of','default=noprint_wrappers=1:nokey=1',str(path)],text=True).strip())
        self.assertAlmostEqual(duration,2.0,delta=.2)

    def test_duplicate_uses_full_motion_spec(self):
        with self.db() as db:
            a=studio.create(db,self.spec())
            b=studio.create(db,self.spec())
            c=studio.create(db,self.spec(template='minimal'))
        self.assertEqual(a['id'],b['id'])
        self.assertNotEqual(a['id'],c['id'])

    def test_missing_encoder_fails_closed(self):
        with self.db() as db:item=studio.create(db,self.spec())
        with patch.object(motion.shutil,'which',return_value=None):
            studio.process_one(self.db,self.environ)
        with self.db() as db:
            self.assertEqual(studio.list_jobs(db)[0]['state'],'FAILED')
            with self.assertRaises(studio.StudioError):studio.get_output(db,item['id'],self.environ)

    def test_no_remote_calls_in_motion_source(self):
        import inspect
        text=inspect.getsource(motion)
        self.assertNotIn('shell=True',text)
        self.assertNotIn('requests.post',text)
        self.assertNotIn('httpx.',text)
        self.assertNotIn('eval(',text)


class MotionAPITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='altron-v17-api-')
        self.old={x:os.environ.get(x) for x in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=self.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v17-authenticated-set-up-token-1234'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as mod
        self.web=importlib.reload(mod)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for key,value in self.old.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value
        self.temp.cleanup()

    def auth(self):
        self.client.post('/api/setup',json={'email':'owner@example.com','password':'Strong local password 7891',
                                           'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        response=self.client.post('/api/login',json={'email':'owner@example.com','password':'Strong local password 7891'})
        return response.json()['csrf']

    def spec(self):
        return {'kind':'animated_explainer','title':'AI','subtitle':'AI Story','brand':'ALTRON',
                'aspect':'16:9','palette':'violet','seconds_per_slide':1,
                'slides':[{'title':'AI workflow','subtitle':'Plan carefully'}],
                'template':'kinetic','text_effect':'typewriter','camera_motion':'push','transition':'wipe',
                'transition_duration':0.4,'rights_checked':True}

    def test_design_private_and_csrf(self):
        self.assertEqual(self.client.get('/api/design/capabilities').status_code,401)
        self.assertEqual(self.client.post('/api/design/jobs',json=self.spec()).status_code,401)
        token=self.auth()
        self.assertEqual(self.client.post('/api/design/jobs',json=self.spec()).status_code,403)
        result=self.client.post('/api/design/jobs',json=self.spec(),headers={'X-CSRF-Token':token})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['state'],'QUEUED')
        caps=self.client.get('/api/design/capabilities').json()
        self.assertIn('kinetic',caps['motion_templates'])
        self.assertIn('wipe',caps['transitions'])

    def test_dashboard_has_all_v17_controls(self):
        self.auth()
        page=self.client.get('/').text
        for key in ['design-template','design-storyboard','transition_duration','text_effect','camera_motion','V17']:
            self.assertIn(key,page)
        javascript=self.client.get('/ui.js').text
        self.assertIn('updateDesignStoryboard',javascript)

    def test_api_rejects_unknown_motion_and_limits(self):
        token=self.auth()
        for invalid in ({'template':'unknown'},{'transition_duration':1.2},
                        {'rights_checked':False},{'text_effect':'<img src=x>'}):
            response=self.client.post('/api/design/jobs',json={**self.spec(),**invalid},headers={'X-CSRF-Token':token})
            self.assertIn(response.status_code,(400,422),response.text)
