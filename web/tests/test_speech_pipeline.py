"""V14: real local SRT output with simulated *model inference*, security and web tests.

No ASR/translation model is distributed with this package. These tests explicitly
mock the inference result; they do NOT demonstrate real audio recognition.
"""
import importlib
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from altron_web import speech_pipeline as p


class SpeechPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='altron-v14-')
        self.base=Path(self.temp.name)
        self.media=self.base/'media';self.media.mkdir()
        self.data=self.base/'data';self.data.mkdir()
        self.model=self.base/'model';self.model.mkdir()
        for item in ('model.bin','config.json','tokenizer.json'):
            (self.model/item).write_bytes(b'fixture only, not a real model')
        self.env={'ALTRON_MEDIA_DIR':str(self.media),'ALTRON_DATA_DIR':str(self.data),
                  'ALTRON_WHISPER_MODEL_DIR':str(self.model)}
        self.dbfile=self.base/'speech.sqlite3'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=green:s=160x90:d=2:r=25',
                        '-f','lavfi','-i','sine=frequency=300:duration=2','-c:v','libx264',
                        '-pix_fmt','yuv420p','-c:a','aac','-shortest','-y',str(self.media/'demo.mp4')],
                       check=True,capture_output=True,timeout=15)
        with self.db() as db:p.install(db)
        self.has_module=patch.object(p,'_has_module',side_effect=lambda n:n=='faster_whisper')
        self.has_module.start()

    def tearDown(self):
        self.has_module.stop()
        self.temp.cleanup()

    @contextmanager
    def db(self):
        con=sqlite3.connect(self.dbfile,timeout=10)
        con.row_factory=sqlite3.Row
        try:yield con;con.commit()
        finally:con.close()

    def request(self,**extra):
        return {'video_file':'demo.mp4','source_language':'en','target_language':'en',
                'rights_checked':True,**extra}

    def create(self,**extra):
        with self.db() as db:return p.create(db,self.request(**extra),self.env)

    @staticmethod
    def fake_recognition(plan,video):
        assert video.is_file()
        return (object(),'en',[{'start_ms':100,'end_ms':1100,'text':'Hello everyone'}])

    def test_basic_generation_writes_genuine_parseable_srt_files(self):
        job=self.create()
        with patch.object(p,'_recognize',side_effect=self.fake_recognition):
            self.assertEqual(p.process_one(self.db,self.env),job['id'])
        with self.db() as db:
            r=p.list_jobs(db)[0]
            self.assertEqual(r['state'],'READY_FOR_REVIEW')
            self.assertEqual(r['engine'],'FASTER_WHISPER+UNCHANGED')
            self.assertEqual(r['cue_count'],1)
            original=p.get_subtitles(db,job['id'],'source',self.env)
            target=p.get_subtitles(db,job['id'],'target',self.env)
        self.assertEqual(original.read_text(),target.read_text())
        self.assertIn('Hello everyone',target.read_text())
        self.assertEqual(len(p.video_dubbing.parse_srt(target.read_text(),2)),1)
        self.assertTrue((self.media/'demo.mp4').is_file())

    def test_owner_review_exports_for_v13_and_cannot_repeat(self):
        job=self.create()
        with patch.object(p,'_recognize',side_effect=self.fake_recognition):
            p.process_one(self.db,self.env)
        with self.db() as db:
            with self.assertRaisesRegex(p.SpeechError,'Review'):
                p.approve(db,job['id'],environ=self.env)
            result=p.approve(db,job['id'],transcript_checked=True,translation_checked=True,
                             rights_checked=True,environ=self.env)
            self.assertEqual(result['state'],'APPROVED')
            self.assertFalse(result['external_action'])
            with self.assertRaisesRegex(p.SpeechError,'ready'):
                p.approve(db,job['id'],transcript_checked=True,translation_checked=True,
                          rights_checked=True,environ=self.env)
        reviewed=self.media/result['approved_srt']
        self.assertTrue(reviewed.is_file())
        self.assertIn('Hello everyone',reviewed.read_text())
        self.assertEqual(result['dubbing_language'],'en')
        self.assertEqual(result['video_file'],'demo.mp4')


    def test_approved_transcript_can_render_real_v13_mp4(self):
        """Inferred transcript mocked; V13 speech synthesis and MP4 rendering are real."""
        import shutil
        if not shutil.which('espeak'):
            self.skipTest('eSpeak needed for live local dubbing')
        job=self.create()
        with patch.object(p,'_recognize',side_effect=self.fake_recognition):
            p.process_one(self.db,self.env)
        with self.db() as db:
            approved=p.approve(db,job['id'],transcript_checked=True,translation_checked=True,
                               rights_checked=True,environ=self.env)
            p.video_dubbing.install(db)
            dub=p.video_dubbing.create(db,{'video_file':'demo.mp4',
                'subtitles_file':approved['approved_srt'], 'language':'en',
                'original_audio_gain':0.0,'rights_checked':True},self.env)
        self.assertEqual(p.video_dubbing.process_one(self.db,self.env),dub['id'])
        with self.db() as db:
            rendered=p.video_dubbing.get_output(db,dub['id'],self.env)
        self.assertTrue(rendered.is_file())
        self.assertGreater(rendered.stat().st_size,1000)

    def test_missing_asr_model_fails_closed(self):
        with patch.object(p,'_has_module',return_value=False):
            with self.assertRaisesRegex(p.SpeechError,'model unavailable'):
                self.create()
            self.assertFalse(p.capabilities(self.env)['automatic_transcription_ready'])

    def test_missing_local_model_path_fails_closed(self):
        env={**self.env,'ALTRON_WHISPER_MODEL_DIR':str(self.base/'absent')}
        with self.db() as db:
            with self.assertRaisesRegex(p.SpeechError,'model unavailable'):
                p.create(db,self.request(),env)

    def test_path_traversal_and_symlink_denied(self):
        (self.media/'linked.mp4').symlink_to(self.media/'demo.mp4')
        for val in ('../demo.mp4','/etc/passwd','https://example.com/asset.mp4','linked.mp4'):
            with self.subTest(val=val):
                with self.assertRaises(p.SpeechError):self.create(video_file=val)

    def test_video_without_audio_denied(self):
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=160x90:d=1',
                        '-c:v','libx264','-y',str(self.media/'silent.mp4')],check=True,capture_output=True)
        with self.assertRaisesRegex(p.SpeechError,'no audio'):
            self.create(video_file='silent.mp4')

    def test_no_rights_or_invalid_language(self):
        with self.assertRaisesRegex(p.SpeechError,'permission'):
            self.create(rights_checked=False)
        for extra in ({'source_language':'fr'},{'target_language':'xx'}):
            with self.assertRaises(p.SpeechError):self.create(**extra)

    def test_duplicate_active_jobs_prevented(self):
        self.create()
        with self.assertRaisesRegex(p.SpeechError,'Duplicate'):
            self.create()

    def test_source_changed_before_processing_never_generates_srt(self):
        self.create()
        (self.media/'demo.mp4').write_bytes((self.media/'demo.mp4').read_bytes()+b'mutated')
        with patch.object(p,'_recognize',side_effect=AssertionError('must not recognize')):
            p.process_one(self.db,self.env)
        with self.db() as db:self.assertEqual(p.list_jobs(db)[0]['state'],'FAILED')
        self.assertFalse(any(self.data.glob('rendered_video/*.srt')))

    def test_subtitle_modified_after_generation_denies_approval(self):
        job=self.create()
        with patch.object(p,'_recognize',side_effect=self.fake_recognition):p.process_one(self.db,self.env)
        with self.db() as db:
            target=p.get_subtitles(db,job['id'],'target',self.env)
        target.write_text(target.read_text().replace('Hello','Goodbye'))
        with self.db() as db:
            with self.assertRaisesRegex(p.SpeechError,'modified'):
                p.approve(db,job['id'],transcript_checked=True,translation_checked=True,
                          rights_checked=True,environ=self.env)

    def test_missing_or_unfinished_output_not_accessible(self):
        job=self.create()
        with self.db() as db:
            with self.assertRaisesRegex(p.SpeechError,'not ready'):
                p.get_subtitles(db,job['id'],'source',self.env)
            with self.assertRaisesRegex(p.SpeechError,'Invalid'):
                p.get_subtitles(db,job['id'],'bad',self.env)

    def test_recover_interrupted_is_not_automatically_retried(self):
        self.create()
        with self.db() as db:p.claim(db)
        with self.db() as db:p.recover_interrupted(db)
        with self.db() as db:self.assertEqual(p.list_jobs(db)[0]['state'],'INTERRUPTED')
        self.assertIsNone(p.process_one(self.db,self.env))

    def test_normalize_segment_input_and_timing(self):
        cues=p.normalize_segments([{'start':0,'end':1,'text':'One'},
                                   {'start':.999,'end':1.9,'text':'Two'}],2)
        self.assertEqual(cues[1]['start_ms'],1000)
        raw=p.make_srt(cues)
        self.assertEqual(len(p.video_dubbing.parse_srt(raw,2)),2)
        for data in ([],[{'start':0,'end':0,'text':'Hi'}],
                     [{'start':0,'end':1,'text':'\x00'}]):
            with self.assertRaises(p.SpeechError):p.normalize_segments(data,2)

    def test_local_speech_to_english_branch(self):
        """Translation branch is unit-tested with a fake Whisper model, not model inference."""
        class Model:
            def transcribe(self,*args,**kwargs):
                self.task=kwargs['task']
                return iter([SimpleNamespace(start=.1,end=1.1,text='Hello')]),SimpleNamespace(language='en')
        model=Model()
        with patch.object(p,'_argos_directions',return_value=[]):
            cues,backend=p._translate_segments(model,{'target_language':'en','duration':2},self.media/'demo.mp4',
                                             'hi',[{'start_ms':100,'end_ms':1100,'text':'नमस्ते'}])
        self.assertEqual(model.task,'translate')
        self.assertEqual(backend,'WHISPER_SPEECH_TO_ENGLISH')
        self.assertEqual(cues[0]['text'],'Hello')

    def test_hindi_translation_no_installed_model_fails(self):
        with patch.object(p,'_argos_directions',return_value=[]):
            with self.assertRaisesRegex(p.SpeechError,'Argos en-hi'):
                p._translate_segments(None,{'target_language':'hi'},self.media/'demo.mp4',
                                      'en',[{'text':'Hello','start_ms':100,'end_ms':900}])


class SpeechAPITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='v14-api-')
        self.old={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_MEDIA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_WHISPER_MODEL_DIR')}
        for k in ('ALTRON_DATA_DIR','ALTRON_MEDIA_DIR'):
            os.environ[k]=self.temp.name
        os.environ['ALTRON_SETUP_TOKEN']='v14-test-once-secret-for-setup'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        os.environ.pop('ALTRON_WHISPER_MODEL_DIR',None)
        import altron_web.app as web
        self.web=importlib.reload(web)
        self.client=TestClient(self.web.app)

    def tearDown(self):
        self.client.close()
        for key,value in self.old.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value
        self.temp.cleanup()

    def sign_in(self):
        creds={'email':'admin@example.com','password':'a-long-test-password-123'}
        self.assertEqual(self.client.post('/api/setup',json={**creds,'setup_token':os.environ['ALTRON_SETUP_TOKEN']}).status_code,200)
        res=self.client.post('/api/login',json=creds)
        self.assertEqual(res.status_code,200)
        return res.json()['csrf']

    def test_api_requires_session_and_csrf(self):
        payload={'video_file':'demo.mp4','source_language':'auto','target_language':'en','rights_checked':True}
        self.assertEqual(self.client.get('/api/speech/jobs').status_code,401)
        self.assertEqual(self.client.get('/api/speech/capabilities').status_code,401)
        self.assertEqual(self.client.post('/api/speech/jobs',json=payload).status_code,401)
        self.assertEqual(self.client.get('/api/speech/jobs/1/subtitles/source').status_code,401)
        self.assertEqual(self.client.post('/api/speech/jobs/1/approve',json={}).status_code,401)
        csrf=self.sign_in()
        self.assertEqual(self.client.post('/api/speech/jobs',json=payload).status_code,403)
        res=self.client.post('/api/speech/jobs',json=payload,headers={'X-CSRF-Token':csrf})
        self.assertEqual(res.status_code,400)
        self.assertIn('model unavailable',res.json()['detail'])
        self.assertEqual(self.client.get('/api/speech/capabilities').json()['automatic_transcription_ready'],False)
        self.assertEqual(self.client.get('/api/speech/jobs').status_code,200)
        self.assertEqual(self.client.get('/api/speech/jobs/1/subtitles/source').status_code,404)
        self.assertEqual(self.client.post('/api/speech/jobs/1/approve',headers={'X-CSRF-Token':csrf},json={}).status_code,400)

    def test_ui_serves_new_navigation_and_review_actions(self):
        self.assertIn('Speech & Translation',self.client.get('/').text)
        js=self.client.get('/ui.js').text
        self.assertIn('speech-job-form',js)
        self.assertIn('transcript_checked',js)
        self.assertIn('speech-jobs-list',js)
        self.assertEqual(self.client.get('/ui.css').status_code,200)


if __name__=='__main__':unittest.main()
