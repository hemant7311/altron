"""V12 real local FFmpeg renders and fail-closed media edit tests.

These tests create genuine tiny MP4s; no network, accounts, or external publishing.
"""
from __future__ import annotations
import importlib
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from altron_web import video_editor as v


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(__import__('shutil').which(x) for x in ('ffmpeg','ffprobe')):
            raise unittest.SkipTest('ffmpeg/ffprobe not installed')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v12-test-')
        root=Path(self.temp.name)
        self.media=root/'media';self.media.mkdir()
        self.private=root/'private';self.private.mkdir()
        self.env={'ALTRON_MEDIA_DIR':str(self.media),'ALTRON_DATA_DIR':str(self.private)}
        self.db_path=root/'jobs.db'
        for n,c in enumerate(['red','blue'],start=1):
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'color=c={c}:s=160x90:r=25:d=1',
                            '-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264',
                            '-pix_fmt','yuv420p','-c:a','aac','-shortest','-y',str(self.media/f'v{n}.mp4')],
                           capture_output=True,check=True,timeout=15)
        (self.media/'captions.srt').write_text('1\n00:00:00,000 --> 00:00:00,500\nHello ALTRON\n',encoding='utf-8')
        with self.db() as db:v.install(db)

    def tearDown(self):self.temp.cleanup()

    @contextmanager
    def db(self):
        c=sqlite3.connect(self.db_path,timeout=10)
        c.row_factory=sqlite3.Row
        try:yield c;c.commit()
        finally:c.close()

    def queue(self,**overrides):
        spec={'operation':'transcode','files':['v1.mp4'],'rights_checked':True}
        spec.update(overrides)
        with self.db() as db:return v.create(db,spec,self.env)

    def test_trim_produces_real_mp4_and_subtitle_track(self):
        job=self.queue(operation='trim',start=.2,end=.9,subtitle='captions.srt')
        self.assertEqual(v.process_one(self.db,self.env),job['id'])
        with self.db() as db:
            result=v.list_jobs(db)[0]
            self.assertEqual(result['state'],'RENDERED')
            output=v.get_output(db,job['id'],self.env)
        self.assertTrue(output.is_file())
        self.assertTrue(.45 <= result['result_duration'] <= 1.10)
        raw=subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',str(output)])
        self.assertIn(b'subtitle',raw)
        self.assertEqual(len(result['result_sha256']),64)

    def test_merge_preserves_actual_video_frames_and_mute(self):
        job=self.queue(operation='concat',files=['v1.mp4','v2.mp4'],mute=True)
        v.process_one(self.db,self.env)
        with self.db() as db:
            row=v.list_jobs(db)[0]
            self.assertEqual(row['state'],'RENDERED')
            self.assertTrue(1.7 <= row['result_duration'] <= 2.3)
            path=v.get_output(db,job['id'],self.env)
        raw=subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type','-of','json',str(path)])
        self.assertNotIn(b'"audio"',raw)
        self.assertTrue((self.media/'v1.mp4').exists())
        self.assertTrue((self.media/'v2.mp4').exists())

    def test_vertical_video_is_rendered_with_requested_dimensions(self):
        job=self.queue(operation='trim',start=0.0,end=0.5,aspect='9:16')
        self.assertEqual(v.process_one(self.db,self.env),job['id'])
        with self.db() as db:
            path=v.get_output(db,job['id'],self.env)
        raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
                                     '-show_entries','stream=width,height','-of','json',str(path)])
        self.assertIn(b'"width": 720',raw)
        self.assertIn(b'"height": 1280',raw)

    def test_transcode_audio_gain(self):
        self.queue(volume=1.25)
        v.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(v.list_jobs(db)[0]['state'],'RENDERED')

    def test_unverified_rights_denied(self):
        with self.assertRaisesRegex(v.EditorError,'permission'):
            self.queue(rights_checked=False)

    def test_symlink_path_rejected(self):
        (self.media/'linked.mp4').symlink_to(self.media/'v1.mp4')
        with self.assertRaisesRegex(v.EditorError,'Symlink'):
            self.queue(files=['linked.mp4'])

    def test_path_injection_and_url_rejected(self):
        for name in ('../v1.mp4','/tmp/v1.mp4','https://example.com/video.mp4','a;touch.mp4'):
            with self.subTest(name=name):
                with self.assertRaises(v.EditorError):self.queue(files=[name])

    def test_trim_times_and_nonfinite_values_rejected(self):
        for st,en in [(1,2),(0,0),(-1,.5),(.8,.7),(float('nan'),1)]:
            with self.subTest(start=st,end=en):
                with self.assertRaises(v.EditorError):self.queue(operation='trim',start=st,end=en)

    def test_prevents_audio_on_silent_source(self):
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                        'color=c=green:s=160x90:r=25:d=1','-c:v','libx264','-y',
                        str(self.media/'silent.mp4')],check=True,capture_output=True)
        with self.assertRaisesRegex(v.EditorError,'no audio'):
            self.queue(files=['silent.mp4'],volume=1.5)

    def test_does_not_run_unapproved_external_action(self):
        self.queue()
        with self.db() as db:self.assertEqual(v.list_jobs(db)[0]['state'],'QUEUED')
        self.assertFalse((self.private/'rendered_video').exists())

    def test_source_changed_after_queue_fails_closed(self):
        self.queue()
        # Replacing a video with same timeline duration must still fail digest check.
        (self.media/'v1.mp4').write_bytes((self.media/'v2.mp4').read_bytes())
        v.process_one(self.db,self.env)
        with self.db() as db:
            row=v.list_jobs(db)[0]
            self.assertEqual(row['state'],'FAILED')
            self.assertEqual(row['error_code'],'EditorError')

    def test_recover_interrupted_does_not_auto_retry(self):
        self.queue()
        with self.db() as db:v.claim(db)
        with self.db() as db:v.recover_interrupted(db)
        with self.db() as db:self.assertEqual(v.list_jobs(db)[0]['state'],'INTERRUPTED')
        self.assertIsNone(v.process_one(self.db,self.env))

    def test_no_download_and_output_access_needs_render(self):
        self.queue()
        with self.db() as db:
            with self.assertRaises(v.EditorError):v.get_output(db,1,self.env)

    def test_aspect_enums_and_subtitle_checks(self):
        for value in ('9:16','1:1','16:9','original'):
            spec=v.validate({'operation':'transcode','files':['v1.mp4'],'aspect':value,'rights_checked':True},self.env)
            self.assertEqual(spec['aspect'],value)
        with self.assertRaises(v.EditorError):self.queue(aspect='123:45')
        with self.assertRaises(v.EditorError):self.queue(subtitle='bad.srt')

    def test_duplicate_input_and_incompatible_types_rejected(self):
        with self.assertRaises(v.EditorError):self.queue(operation='concat',files=['v1.mp4','v1.mp4'])
        with self.assertRaises(v.EditorError):self.queue(operation='transcode',files=['v1.mp4','v2.mp4'])

    def test_no_automatic_retry_when_render_errors(self):
        self.queue()
        with patch.object(v,'render_one',side_effect=v.EditorError('simulated')):
            v.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(v.list_jobs(db)[0]['state'],'FAILED')
        self.assertIsNone(v.process_one(self.db,self.env))


class EditorAPITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v12-web-')
        self.old={k:os.environ.get(k) for k in ['ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_MEDIA_DIR']}
        os.environ['ALTRON_DATA_DIR']=self.temp.name
        os.environ['ALTRON_MEDIA_DIR']=self.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v12-private-test-setup-token-only'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as app_module
        self.web=importlib.reload(app_module)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for k,vv in self.old.items():
            if vv is None:os.environ.pop(k,None)
            else:os.environ[k]=vv
        self.temp.cleanup()

    def signin(self):
        credentials={'email':'owner@example.org','password':'test-very-secure-password-123'}
        r=self.client.post('/api/setup',json={**credentials,'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        self.assertEqual(r.status_code,200,r.text)
        r=self.client.post('/api/login',json=credentials)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['csrf']

    def test_private_api_blocks_anonymous_actions(self):
        self.assertEqual(self.client.get('/api/media-edits').status_code,401)
        self.assertEqual(self.client.post('/api/media-edits',json={'operation':'trim','files':['x.mp4']}).status_code,401)
        self.assertEqual(self.client.get('/api/media-edits/1/output').status_code,401)

    def test_authenticated_media_api_requires_csrf(self):
        csrf=self.signin()
        self.assertEqual(self.client.post('/api/media-edits',json={'operation':'trim','files':['x.mp4'],
                         'start':0,'end':1,'rights_checked':True}).status_code,403)
        r=self.client.post('/api/media-edits',json={'operation':'trim','files':['x.mp4'],
                           'start':0,'end':1,'rights_checked':True},headers={'X-CSRF-Token':csrf})
        self.assertEqual(r.status_code,400,r.text)
        self.assertEqual(self.client.get('/api/media-edits').status_code,200)
        self.assertEqual(self.client.get('/api/media-edits/1/output').status_code,404)

    def test_api_actual_local_render_and_authenticated_video_preview(self):
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                        'color=c=yellow:s=160x90:r=25:d=1','-c:v','libx264',
                        '-pix_fmt','yuv420p','-y',str(Path(self.temp.name)/'sample.mp4')],
                       capture_output=True,check=True,timeout=15)
        csrf=self.signin()
        queued=self.client.post('/api/media-edits',json={
            'operation':'trim','files':['sample.mp4'],'start':0.1,'end':0.8,
            'rights_checked':True},headers={'X-CSRF-Token':csrf})
        self.assertEqual(queued.status_code,200,queued.text)
        jobid=queued.json()['id']
        from altron_web import worker
        with patch.object(worker,'database',self.web.database):
            self.assertEqual(worker.run_one(),jobid)
        listresp=self.client.get('/api/media-edits')
        self.assertEqual(listresp.status_code,200)
        self.assertEqual(listresp.json()['items'][0]['state'],'RENDERED')
        video=self.client.get(f'/api/media-edits/{jobid}/output')
        self.assertEqual(video.status_code,200,video.text[:100] if video.status_code != 200 else '')
        self.assertIn('video/mp4',video.headers['content-type'])
        self.assertIn('no-store',video.headers.get('cache-control',''))
        self.assertTrue(len(video.content)>200)
        self.client.post('/api/logout',headers={'X-CSRF-Token':csrf})
        self.assertEqual(self.client.get(f'/api/media-edits/{jobid}/output').status_code,401)

    def test_dashboard_has_video_editor(self):
        page=self.client.get('/').text
        self.assertIn('id="media-edit-form"',page)
        self.assertIn('id="media-edits-list"',page)
        self.assertIn('data-view="editor"',page)

if __name__=='__main__':unittest.main()
