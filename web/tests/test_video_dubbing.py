"""V13: real offline eSpeak + FFmpeg dubbing and protected HTTP workflow tests."""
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
from altron_web import video_dubbing as d


class DubbingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and
                (shutil.which('espeak') or shutil.which('espeak-ng'))):
            raise unittest.SkipTest('Real offline dubbing binaries are missing')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v13-test-')
        root=Path(self.temp.name)
        self.media=root/'media';self.media.mkdir()
        self.private=root/'private';self.private.mkdir()
        self.env={'ALTRON_MEDIA_DIR':str(self.media),'ALTRON_DATA_DIR':str(self.private)}
        self.dbfile=root/'dub.sqlite'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=purple:s=160x90:r=25:d=2',
                        '-f','lavfi','-i','sine=frequency=440:duration=2',
                        '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',
                        '-y',str(self.media/'video.mp4')],capture_output=True,check=True,timeout=15)
        (self.media/'translation.srt').write_text('1\n00:00:00,100 --> 00:00:01,200\nनमस्ते दुनिया\n',encoding='utf-8')
        with self.db() as db:d.install(db)

    def tearDown(self): self.temp.cleanup()

    @contextmanager
    def db(self):
        c=sqlite3.connect(self.dbfile,timeout=10)
        c.row_factory=sqlite3.Row
        try: yield c; c.commit()
        finally:c.close()

    def spec(self,**overrides):
        result={'video_file':'video.mp4','subtitles_file':'translation.srt',
                'language':'hi','original_audio_gain':0.0,'rights_checked':True}
        result.update(overrides)
        return result

    def queue(self,**overrides):
        with self.db() as db:return d.create(db,self.spec(**overrides),self.env)

    def test_real_hindi_dubbing_video_and_private_subtitle_track(self):
        job=self.queue()
        self.assertEqual(d.process_one(self.db,self.env),job['id'])
        with self.db() as db:
            state=d.list_jobs(db)[0]
            self.assertEqual(state['state'],'RENDERED')
            video=d.get_output(db,job['id'],self.env)
        self.assertTrue(video.is_file())
        self.assertEqual(len(state['result_sha256']),64)
        self.assertAlmostEqual(state['result_duration'],2,delta=.2)
        stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                        'stream=codec_type','-of','json',str(video)]))
        self.assertEqual(set(s['codec_type'] for s in stream['streams']),{'video','audio','subtitle'})
        # Check real spoken audio energy in 0.1s-1.2s, not merely an empty audio stream.
        decoded=subprocess.check_output(['ffmpeg','-v','error','-ss','0.3','-t','0.4',
                      '-i',str(video),'-vn','-f','s16le','-ac','1','-ar','16000','-'])
        self.assertTrue(any(value != 0 for value in decoded))
        self.assertTrue((self.media/'video.mp4').is_file())

    def test_original_audio_mixing_and_english_voice(self):
        (self.media/'english.srt').write_text('1\n00:00:00,200 --> 00:00:01,500\nHello again!\n',encoding='utf-8')
        self.queue(subtitles_file='english.srt',language='en',original_audio_gain=0.2)
        d.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(d.list_jobs(db)[0]['state'],'RENDERED')

    def test_rights_required(self):
        with self.assertRaisesRegex(d.DubbingError,'permission'):
            self.queue(rights_checked=False)

    def test_no_url_path_traversal_or_symlink(self):
        (self.media/'bad.mp4').symlink_to(self.media/'video.mp4')
        for value in ('../video.mp4','/etc/passwd','https://example.com/a.mp4','bad.mp4'):
            with self.subTest(value=value):
                with self.assertRaises((d.DubbingError,ValueError)):
                    self.queue(video_file=value)

    def test_no_duplicated_active_dub(self):
        self.queue()
        with self.assertRaisesRegex(d.DubbingError,'Duplicate'):
            self.queue()

    def test_duplicate_allowed_after_failure(self):
        self.queue()
        with self.db() as db:db.execute("UPDATE dubbing_jobs SET state='FAILED'")
        self.assertEqual(self.queue()['id'],2)

    def test_changed_translation_fails_closed(self):
        self.queue()
        (self.media/'translation.srt').write_text('1\n00:00:00,100 --> 00:00:01,200\nDifferent content\n')
        d.process_one(self.db,self.env)
        with self.db() as db:
            row=d.list_jobs(db)[0]
        self.assertEqual(row['state'],'FAILED')
        self.assertEqual(row['error_code'],'DubbingError')

    def test_changed_source_fails_closed(self):
        self.queue()
        (self.media/'video.mp4').write_bytes((self.media/'video.mp4').read_bytes()+b'change')
        d.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(d.list_jobs(db)[0]['state'],'FAILED')

    def test_worker_interruption_never_retries_automatically(self):
        self.queue()
        with self.db() as db:d.claim(db)
        with self.db() as db:d.recover_interrupted(db)
        with self.db() as db:self.assertEqual(d.list_jobs(db)[0]['state'],'INTERRUPTED')
        self.assertIsNone(d.process_one(self.db,self.env))

    def test_reject_overlapping_cues(self):
        srt='1\n00:00:00,100 --> 00:00:01,000\nHello\n\n2\n00:00:00,900 --> 00:00:01,500\nWorld\n'
        with self.assertRaisesRegex(d.DubbingError,'Overlapping'):
            d.parse_srt(srt,2)

    def test_reject_outside_duration(self):
        with self.assertRaisesRegex(d.DubbingError,'duration'):
            d.parse_srt('1\n00:00:00,100 --> 00:00:03,000\nHi\n',2)

    def test_reject_bad_srt_and_invalid_values(self):
        for val in ('', 'hello','1\n00:90:00,000 --> 00:91:01,000\nHi\n','1\n00:00:00,000 --> 00:00:00,000\nHi\n'):
            with self.subTest(value=val):
                with self.assertRaises(d.DubbingError):d.parse_srt(val,2)
        for spec in [self.spec(language='xx'),self.spec(original_audio_gain=float('nan')),
                     self.spec(original_audio_gain=2),self.spec(speech_rate=500),
                     self.spec(rights_checked='true')]:
            with self.subTest(spec=spec):
                with self.assertRaises(d.DubbingError):d.validate(spec,self.env)

    def test_unrendered_output_unavailable(self):
        self.queue()
        with self.db() as db:
            with self.assertRaises(d.DubbingError):d.get_output(db,1,self.env)

    def test_optional_features_marked_not_implemented(self):
        caps=d.capabilities()
        self.assertFalse(caps['automatic_transcription'])
        self.assertFalse(caps['automatic_translation'])
        self.assertTrue(caps['requires_owner_translated_srt'])
        self.assertFalse(caps['external_action'])


class DubbingAPITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v13-api-')
        self.old={key:os.environ.get(key) for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_MEDIA_DIR')}
        os.environ['ALTRON_DATA_DIR']=self.temp.name
        os.environ['ALTRON_MEDIA_DIR']=self.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v13-owner-setup-token-secret'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as web
        self.web=importlib.reload(web)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for key,val in self.old.items():
            if val is None:os.environ.pop(key,None)
            else:os.environ[key]=val
        self.temp.cleanup()

    def sign_in(self):
        creds={'email':'owner@example.com','password':'a-long-very-secret-password-123'}
        self.assertEqual(self.client.post('/api/setup',json={**creds,'setup_token':os.environ['ALTRON_SETUP_TOKEN']}).status_code,200)
        r=self.client.post('/api/login',json=creds)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['csrf']

    def test_dubbing_api_auth_and_csrf(self):
        payload={'video_file':'sample.mp4','subtitles_file':'translation.srt','language':'hi','rights_checked':True}
        self.assertEqual(self.client.get('/api/dubbing/jobs').status_code,401)
        self.assertEqual(self.client.get('/api/dubbing/capabilities').status_code,401)
        self.assertEqual(self.client.post('/api/dubbing/jobs',json=payload).status_code,401)
        self.assertEqual(self.client.get('/api/dubbing/jobs/1/output').status_code,401)
        csrf=self.sign_in()
        self.assertEqual(self.client.post('/api/dubbing/jobs',json=payload).status_code,403)
        r=self.client.post('/api/dubbing/jobs',json=payload,headers={'X-CSRF-Token':csrf})
        self.assertEqual(r.status_code,400,r.text)
        self.assertFalse(self.client.get('/api/dubbing/capabilities').json()['automatic_translation'])
        self.assertEqual(self.client.get('/api/dubbing/jobs').status_code,200)

    def test_dubbing_real_api_with_local_worker(self):
        if not shutil.which('espeak'):self.skipTest('offline eSpeak required')
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=160x90:r=25:d=2',
                        '-c:v','libx264','-pix_fmt','yuv420p','-y',str(Path(self.temp.name)/'sample.mp4')],
                       capture_output=True,check=True,timeout=15)
        (Path(self.temp.name)/'translation.srt').write_text('1\n00:00:00,100 --> 00:00:01,300\nHello.\n')
        csrf=self.sign_in()
        request={'video_file':'sample.mp4','subtitles_file':'translation.srt','language':'en','rights_checked':True}
        response=self.client.post('/api/dubbing/jobs',json=request,headers={'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code,200,response.text)
        jobid=response.json()['id']
        from altron_web import worker
        with patch.object(worker,'database',self.web.database):
            self.assertEqual(worker.run_one(),jobid)
        data=self.client.get('/api/dubbing/jobs').json()
        self.assertEqual(data['items'][0]['state'],'RENDERED')
        self.assertTrue(data['items'][0]['result_sha256'])
        output=self.client.get(f'/api/dubbing/jobs/{jobid}/output')
        self.assertEqual(output.status_code,200,output.text[:200] if output.status_code != 200 else '')
        self.assertIn('video/mp4',output.headers['content-type'])
        self.assertIn('no-store',output.headers['cache-control'])
        self.assertGreater(len(output.content),1000)
        self.client.post('/api/logout',headers={'X-CSRF-Token':csrf})
        self.assertEqual(self.client.get(f'/api/dubbing/jobs/{jobid}/output').status_code,401)

    def test_dubbing_studio_elements_present(self):
        index=self.client.get('/').text
        for token in ('id="dubbing-job-form"','id="dubbing-jobs-list"','data-view="dubbing"'):
            self.assertIn(token,index)


if __name__=='__main__':unittest.main()
