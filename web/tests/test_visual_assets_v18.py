"""V18 — real local licensed asset composition and private API tests."""
import base64
import hashlib
import importlib
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from altron_web import visual_assets as assets, graphics_studio as studio


def photo_base64(color=(236, 88, 42), size=(480, 320), metadata=False):
    image=Image.new('RGB',size,color)
    buf=io.BytesIO()
    meta=PngImagePlugin.PngInfo()
    if metadata: meta.add_text('GPSDescription','private-test-location')
    image.save(buf,format='PNG',pnginfo=meta)
    return base64.b64encode(buf.getvalue()).decode('ascii')


class AssetLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='altron-v18-')
        self.env={'ALTRON_DATA_DIR':str(Path(self.tmp.name)/'private')}
        self.path=Path(self.tmp.name)/'db.sqlite3'
        with self.db() as db:
            assets.install(db)
            studio.install(db)

    def tearDown(self):self.tmp.cleanup()

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path)
        db.row_factory=sqlite3.Row
        try: yield db;db.commit()
        finally:db.close()

    def register(self, **kwargs):
        form=dict(image_base64=photo_base64(),title='Licensed educational photo',license_type='owned',rights_checked=True)
        form.update(kwargs)
        with self.db() as db: return assets.register(db,**form,environ=self.env)

    def design(self, id, **kwargs):
        plan=dict(kind='thumbnail',title='AI Marketing: A Better Strategy',subtitle='Source reviewed and ready to design',
                  brand='ALTRON',rights_checked=True,aspect='16:9',palette='midnight',asset_id=id,layout='split')
        plan.update(kwargs)
        with self.db() as db:return studio.create(db,plan)

    def test_file_is_private_and_metadata_is_stripped(self):
        id=self.register(image_base64=photo_base64(metadata=True))['id']
        with self.db() as db:
            path=assets.resolve(db,id,self.env)
            self.assertEqual(path.suffix,'.png')
            self.assertFalse('private-test-location' in path.read_bytes().decode('latin-1'))
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            with Image.open(path) as im:self.assertEqual(im.size,(480,320))

    def test_duplicate_asset_and_metadata_not_overwritten(self):
        a=self.register()['id']; b=self.register(title='Something different',license_type='cc0')
        self.assertEqual(a,b['id']);self.assertTrue(b['duplicate'])
        with self.db() as db:self.assertEqual(assets.list_assets(db)[0]['license_type'],'owned')

    def test_cc_by_needs_attribution_and_reference(self):
        for kw in ({'license_type':'cc_by'}, {'license_type':'cc_by','attribution':'Jane'}):
            with self.subTest(kw=kw),self.assertRaises(assets.AssetError):self.register(**kw)
        good=self.register(license_type='cc_by',attribution='Jane',license_ref='https://example.org/license')
        self.assertGreater(good['id'],0)

    def test_cc_by_output_keeps_credit_and_license_reference(self):
        id=self.register(license_type='cc_by',attribution='Example Photographer',
                         license_ref='https://creativecommons.org/licenses/by/4.0/') ['id']
        job=self.design(id,layout='editorial')
        studio.process_one(self.db,self.env)
        with self.db() as db:output=studio.get_output(db,job['id'],self.env)
        with Image.open(output) as image:
            self.assertEqual(image.info['Credit'],'Example Photographer')
            self.assertEqual(image.info['LicenseReference'],'https://creativecommons.org/licenses/by/4.0/')

    def test_invalid_urls_and_no_rights_declaration_rejected(self):
        for kw in ({'rights_checked':False},{'license_type':'licensed'},
                   {'license_type':'cc_by','attribution':'X','license_ref':'http://bad.test'},
                   {'license_type':'unknown'}):
            with self.subTest(kw=kw),self.assertRaises(assets.AssetError):self.register(**kw)

    def test_reject_svg_broken_image_and_oversized_pixels(self):
        for val in (base64.b64encode(b'<svg><script>x</script></svg>').decode(), 'not base64',
                    photo_base64(size=(4000,3000))):
            with self.subTest(length=len(val)),self.assertRaises(assets.AssetError):
                self.register(image_base64=val)

    def test_invalid_image_size_and_no_animation(self):
        with self.assertRaises(assets.AssetError):self.register(image_base64=photo_base64(size=(70,70)))
        buf=io.BytesIO()
        Image.new('RGB',(180,180)).save(buf,format='WEBP',save_all=True,append_images=[Image.new('RGB',(180,180),(255,0,0))],duration=100,loop=0)
        with self.assertRaises(assets.AssetError):self.register(image_base64=base64.b64encode(buf.getvalue()).decode())

    def test_integrity_verification_fails_on_tamper(self):
        id=self.register()['id']
        with self.db() as db:path=assets.resolve(db,id,self.env)
        path.write_bytes(b'bad data')
        with self.db() as db:
            with self.assertRaises(assets.AssetError):assets.resolve(db,id,self.env)

    def test_symlink_asset_rejected(self):
        id=self.register()['id']
        with self.db() as db:path=assets.resolve(db,id,self.env)
        path.unlink();path.symlink_to('/etc/hosts')
        with self.db() as db:
            with self.assertRaises(assets.AssetError):assets.resolve(db,id,self.env)

    def test_real_png_editorial_and_split_outputs_are_different(self):
        id=self.register()['id']
        a=self.design(id,layout='editorial')
        b=self.design(id,layout='split')
        self.assertNotEqual(a['id'],b['id'])
        self.assertEqual(studio.process_one(self.db,self.env),a['id'])
        self.assertEqual(studio.process_one(self.db,self.env),b['id'])
        with self.db() as db:
            a_path=studio.get_output(db,a['id'],self.env)
            b_path=studio.get_output(db,b['id'],self.env)
            with Image.open(a_path) as first, Image.open(b_path) as second:
                self.assertEqual(first.size,(1280,720))
                self.assertNotEqual(first.getpixel((1150,340)),second.getpixel((1150,340)))

    def test_composed_image_uses_uploaded_asset_pixels(self):
        id=self.register()['id']
        item=self.design(id,layout='split')
        studio.process_one(self.db,self.env)
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        with Image.open(path) as im:
            r,g,b=im.getpixel((1120,610))
            self.assertGreater(r,g);self.assertGreater(g,b)

    def test_portrait_infographic_with_asset(self):
        id=self.register()['id']
        item=self.design(id,kind='infographic',aspect='9:16',bullets=['Research','Plan','Review'],layout='split')
        studio.process_one(self.db,self.env)
        with self.db() as db:path=studio.get_output(db,item['id'],self.env)
        with Image.open(path) as image:self.assertEqual(image.size,(720,1280))

    def test_invalid_design_asset_options_fail_closed(self):
        id=self.register()['id']
        for kw in ({'layout':'javascript:bad'},{'asset_fit':'evil'},{'overlay_opacity':float('nan')},
                   {'asset_id':-1},{'asset_id':True},{'overlay_opacity':0.99}):
            with self.subTest(kw=kw),self.assertRaises(studio.StudioError):
                self.design(id,**kw)
        with self.assertRaises(studio.StudioError):
            self.design(id,kind='animated_explainer',slides=[{'title':'A','subtitle':'B'}])
        with self.assertRaises(studio.StudioError):self.design(12345)

    def test_modified_asset_blocks_render_before_output(self):
        id=self.register()['id']
        job=self.design(id)
        with self.db() as db:path=assets.resolve(db,id,self.env)
        path.write_bytes(b'changed')
        studio.process_one(self.db,self.env)
        with self.db() as db:
            row=db.execute('SELECT state FROM design_jobs WHERE id=?',(job['id'],)).fetchone()
            self.assertEqual(row['state'],'FAILED')
            with self.assertRaises(studio.StudioError):studio.get_output(db,job['id'],self.env)


class AssetAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='v18-api-')
        self.before={k:os.environ.get(k) for k in ('ALTRON_DATA_DIR','ALTRON_SETUP_TOKEN','ALTRON_SECURE_COOKIES')}
        os.environ['ALTRON_DATA_DIR']=self.tmp.name
        os.environ['ALTRON_SETUP_TOKEN']='my-v18-setup-token-long-enough'
        os.environ['ALTRON_SECURE_COOKIES']='0'
        import altron_web.app as web
        self.web=importlib.reload(web)
        self.client=TestClient(web.app)

    def tearDown(self):
        self.client.close()
        for key,value in self.before.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value
        self.tmp.cleanup()

    def login(self):
        self.client.post('/api/setup',json={'email':'me@example.com','password':'Really Strong Password 2026!',
                         'setup_token':os.environ['ALTRON_SETUP_TOKEN']})
        r=self.client.post('/api/login',json={'email':'me@example.com','password':'Really Strong Password 2026!'})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['csrf']

    def sample(self):
        return dict(title='Owned image',image_base64=photo_base64(),license_type='owned',rights_checked=True)

    def test_api_requires_authentication_and_csrf(self):
        self.assertEqual(self.client.get('/api/design/assets').status_code,401)
        self.assertEqual(self.client.post('/api/design/assets',json=self.sample()).status_code,401)
        csrf=self.login()
        self.assertEqual(self.client.post('/api/design/assets',json=self.sample()).status_code,403)
        result=self.client.post('/api/design/assets',json=self.sample(),headers={'X-CSRF-Token':csrf})
        self.assertEqual(result.status_code,200,result.text)
        id=result.json()['id']
        self.assertEqual(self.client.get('/api/design/assets').json()['items'][0]['id'],id)
        self.assertEqual(self.client.get(f'/api/design/assets/{id}/preview').headers['content-type'],'image/png')
        self.assertEqual(self.client.get('/api/design/assets/7777/preview').status_code,404)

    def test_composed_design_end_to_end(self):
        csrf=self.login()
        headers={'X-CSRF-Token':csrf}
        id=self.client.post('/api/design/assets',json=self.sample(),headers=headers).json()['id']
        data={'kind':'thumbnail','title':'Verified marketing research','brand':'ALTRON','rights_checked':True,
              'asset_id':id,'layout':'editorial','aspect':'16:9','asset_fit':'contain','overlay_opacity':0.65}
        posted=self.client.post('/api/design/jobs',json=data,headers=headers)
        self.assertEqual(posted.status_code,200,posted.text)
        from altron_web import graphics_studio
        graphics_studio.process_one(self.web.database)
        result=self.client.get(f"/api/design/jobs/{posted.json()['id']}/output")
        self.assertEqual(result.status_code,200,result.text)
        with Image.open(io.BytesIO(result.content)) as img:self.assertEqual(img.size,(1280,720))

    def test_api_rejects_missing_rights_and_bad_license(self):
        csrf=self.login(); headers={'X-CSRF-Token':csrf}
        invalid=self.sample();invalid['rights_checked']=False
        self.assertEqual(self.client.post('/api/design/assets',json=invalid,headers=headers).status_code,400)
        invalid=self.sample();invalid['license_type']='cc_by'
        self.assertEqual(self.client.post('/api/design/assets',json=invalid,headers=headers).status_code,400)

if __name__ == '__main__':unittest.main()
