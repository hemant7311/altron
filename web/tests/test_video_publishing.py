"""V11 safety, provider-state and API tests. No real outbound calls."""
import importlib
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from altron_web import video_publishing as vp

YT_ENV = {'ALTRON_YOUTUBE_ACCESS_TOKEN': 'test-youtube-oauth-token-long-enough',
          'ALTRON_MEDIA_DIR': ''}
IG_ENV = {'ALTRON_IG_ACCESS_TOKEN': 'test-instagram-token-long-enough',
          'ALTRON_IG_USER_ID': '123456789',
          'ALTRON_IG_MEDIA_HOST': 'cdn.example.com',
          'ALTRON_IG_GRAPH_VERSION': 'v27.0'}
VIDEO_URL = 'https://cdn.example.com/marketing-reel.mp4'
YT_ID = 'aB0123_cD45'
IG_CONTAINER = '123456789012345'
IG_MEDIA = '987654321098765'


class GraphFake:
    def __init__(self, status='FINISHED', final='REELS', fail=None):
        self.calls=[]
        self.status=status
        self.final=final
        self.fail=fail

    def __call__(self, method, url, token, form=None):
        self.calls.append((method,url,token,form))
        if self.fail is not None and len(self.calls) == self.fail:
            raise RuntimeError('Provider timeout')
        if method=='POST' and url.endswith('/media'):
            return {'id':IG_CONTAINER}
        if method=='GET' and 'status_code' in url:
            return {'status_code':self.status}
        if method=='POST' and url.endswith('/media_publish'):
            return {'id':IG_MEDIA}
        if method=='GET' and 'media_product_type' in url:
            return {'id':IG_MEDIA,'media_product_type':self.final}
        raise AssertionError('Unexpected provider action: '+url)


class VideoPublishingCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.media=self.root/'media';self.media.mkdir()
        self.yt_env={**YT_ENV,'ALTRON_MEDIA_DIR':str(self.media)}
        self.file=self.media/'training.mp4'
        self.file.write_bytes(b'\x00\x00\x00\x18ftypisom' + b'authorized-fixture-only')
        self.dbpath=self.root/'db.sqlite'
        with self.db() as db:
            db.executescript('''CREATE TABLE drafts (id INTEGER PRIMARY KEY,platform TEXT,title TEXT,body TEXT,source_url TEXT,state TEXT);
                  INSERT INTO drafts VALUES(1,'YouTube','AI verified update','An original, checked educational video on AI market tools.','https://example.org/article','APPROVED');
                  INSERT INTO drafts VALUES(2,'Instagram','Reel original insights','An original, checked educational reel on AI productivity.','https://example.org/article','APPROVED');''')
            vp.install(db)

    def tearDown(self):self.temp.cleanup()

    @contextmanager
    def db(self):
        c=sqlite3.connect(self.dbpath,timeout=5)
        c.row_factory=sqlite3.Row
        try:yield c;c.commit()
        finally:c.close()

    def auth(self,id=1):
        with self.db() as db:
            return vp.authorize(db,id,'training.mp4' if id==1 else VIDEO_URL,True,True,True,
                                self.yt_env if id==1 else IG_ENV)

    def test_01_capability_config_never_exposes_tokens(self):
        self.assertTrue(vp.capabilities(self.yt_env)['youtube_private_upload_configured'])
        self.assertTrue(vp.capabilities(IG_ENV)['instagram_reels_configured'])
        self.assertFalse(vp.capabilities({})['youtube_private_upload_configured'])
        self.assertFalse(vp.capabilities({'ALTRON_IG_ACCESS_TOKEN':'test-token-long-enough-00000',
                   'ALTRON_IG_USER_ID':'12345','ALTRON_IG_MEDIA_HOST':'localhost'})['instagram_reels_configured'])
        self.assertNotIn('test-instagram-token',str(vp.capabilities(IG_ENV)))

    def test_02_local_paths_and_symlinks_protected(self):
        self.assertEqual(vp.local_video('training.mp4',self.yt_env),self.file)
        for bad in ('../training.mp4','/tmp/training.mp4','missing.mp4','bad.txt','..%2ftraining.mp4'):
            with self.assertRaises(vp.VideoError):vp.local_video(bad,self.yt_env)
        (self.media/'symlink.mp4').symlink_to(self.file)
        with self.assertRaises(vp.VideoError):vp.local_video('symlink.mp4',self.yt_env)
        (self.media/'bad.mp4').write_bytes(b'hello'*20)
        with self.assertRaises(vp.VideoError):vp.local_video('bad.mp4',self.yt_env)

    def test_03_reject_instagram_host_spoofing(self):
        self.assertEqual(vp.validate_ig_url(VIDEO_URL,IG_ENV['ALTRON_IG_MEDIA_HOST']),VIDEO_URL)
        bad=['http://cdn.example.com/x.mp4','https://cdn.example.com.evil.com/x.mp4',
             'https://cdn.example.com@evil.com/x.mp4','https://cdn.example.com:8443/x.mp4',
             'https://cdn.example.com/x.mp4?token=secret','https://cdn.example.com/x.mp4#x',
             'https://127.0.0.1/private.mp4']
        for url in bad:
            with self.subTest(url=url),self.assertRaises(vp.VideoError):
                vp.validate_ig_url(url,'cdn.example.com')

    def test_04_explicit_draft_and_rights_checks(self):
        with self.db() as db:
            with self.assertRaisesRegex(vp.VideoError,'three|Three'):
                vp.authorize(db,1,'training.mp4',True,False,True,self.yt_env)
            db.execute("UPDATE drafts SET state='DRAFT' WHERE id=1")
            with self.assertRaisesRegex(vp.VideoError,'Approved'):
                vp.authorize(db,1,'training.mp4',True,True,True,self.yt_env)
            db.execute("UPDATE drafts SET state='APPROVED',body='Editorial reminder: finish me' WHERE id=1")
            with self.assertRaisesRegex(vp.VideoError,'internal editorial'):
                vp.authorize(db,1,'training.mp4',True,True,True,self.yt_env)

    def test_05_cancel_unsent_and_reauthorize(self):
        self.auth()
        with self.db() as db:
            self.assertEqual(vp.cancel(db,1)['state'],'CANCELLED')
            self.assertEqual(vp.authorize(db,1,'training.mp4',True,True,True,self.yt_env)['state'],'AUTHORIZED')
        with self.db() as db:self.assertEqual(len(vp.list_events(db,1)),3)

    def test_06_youtube_private_verified_not_public_metric(self):
        self.auth();calls=[]
        def upload(path,title,description,token):
            calls.append((path,title,description,token));return YT_ID
        result=vp.execute(self.db,1,environ=self.yt_env,youtube_transport=upload)
        self.assertEqual(result['state'],'UPLOADED_PRIVATE_VERIFIED')
        self.assertFalse(result['is_public']);self.assertTrue(result['provider_verified'])
        with self.db() as db:
            self.assertEqual(vp.count_private_youtube(db),1)
            self.assertEqual(vp.count_verified_instagram(db),0)
        with self.assertRaises(vp.VideoError):vp.execute(self.db,1,environ=self.yt_env,youtube_transport=upload)
        self.assertEqual(len(calls),1)

    def test_07_changed_media_blocks_before_network(self):
        self.auth();self.file.write_bytes(self.file.read_bytes()+b'-changed')
        called=Mock(return_value=YT_ID)
        with self.assertRaisesRegex(vp.VideoError,'changed since authorization'):
            vp.execute(self.db,1,environ=self.yt_env,youtube_transport=called)
        called.assert_not_called()

    def test_08_youtube_bad_id_unknown_not_retried(self):
        self.auth();upload=Mock(return_value='BAD')
        result=vp.execute(self.db,1,environ=self.yt_env,youtube_transport=upload)
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN')
        self.assertFalse(result['retry_allowed'])
        self.assertEqual(upload.call_count,1)
        with self.assertRaises(vp.VideoError):vp.execute(self.db,1,environ=self.yt_env,youtube_transport=upload)

    def test_09_youtube_no_auth_preserves_authorization(self):
        self.auth();send=Mock(return_value=YT_ID)
        with self.assertRaisesRegex(vp.VideoError,'credentials'):
            vp.execute(self.db,1,environ=self.yt_env|{'ALTRON_YOUTUBE_ACCESS_TOKEN':''},youtube_transport=send)
        send.assert_not_called()
        with self.db() as db:self.assertEqual(vp.list_releases(db)[0]['state'],'AUTHORIZED')

    def test_10_instagram_three_stage_publish(self):
        self.auth(2);graph=GraphFake()
        first=vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(first['state'],'CONTAINER_CREATED');self.assertFalse(first['is_public'])
        with self.assertRaises(vp.VideoError):vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        second=vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(second['state'],'READY_TO_PUBLISH')
        third=vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(third['state'],'PUBLISHED_VERIFIED');self.assertTrue(third['is_public'])
        with self.db() as db:
            self.assertEqual(vp.count_verified_instagram(db),1)
            self.assertEqual(vp.count_private_youtube(db),0)
        self.assertEqual([m for m,_,_,_ in graph.calls],['POST','GET','POST','GET'])
        with self.assertRaises(vp.VideoError):vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)

    def test_11_processing_status_is_not_published(self):
        self.auth(2);graph=GraphFake(status='IN_PROGRESS')
        vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
        state=vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(state['state'],'PROCESSING')
        graph.status='FINISHED'
        self.assertEqual(vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)['state'],'READY_TO_PUBLISH')

    def test_12_error_and_expired_containers_stop(self):
        for status in ('ERROR','EXPIRED'):
            with self.subTest(status=status):
                self.auth(2);graph=GraphFake(status=status)
                vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
                self.assertEqual(vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)['state'],'PROVIDER_ERROR')
                with self.assertRaises(vp.VideoError):vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
                with self.db() as db:
                    db.execute('DELETE FROM video_releases WHERE draft_id=2')

    def test_13_bad_instagram_readback_is_unknown(self):
        self.auth(2);graph=GraphFake(final='IMAGE')
        vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
        vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)['state'],'OUTCOME_UNKNOWN')
        with self.db() as db:self.assertEqual(vp.count_verified_instagram(db),0)
        with self.assertRaises(vp.VideoError):vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)

    def test_14_container_create_timeout_is_unknown(self):
        self.auth(2);graph=GraphFake(fail=1)
        self.assertEqual(vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(len(graph.calls),1)
        with self.assertRaises(vp.VideoError):vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)

    def test_15_instagram_status_errors_do_not_trigger_publish(self):
        self.auth(2);graph=GraphFake(fail=2)
        vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
        with self.assertRaisesRegex(vp.VideoError,'could not be confirmed'):
            vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        with self.db() as db:self.assertEqual(vp.list_releases(db)[0]['state'],'CONTAINER_CREATED')

    def test_16_draft_changed_prevents_publish(self):
        self.auth(2);graph=GraphFake()
        vp.execute(self.db,2,environ=IG_ENV,graph_transport=graph)
        vp.check_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        with self.db() as db:db.execute("UPDATE drafts SET body='Changed final content now invalid' WHERE id=2")
        with self.assertRaisesRegex(vp.VideoError,'changed since authorization'):
            vp.publish_instagram(self.db,2,environ=IG_ENV,graph_transport=graph)
        self.assertEqual(len(graph.calls),2)

    def test_17_missing_ig_credentials_does_not_call_provider(self):
        self.auth(2);g=GraphFake()
        with self.assertRaisesRegex(vp.VideoError,'credentials'):
            vp.execute(self.db,2,environ=IG_ENV|{'ALTRON_IG_ACCESS_TOKEN':''},graph_transport=g)
        self.assertEqual(g.calls,[])


class VideoPublishingApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.media=Path(cls.temp.name)/'media';cls.media.mkdir()
        cls.media.joinpath('my-video.mp4').write_bytes(b'\x00\x00\x00\x18ftypisom'+b'fixture-media')
        for k,v in {'ALTRON_DATA_DIR':cls.temp.name,'ALTRON_SETUP_TOKEN':'secure-setup-token-12345678900000',
                    'ALTRON_SECURE_COOKIES':'0','ALTRON_MEDIA_DIR':str(cls.media)}.items():os.environ[k]=v
        sys.modules.pop('altron_web.app',None)
        cls.module=importlib.import_module('altron_web.app')
        cls.client=TestClient(cls.module.app)
        assert cls.client.post('/api/setup',json={'setup_token':os.environ['ALTRON_SETUP_TOKEN'],
              'email':'owner@example.com','password':'strong testing password 12345'}).status_code==200
        cls.csrf=cls.client.post('/api/login',json={'email':'owner@example.com','password':'strong testing password 12345'}).json()['csrf']
        cls.h={'X-CSRF-Token':cls.csrf}

    @classmethod
    def tearDownClass(cls):
        cls.client.close();cls.temp.cleanup()
        for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES','ALTRON_MEDIA_DIR'):
            os.environ.pop(k,None)

    def test_18_unauthorized_and_csrf(self):
        anon=TestClient(self.module.app)
        self.assertEqual(anon.get('/api/video-publishing').status_code,401)
        self.assertEqual(anon.post('/api/video-publishing/1/execute').status_code,401)
        self.assertEqual(self.client.post('/api/video-publishing/1/authorize',json={'asset_reference':'my-video.mp4'}).status_code,403)
        self.assertEqual(self.client.post('/api/video-publishing/1/check',json={}).status_code,403)
        self.assertEqual(self.client.post('/api/video-publishing/1/publish',json={}).status_code,403)

    def test_19_dashboard_is_explicit_and_safe(self):
        html=self.client.get('/').text
        js=self.client.get('/ui.js').text
        self.assertIn('id="video-release-form"',html)
        self.assertIn('id="video-release-list"',html)
        self.assertIn('video-release-form',js)
        self.assertIn('FINAL APPROVAL',js)
        self.assertNotIn('ALTRON_YOUTUBE_ACCESS_TOKEN',html)
        self.assertNotIn('ALTRON_IG_ACCESS_TOKEN',html)

    def test_20_content_approved_required_and_unverified_counts(self):
        draft=self.client.post('/api/drafts',headers=self.h,json={'platform':'YouTube','title':'A real video',
                   'body':'An original recorded and edited AI tutorial with actual references here.',
                   'source_url':''}).json()['id']
        payload={'asset_reference':'my-video.mp4','facts_checked':True,'rights_checked':True,'external_consent':True}
        denied=self.client.post(f'/api/video-publishing/{draft}/authorize',headers=self.h,json=payload)
        self.assertEqual(denied.status_code,409)
        approved=self.client.post(f'/api/content-drafts/{draft}/approve',headers=self.h,json={
            'source_checked':True,'text_checked':True,'rights_checked':True})
        self.assertEqual(approved.status_code,200)
        accepted=self.client.post(f'/api/video-publishing/{draft}/authorize',headers=self.h,json=payload)
        self.assertEqual(accepted.status_code,200)
        self.assertEqual(accepted.json()['state'],'AUTHORIZED')
        capabilities=self.client.get('/api/video-publishing').json()
        self.assertFalse(capabilities['capabilities']['youtube_private_upload_configured'])
        self.assertEqual(self.client.get('/api/overview').json()['youtube_private_uploads'],0)
        blocked=self.client.post(f'/api/video-publishing/{draft}/execute',headers=self.h,json={})
        self.assertEqual(blocked.status_code,409)
        cancelled=self.client.post(f'/api/video-publishing/{draft}/cancel',headers=self.h,json={})
        self.assertEqual(cancelled.status_code,200)


if __name__=='__main__':unittest.main()
