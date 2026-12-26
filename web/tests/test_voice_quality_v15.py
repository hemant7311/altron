"""V15 regression/security tests: no trained neural model is distributed or executed."""
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import wave
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from altron_web import voice_quality as v, video_dubbing as d


class VoiceConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='altron-v15-voice-')
        self.root = Path(self.temp.name)
        self.env = {'ALTRON_PIPER_VOICES_DIR': str(self.root)}
        self.name = 'en_US-test-medium'
        (self.root / f'{self.name}.onnx').write_bytes(b'pretend-model-not-for-inference')
        (self.root / f'{self.name}.onnx.json').write_text(json.dumps({'language': {'code': 'en_US'}}))

    def tearDown(self):
        self.temp.cleanup()

    def test_voice_catalog_uses_only_local_installed_models(self):
        self.assertEqual(v.available_voices(self.env), [{'id': self.name, 'language': 'en'}])
        self.assertFalse(v.available_voices({}))

    def test_invalid_voice_ids_fail_closed(self):
        for name in ('../model', '/etc/passwd', '--help', 'bad.onnx', '', 'a/b', 'a\\b'):
            with self.subTest(name=name):
                with self.assertRaises(v.VoiceError):v._voice_info(self.root, name)

    def test_symlink_and_invalid_metadata_are_not_available(self):
        (self.root / f'{self.name}.onnx').unlink()
        (self.root / f'{self.name}.onnx').symlink_to('/etc/passwd')
        self.assertEqual(v.available_voices(self.env), [])
        (self.root / f'{self.name}.onnx').unlink()
        (self.root / f'{self.name}.onnx').write_bytes(b'model')
        (self.root / f'{self.name}.onnx.json').write_text('not-json')
        self.assertEqual(v.available_voices(self.env), [])

    def test_piper_requires_binary_and_matching_language(self):
        with patch('altron_web.voice_quality.shutil.which', return_value=None):
            with self.assertRaisesRegex(v.VoiceError, 'executable'):
                v.voice_metadata(self.name, 'en', self.env)
        with patch('altron_web.voice_quality.shutil.which', return_value='/usr/bin/piper'):
            with self.assertRaisesRegex(v.VoiceError, 'language'):
                v.voice_metadata(self.name, 'hi', self.env)
            meta=v.voice_metadata(self.name, 'en', self.env)
            self.assertEqual(len(meta['model_sha256']),64)
            self.assertNotIn('model',meta)

    def test_config_cannot_be_excessively_large(self):
        (self.root/f'{self.name}.onnx.json').write_bytes(b'x'*(1024*1024+1))
        self.assertFalse(v.available_voices(self.env))

    def test_piper_synthesis_only_uses_selected_model(self):
        wav_out=self.root/'voice.wav'
        def fake_run(args, **kwargs):
            self.assertEqual(args[0],'/usr/bin/piper')
            self.assertIn(str(self.root/f'{self.name}.onnx'), args)
            self.assertNotIn('shell', kwargs)
            self.assertIn('hello', kwargs['input'])
            with wave.open(str(wav_out),'wb') as f:
                f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\x00\x00'*100)
            return subprocess.CompletedProcess(args,0,'','')
        with patch('altron_web.voice_quality.shutil.which', return_value='/usr/bin/piper'):
            with patch('altron_web.voice_quality.subprocess.run', side_effect=fake_run):
                v.synthesize('hello',self.name,'en',150,wav_out,20,self.env)
        self.assertTrue(wav_out.exists())

    def test_model_directory_must_be_absolute_regular_directory(self):
        self.assertEqual(v.available_voices({'ALTRON_PIPER_VOICES_DIR':'relative'}),[])
        link=self.root/'model-link';link.symlink_to(self.root,target_is_directory=True)
        self.assertEqual(v.available_voices({'ALTRON_PIPER_VOICES_DIR':str(link)}),[])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe') and shutil.which('espeak'),
                     'FFmpeg and eSpeak required')
class AudioSynchronizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='altron-v15-timing-')
        self.root = Path(self.temp.name)
        self.env = {'ALTRON_MEDIA_DIR': str(self.root), 'ALTRON_DATA_DIR': str(self.root)}
        self.dbfile=self.root/'jobs.db'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=160x90:r=25:d=4',
                        '-c:v','libx264','-pix_fmt','yuv420p','-y',str(self.root/'clip.mp4')],
                       check=True,capture_output=True,timeout=20)
        (self.root/'words.srt').write_text('1\n00:00:00,100 --> 00:00:01,800\nHello, how is everything going today?\n',encoding='utf-8')
        with self.db() as con:d.install(con)

    def tearDown(self):self.temp.cleanup()

    @contextmanager
    def db(self):
        con=sqlite3.connect(self.dbfile)
        con.row_factory=sqlite3.Row
        try:yield con;con.commit()
        finally:con.close()

    def spec(self, **kwargs):
        result={'video_file':'clip.mp4','subtitles_file':'words.srt','language':'en',
                'voice_engine':'espeak','sync_mode':'fit','narration_gain':1.1,
                'speech_rate':150,'original_audio_gain':0,'rights_checked':True}
        result.update(kwargs)
        return result

    def test_fit_mode_real_wav_has_exact_timeline_and_speech(self):
        spec=self.spec()
        plan=d.validate(spec,self.env)
        self.assertEqual(plan['sync_mode'],'fit')
        with tempfile.TemporaryDirectory(dir=self.root) as t:
            folder=Path(t)
            out=d._voice_timeline(d.parse_srt((self.root/'words.srt').read_text(),4),'en',150,4,
                                  folder/'voice.wav',folder,30, 'espeak','', 'fit', self.env)
            with wave.open(str(out),'rb') as f:
                self.assertEqual(f.getnframes(),64000)
                self.assertTrue(any(b != 0 for b in f.readframes(10000)))

    def test_strict_mode_rejects_overlong_spoken_cue(self):
        with tempfile.TemporaryDirectory(dir=self.root) as t:
            folder=Path(t)
            cues=[{'start_ms':0,'end_ms':200,'text':'Welcome everyone to this wonderful educational tutorial today.'}]
            with self.assertRaisesRegex(d.DubbingError,'longer'):
                d._voice_timeline(cues,'en',130,4,folder/'strict.wav',folder,30,
                                  'espeak','','strict',self.env)

    def test_piper_is_not_silently_replaced_with_espeak(self):
        with self.assertRaisesRegex(d.DubbingError,'Piper'):
            d.validate(self.spec(voice_engine='piper', voice_id='en_US-model'),self.env)

    def test_new_validation_limits(self):
        for change in ({'narration_gain':float('nan')},{'narration_gain':2.5},
                       {'sync_mode':'unsafe'},{'voice_engine':'fake'},
                       {'voice_engine':'espeak','voice_id':'fake'}):
            with self.subTest(change=change):
                with self.assertRaises(d.DubbingError):d.validate(self.spec(**change),self.env)

    def test_worker_detects_modified_piper_model_before_tts(self):
        voices=self.root/'voices';voices.mkdir()
        name='en_US-test-medium'
        (voices/f'{name}.onnx').write_bytes(b'model1')
        (voices/f'{name}.onnx.json').write_text(json.dumps({'language':{'code':'en_US'}}))
        self.env['ALTRON_PIPER_VOICES_DIR']=str(voices)
        real_which=shutil.which
        def where(name):return '/usr/bin/piper' if name=='piper' else real_which(name)
        with patch('altron_web.voice_quality.shutil.which', side_effect=where):
            with self.db() as con:
                job=d.create(con,self.spec(voice_engine='piper',voice_id=name),self.env)
            (voices/f'{name}.onnx').write_bytes(b'model2')
            with self.db() as con:
                row=con.execute('SELECT spec_json FROM dubbing_jobs WHERE id=?',(job['id'],)).fetchone()
            plan=json.loads(row['spec_json'])
            fresh=d.validate(self.spec(voice_engine='piper',voice_id=name),self.env)
            self.assertNotEqual(plan,fresh)
            # process_one rechecks hashes before invoking any neural model
            d.process_one(self.db,self.env)
            with self.db() as con:
                state=con.execute('SELECT state,error_code FROM dubbing_jobs WHERE id=?',(job['id'],)).fetchone()
            self.assertEqual(state['state'],'FAILED')
            self.assertEqual(state['error_code'],'DubbingError')

    def test_full_real_render_with_fit_mode_and_gain(self):
        with self.db() as con:job=d.create(con,self.spec(),self.env)
        self.assertEqual(d.process_one(self.db,self.env),job['id'])
        with self.db() as con:
            row=d.list_jobs(con)[0]
        self.assertEqual(row['state'],'RENDERED')
        self.assertTrue((self.root/'outputs'/f'altron_dub_{job["id"]}.mp4').exists() or bool(row['result_name']))


if __name__=='__main__':unittest.main()

class DubbingVoiceAPITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v15-api-')
        self.old={key:os.environ.get(key) for key in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_MEDIA_DIR','ALTRON_PIPER_VOICES_DIR')}
        for key, value in {'ALTRON_DATA_DIR':self.temp.name,'ALTRON_MEDIA_DIR':self.temp.name,
                           'ALTRON_SETUP_TOKEN':'a-secret-v15-setup-key-long-strong-123','ALTRON_SECURE_COOKIES':'0'}.items():
            os.environ[key]=value
        os.environ.pop('ALTRON_PIPER_VOICES_DIR',None)
        import importlib
        from fastapi.testclient import TestClient
        import altron_web.app as appmodule
        self.web=importlib.reload(appmodule)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for key,value in self.old.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value
        self.temp.cleanup()

    def signin(self):
        creds={'email':'owner@example.com','password':'long-strong-password-v15-001'}
        r=self.client.post('/api/setup',json={**creds,'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        self.assertEqual(r.status_code,200,r.text)
        r=self.client.post('/api/login',json=creds)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['csrf']

    def test_owner_only_voice_catalog_and_secure_dubbing_requests(self):
        self.assertEqual(self.client.get('/api/dubbing/capabilities').status_code,401)
        csrf=self.signin()
        r=self.client.get('/api/dubbing/capabilities')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['piper_voices'],[])
        self.assertIn('fit',r.json()['sync_modes'])
        request={'video_file':'video.mp4','subtitles_file':'voice.srt','language':'en',
                 'rights_checked':True,'voice_engine':'piper','voice_id':'../../etc/passwd'}
        self.assertEqual(self.client.post('/api/dubbing/jobs',json=request).status_code,403)
        response=self.client.post('/api/dubbing/jobs',json=request,headers={'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code,400,response.text)

    def test_render_form_has_voice_timing_controls(self):
        self.signin()
        html=self.client.get('/').text
        for token in ('id="dubbing-voice-engine"','id="dubbing-voice-id"',
                      'name="sync_mode"','name="narration_gain"','id="dubbing-voice-help"'):
            self.assertIn(token,html)
