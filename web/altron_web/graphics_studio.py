"""V17 local graphic studio: brand-safe PNG and genuine 2D motion video.

No image-generation API, no remote assets or external sends. Owner supplies all
copy and confirms rights. Pillow composes PNG graphics; the V17 motion renderer
streams animated typography and transitions to FFmpeg. Files stay private.
"""
from __future__ import annotations
import hashlib
import io
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps, PngImagePlugin
except ImportError:  # Optional dependency checked at runtime.
    Image = ImageDraw = ImageFont = ImageOps = PngImagePlugin = None


class StudioError(ValueError):
    pass

SIZES = {'16:9': (1280, 720), '9:16': (720, 1280), '1:1': (1080, 1080)}
VIDEO_SIZES = {'16:9': (960, 540), '9:16': (540, 960), '1:1': (720, 720)}
PALETTES = {
    'midnight': ('#07192B', '#152B46', '#80D6F9', '#FFFFFF', '#BCCDE4'),
    'ocean': ('#052E38', '#137080', '#82F7CC', '#FFFFFF', '#D0F6EC'),
    'violet': ('#221337', '#57396E', '#E6A9F6', '#FFFFFF', '#E8DDF0'),
    'ember': ('#331B22', '#693E3F', '#FFBE85', '#FFFFFF', '#F8E2DB'),
}
FONT_REGULAR = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
FONT_BOLD = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
FONT_DEVANAGARI = '/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf'
FONT_DEVANAGARI_BOLD = '/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf'
STATES = ('QUEUED', 'RUNNING', 'RENDERED', 'FAILED', 'INTERRUPTED')
FPS = 15
LAYOUTS = ('classic', 'editorial', 'split')
ASSET_FITS = ('cover', 'contain')


def stamp():
    return datetime.now(timezone.utc).isoformat()


def install(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS design_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        spec_json TEXT NOT NULL,
        spec_hash TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL CHECK(state IN ('QUEUED','RUNNING','RENDERED','FAILED','INTERRUPTED')),
        output_file TEXT NOT NULL DEFAULT '',
        output_sha256 TEXT NOT NULL DEFAULT '',
        error_code TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ); CREATE INDEX IF NOT EXISTS design_jobs_state ON design_jobs(state,id);''')


def _text(value, label, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise StudioError(f'{label} must be a non-empty text within {limit} characters' if required else f'Invalid {label}')
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise StudioError(f'{label} contains unsupported control characters')
    return value.strip()


def validate(payload):
    if not isinstance(payload, dict):
        raise StudioError('Invalid design specification')
    permitted = {'kind','title','subtitle','brand','bullets','aspect','palette','slides','seconds_per_slide','rights_checked',
                 'template','text_effect','camera_motion','transition','transition_duration',
                 'layout','asset_id','asset_fit','overlay_opacity','asset_sha256',
                 'asset_license','asset_attribution','asset_license_ref'}
    if set(payload) - permitted:
        raise StudioError('Unsupported design fields')
    if payload.get('rights_checked') is not True:
        raise StudioError('Owner must confirm rights and accuracy of supplied content')
    kind = payload.get('kind')
    if kind not in ('thumbnail','infographic','animated_explainer'):
        raise StudioError('Choose thumbnail, infographic or animated_explainer')
    aspect = payload.get('aspect','16:9')
    palette = payload.get('palette','midnight')
    if aspect not in SIZES or palette not in PALETTES:
        raise StudioError('Unsupported aspect or palette')
    title = _text(payload.get('title',''), 'Title', 110, required=True)
    subtitle = _text(payload.get('subtitle',''), 'Subtitle', 240)
    brand = _text(payload.get('brand','ALTRON'), 'Brand', 45, required=True)
    bullets = payload.get('bullets', [])
    if not isinstance(bullets, list) or len(bullets) > 5:
        raise StudioError('At most five infographic bullets allowed')
    bullets = [_text(b, 'Bullet', 100, required=True) for b in bullets]
    if kind == 'infographic' and not bullets:
        raise StudioError('Infographic needs at least one bullet')
    slides = payload.get('slides', [])
    if not isinstance(slides, list):
        raise StudioError('Slides must be an array')
    if kind != 'animated_explainer' and slides:
        raise StudioError('Slides only belong to animated explainer')
    if kind == 'animated_explainer':
        if not (1 <= len(slides) <= 6):
            raise StudioError('Animated explainer requires 1 to 6 slides')
        normalized_slides = []
        for slide in slides:
            if not isinstance(slide, dict) or set(slide) - {'title','subtitle'}:
                raise StudioError('Invalid slide structure')
            normalized_slides.append({
                'title':_text(slide.get('title',''), 'Slide title',110,required=True),
                'subtitle':_text(slide.get('subtitle',''), 'Slide subtitle',240)
            })
    else:
        normalized_slides = []
    seconds = payload.get('seconds_per_slide', 3)
    if isinstance(seconds, bool) or not isinstance(seconds,(float,int)) or not math.isfinite(seconds):
        raise StudioError('Invalid slide timing')
    seconds = float(seconds)
    if not (1.0 <= seconds <= 15.0):
        raise StudioError('Slide timing must be 1 to 15 seconds')
    # Resource budget applies only to freshly created animation, NOT input-video duration.
    if seconds * len(normalized_slides) > 90:
        raise StudioError('Generated animation resource budget exceeded')
    layout=payload.get('layout','classic')
    asset_id=payload.get('asset_id',None)
    fit=payload.get('asset_fit','cover')
    overlay=payload.get('overlay_opacity',0.60)
    asset_hash=payload.get('asset_sha256',None)
    if layout not in LAYOUTS or fit not in ASSET_FITS:
        raise StudioError('Unsupported graphic layout or asset fit')
    if isinstance(overlay,bool) or not isinstance(overlay,(float,int)) or not math.isfinite(overlay) or not 0.2<=overlay<=0.85:
        raise StudioError('Invalid overlay opacity')
    if asset_id is not None and (isinstance(asset_id,bool) or not isinstance(asset_id,int) or asset_id<=0):
        raise StudioError('Invalid asset reference')
    if asset_hash is not None and (not isinstance(asset_hash,str) or not re.fullmatch(r'[0-9a-f]{64}',asset_hash)):
        raise StudioError('Invalid asset digest')
    asset_license=payload.get('asset_license')
    asset_attribution=payload.get('asset_attribution')
    asset_license_ref=payload.get('asset_license_ref')
    if asset_license is not None:
        if asset_license not in ('owned','cc0','cc_by','licensed'):
            raise StudioError('Invalid asset license')
    if asset_attribution is not None:
        asset_attribution=_text(asset_attribution,'Attribution',200)
    if asset_license_ref is not None: asset_license_ref=_text(asset_license_ref,'License reference',500)
    if kind=='animated_explainer' and (asset_id is not None or layout!='classic'):
        raise StudioError('V18 graphic assets and layouts are for static designs only')
    from . import motion_graphics
    template = payload.get('template', 'cinematic')
    text_effect = payload.get('text_effect', 'rise')
    camera_motion = payload.get('camera_motion', 'drift')
    transition = payload.get('transition', 'crossfade')
    transition_duration = payload.get('transition_duration', 0.4)
    if template not in motion_graphics.TEMPLATES or text_effect not in motion_graphics.TEXT_EFFECTS:
        raise StudioError('Unsupported animation template or text effect')
    if camera_motion not in motion_graphics.CAMERA_MOTIONS or transition not in motion_graphics.TRANSITIONS:
        raise StudioError('Unsupported camera motion or transition')
    if isinstance(transition_duration,bool) or not isinstance(transition_duration,(int,float)) or not math.isfinite(transition_duration):
        raise StudioError('Invalid transition timing')
    transition_duration = float(transition_duration)
    if not 0 <= transition_duration <= 1.0:
        raise StudioError('Transition timing must be 0 to 1 second')
    if kind != 'animated_explainer' and any(name in payload for name in
            ('template','text_effect','camera_motion','transition','transition_duration')):
        raise StudioError('Motion settings only apply to animated explainer')
    base=dict(kind=kind, title=title, subtitle=subtitle, brand=brand,
              bullets=bullets, aspect=aspect, palette=palette,
              slides=normalized_slides, seconds_per_slide=seconds)
    if kind != 'animated_explainer' and (layout!='classic' or asset_id is not None):
        base.update(layout=layout, asset_fit=fit, overlay_opacity=float(overlay))
        if asset_id is not None:
            base['asset_id']=asset_id
            if asset_hash is not None: base['asset_sha256']=asset_hash
            if asset_license is not None: base['asset_license']=asset_license
            if asset_attribution is not None: base['asset_attribution']=asset_attribution
            if asset_license_ref is not None: base['asset_license_ref']=asset_license_ref
    if kind == 'animated_explainer':
        base.update(template=template,text_effect=text_effect,camera_motion=camera_motion,
                    transition=transition,transition_duration=transition_duration)
    return base


def create(db, payload):
    plan = validate(payload)
    if 'asset_id' in plan:
        from . import visual_assets
        row=db.execute('SELECT sha256,license_type,attribution,license_ref FROM visual_assets WHERE id=?',(plan['asset_id'],)).fetchone()
        if row is None:
            raise StudioError('Selected asset is missing')
        # Never trust a digest supplied by the caller: pin to the immutable DB record.
        plan['asset_sha256']=row['sha256']
        plan['asset_license']=row['license_type']
        plan['asset_attribution']=row['attribution']
        plan['asset_license_ref']=row['license_ref']
    encoded = json.dumps(plan,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    digest = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
    previous = db.execute('SELECT id,state FROM design_jobs WHERE spec_hash=?',(digest,)).fetchone()
    if previous:
        return {'id':previous['id'],'state':previous['state'],'duplicate':True,'external_action':False}
    now = stamp()
    cur = db.execute("INSERT INTO design_jobs (spec_json,spec_hash,state,created_at,updated_at) VALUES (?,?,'QUEUED',?,?)",
                     (encoded,digest,now,now))
    return {'id':cur.lastrowid,'state':'QUEUED','duplicate':False,'external_action':False}


def list_jobs(db):
    return [dict(r) for r in db.execute('SELECT id,state,output_file,output_sha256,error_code,created_at,updated_at FROM design_jobs ORDER BY id DESC LIMIT 100')]


def capabilities():
    return {'pillow_available':Image is not None,'ffmpeg_available':bool(shutil.which('ffmpeg')),
            'ffprobe_available':bool(shutil.which('ffprobe')),'palettes':list(PALETTES),'aspects':list(SIZES),
            'renderers':['thumbnail','infographic','animated_explainer'],
            'motion_templates':['cinematic','minimal','kinetic'],
            'text_effects':['rise','slide','fade','typewriter'],
            'camera_motions':['drift','push','none'],
            'transitions':['crossfade','wipe','slide','cut'],
            'visual_layouts':list(LAYOUTS),
            'asset_fits':list(ASSET_FITS),
            'asset_library':True,
            'animation_note':'V18 licensed visual-asset composition for PNG only; no AI model, remote image search, 3D generation or external publishing'}


def _output_dir(environ=None):
    env=os.environ if environ is None else environ
    parent=Path(env.get('ALTRON_DATA_DIR','./altron_private_data')).resolve()
    parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    root=(parent/'graphics_studio').resolve()
    if not root.is_relative_to(parent):
        raise StudioError('Invalid private output directory')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    return root


def _font(size, bold=False, text=''):
    devanagari=any('\u0900' <= c <= '\u097f' for c in text)
    path=(FONT_DEVANAGARI_BOLD if bold else FONT_DEVANAGARI) if devanagari else (FONT_BOLD if bold else FONT_REGULAR)
    try:
        return ImageFont.truetype(path, max(12,round(size)))
    except OSError:
        return ImageFont.load_default()


def _wrap(draw, text, font, width, max_lines):
    """Line-wrap by actual rendered width, ellipsis when too long."""
    words=text.split()
    lines=[];line=''
    for word in words:
        candidate=(line+' '+word).strip()
        if draw.textbbox((0,0),candidate,font=font)[2]<=width:
            line=candidate
        else:
            if line: lines.append(line)
            line=word
        if len(lines)>=max_lines:
            break
    if line and len(lines)<max_lines:
        lines.append(line)
    if len(lines)>=max_lines and len(' '.join(lines))<len(text):
        last=lines[-1]
        while last and draw.textbbox((0,0),last+'…',font=font)[2]>width:
            last=last[:-1]
        lines[-1]=last.rstrip()+'…'
    return lines


def _hex(c):
    return tuple(int(c[i:i+2],16) for i in (1,3,5))


def draw_card(spec, slide=None, asset_path=None):
    if Image is None:
        raise StudioError('Pillow is not installed')
    if not slide and (spec.get('layout','classic')!='classic' or asset_path is not None):
        return _draw_composed_card(spec, asset_path)
    w,h=SIZES[spec['aspect']]
    colors=PALETTES[spec['palette']]
    first,second,accent,white,muted=map(_hex,colors)
    # Draw gradient with native PIL operations. No downloaded resources.
    gradient=Image.new('RGB',(1,h))
    pixels=gradient.load()
    for y in range(h):
        ratio=y/max(h-1,1)
        pixels[0,y]=tuple(round(first[k]*(1-ratio)+second[k]*ratio) for k in range(3))
    image=gradient.resize((w,h))
    d=ImageDraw.Draw(image)
    unit=min(w,h)/720
    margin=int(max(35,w*.065))
    d.rounded_rectangle((margin,margin,margin+min(125,int(w*.19)),margin+7*unit),radius=4,fill=accent)
    d.text((margin,margin+24*unit),spec['brand'].upper(),font=_font(19*unit,True,spec['brand']),fill=accent)
    d.ellipse((w-int(320*unit),int(50*unit),w+int(90*unit),int(460*unit)),outline=(*accent,))
    for j in range(3):
        offset=int(j*21*unit)
        d.rounded_rectangle((w-int(290*unit)+offset,int(125*unit)+offset,
            w-int(100*unit)+offset,int(315*unit)+offset),radius=int(24*unit),outline=accent,width=max(2,int(3*unit)))
    title=slide['title'] if slide else spec['title']
    sub=slide['subtitle'] if slide else spec['subtitle']
    font_size=round((56 if w>=h else 46)*unit)
    title_font=_font(font_size,True,title)
    available=int(w*.81)
    title_lines=_wrap(d,title,title_font,available,3 if w<h else 2)
    y=int(h*.20)
    for line in title_lines:
        d.text((margin,y),line,font=title_font,fill=white,stroke_width=0)
        y+=round(font_size*1.23)
    if sub:
        y+=round(13*unit)
        sub_font=_font(23*unit,text=sub)
        for line in _wrap(d,sub,sub_font,available,3):
            d.text((margin,y),line,font=sub_font,fill=muted)
            y+=round(34*unit)
    if spec['kind']=='infographic' and not slide:
        y=max(y+int(32*unit),int(h*.43))
        for i,bullet in enumerate(spec['bullets']):
            bullet_font=_font(23*unit,True,bullet)
            if y+int(38*unit)>h-int(85*unit):
                break
            d.rounded_rectangle((margin,y,margin+32*unit,y+32*unit),radius=int(8*unit),fill=accent)
            d.text((margin+8*unit,y+4*unit),str(i+1),font=_font(15*unit,True),fill=first)
            text_line=_wrap(d,bullet,bullet_font,available-45*unit,1)
            d.text((margin+45*unit,y),text_line[0] if text_line else '',font=bullet_font,fill=white)
            y+=int(68*unit)
    footer='ORIGINAL CONTENT  •  LOCAL RENDER'
    d.text((margin,h-int(52*unit)),footer,font=_font(13*unit),fill=muted)
    return image


def _asset_canvas(file_path, size, fit, background):
    w,h=size
    with Image.open(file_path) as original:
        image=original.convert('RGB')
        if fit=='cover':
            return ImageOps.fit(image,(w,h),method=Image.Resampling.LANCZOS,centering=(.5,.5))
        contained=ImageOps.contain(image,(w,h),method=Image.Resampling.LANCZOS)
        canvas=Image.new('RGB',(w,h),background)
        canvas.paste(contained,((w-contained.width)//2,(h-contained.height)//2))
        return canvas


def _draw_composed_card(spec, asset_path=None):
    """Licensed still image, or purely generated gradient if none was supplied."""
    w,h=SIZES[spec['aspect']]
    primary,second,accent,white,muted=map(_hex, PALETTES[spec['palette']])
    base=Image.new('RGB',(w,h),primary)
    pen=ImageDraw.Draw(base)
    portrait = h>w
    layout=spec.get('layout','classic')
    if layout=='classic': layout='editorial'  # image supplied to classic layout
    margin=round(w*.07)
    if layout=='split':
        if portrait:
            area=(0,0,w,round(h*.43))
            text_left=margin; text_top=round(h*.49)
            text_width=w-2*margin
            text_bottom=h-round(h*.065)
        else:
            area=(round(w*.55),0,w,h)
            text_left=margin; text_top=round(h*.22)
            text_width=round(w*.47)
            text_bottom=h-round(h*.065)
        if asset_path:
            render=_asset_canvas(asset_path,(area[2]-area[0],area[3]-area[1]),spec.get('asset_fit','cover'),second)
            base.paste(render,area[:2])
        else:
            pen.rounded_rectangle(area,fill=second,radius=0)
            pen.ellipse((area[0]+40,area[1]+40,area[2]-40,area[3]-40),outline=accent,width=6)
        pen=ImageDraw.Draw(base)
        if portrait:
            pen.rectangle((0,area[3]-8,w,area[3]),fill=accent)
        else:
            pen.rectangle((area[0]-8,0,area[0],h),fill=accent)
    else:
        if asset_path:
            base=_asset_canvas(asset_path,(w,h),spec.get('asset_fit','cover'),primary)
        # Always darken photo underneath copy. The overlay controls contrast.
        dark=Image.new('RGB',(w,h),primary)
        base=Image.blend(base,dark,spec.get('overlay_opacity',.6))
        pen=ImageDraw.Draw(base)
        pen.rectangle((0,0,round(w*.012),h),fill=accent)
        text_left=margin; text_top=round(h*.22); text_width=round(w*.83)
        text_bottom=h-round(h*.07)
    unit=min(w,h)/720
    brand_size=max(15,round(18*unit))
    pen.text((text_left,round(text_top-max(65,75*unit))),spec['brand'].upper(),font=_font(brand_size,True,spec['brand']),fill=accent)
    # Reserve lower portion for infographic bullets, keeping title readable.
    max_title=round((46 if portrait else 55)*unit)
    if spec['kind']=='infographic':max_title=round(max_title*.78)
    font=_font(max_title,True,spec['title'])
    title_lines=_wrap(pen,spec['title'],font,int(text_width),2 if spec['kind']=='infographic' else 3)
    y=text_top
    for line in title_lines:
        pen.text((text_left,y),line,font=font,fill=white)
        y+=round(max_title*1.20)
    if spec['subtitle']:
        subfont=_font(max(14,round(20*unit)),text=spec['subtitle'])
        for line in _wrap(pen,spec['subtitle'],subfont,int(text_width),2):
            if y>text_bottom-45:break
            pen.text((text_left,y+round(7*unit)),line,font=subfont,fill=muted)
            y+=round(31*unit)
    if spec['kind']=='infographic':
        bullets=spec['bullets']
        available=max(0,text_bottom-y-round(24*unit))
        spacing=max(18,min(round(44*unit),int(available/max(1,len(bullets)))))
        bullet_font=_font(max(13,round(18*unit)),text=spec['title'])
        for i,item in enumerate(bullets):
            if y+spacing>text_bottom:break
            pen.ellipse((text_left,y+7*unit,text_left+13*unit,y+20*unit),fill=accent)
            line=_wrap(pen,item,bullet_font,int(text_width-30*unit),1)
            if line: pen.text((text_left+26*unit,y),line[0],font=bullet_font,fill=white)
            y+=spacing
    footer='OWNER-SUPPLIED VISUAL  •  PRIVATE RENDER' if asset_path else 'ORIGINAL CONTENT  •  PRIVATE RENDER'
    if asset_path and spec.get('asset_license')=='cc_by':
        footer='CC BY • CREDIT: '+spec.get('asset_attribution','Unspecified')
    footer_font=_font(max(10,round(11*unit)),text=footer)
    line=_wrap(pen,footer,footer_font,int(w-text_left-margin),1)
    pen.text((text_left,h-round(39*unit)),line[0] if line else '',font=footer_font,fill=muted)
    return base


def _run_ffmpeg(cmd, timeout=120):
    try:
        done=subprocess.run(cmd,capture_output=True,text=True,check=False,timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise StudioError('Animation rendering exceeded worker time limit') from exc
    if done.returncode:
        raise StudioError('FFmpeg animation rendering failed')


def render(plan, job_id, environ=None, asset_path=None):
    root=_output_dir(environ)
    ext='mp4' if plan['kind']=='animated_explainer' else 'png'
    name=f'altron_design_{job_id}.{ext}'
    target=root/name
    if target.exists():
        raise StudioError('Existing output requires owner reconciliation')
    if Image is None:
        raise StudioError('Pillow is not installed')
    with tempfile.TemporaryDirectory(dir=root,prefix='graphics-work-') as folder:
        work=Path(folder)
        partial=work/('render.'+ext)
        if plan['kind']!='animated_explainer':
            art=draw_card(plan,asset_path=asset_path)
            if plan.get('asset_license') == 'cc_by':
                metadata=PngImagePlugin.PngInfo()
                metadata.add_text('Credit',plan.get('asset_attribution',''))
                metadata.add_text('LicenseReference',plan.get('asset_license_ref',''))
                art.save(partial,'PNG',optimize=True,pnginfo=metadata)
            else:
                art.save(partial,'PNG',optimize=True)
            with Image.open(partial) as check:
                check.verify()
        else:
            if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
                raise StudioError('FFmpeg and FFprobe required for animated explainer')
            # Stream rasterized typography and motion scenes directly to FFmpeg.
            # Only trusted local fields are used; owner text cannot become commands.
            from . import motion_graphics
            render_plan={**plan,'palette_colors':PALETTES[plan['palette']]}
            motion_graphics.render_video(render_plan, partial, VIDEO_SIZES[plan['aspect']], fps=FPS)
            probe=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration',
                '-of','default=noprint_wrappers=1:nokey=1',str(partial)],capture_output=True,text=True,timeout=15)
            if probe.returncode or float(probe.stdout.strip())<=0:
                raise StudioError('Animation output could not be verified')
        if partial.stat().st_size < 100:
            raise StudioError('Renderer did not produce a valid file')
        with partial.open('rb') as file_handle:
            digest=hashlib.file_digest(file_handle,'sha256').hexdigest()
        os.replace(partial,target)
        try:target.chmod(0o600)
        except OSError:pass
        return {'output_file':name,'output_sha256':digest}


def claim(db):
    db.execute('BEGIN IMMEDIATE')
    row=db.execute("SELECT * FROM design_jobs WHERE state='QUEUED' ORDER BY id LIMIT 1").fetchone()
    if not row:
        return None
    db.execute("UPDATE design_jobs SET state='RUNNING',updated_at=? WHERE id=?",(stamp(),row['id']))
    return dict(row)


def recover_interrupted(db):
    db.execute("UPDATE design_jobs SET state='INTERRUPTED',error_code='WORKER_INTERRUPTED',updated_at=? WHERE state='RUNNING'",(stamp(),))


def process_one(database_factory, environ=None):
    with database_factory() as db:
        row=claim(db)
    if not row:
        return None
    try:
        plan=json.loads(row['spec_json'])
        # Parse serialized plan against the same input rules, preventing unsafe DB edits.
        plan=validate({**plan,'rights_checked':True})
        asset_path=None
        if 'asset_id' in plan:
            from . import visual_assets
            with database_factory() as db:
                asset_path=visual_assets.resolve(db,plan['asset_id'],environ,plan['asset_sha256'])
        result=render(plan,row['id'],environ,asset_path=asset_path)
        with database_factory() as db:
            db.execute("UPDATE design_jobs SET state='RENDERED',output_file=?,output_sha256=?,error_code='',updated_at=? WHERE id=? AND state='RUNNING'",
                (result['output_file'],result['output_sha256'],stamp(),row['id']))
    except Exception as exc:
        with database_factory() as db:
            db.execute("UPDATE design_jobs SET state='FAILED',error_code=?,updated_at=? WHERE id=? AND state='RUNNING'",
                (type(exc).__name__,stamp(),row['id']))
    return row['id']


def get_output(db, job_id, environ=None):
    row=db.execute('SELECT state,output_file,output_sha256 FROM design_jobs WHERE id=?',(job_id,)).fetchone()
    if not row or row['state']!='RENDERED':
        raise StudioError('Output not available')
    match=re.fullmatch(r'altron_design_([1-9][0-9]*)\.(png|mp4)',row['output_file'])
    if not match or int(match.group(1)) != job_id:
        raise StudioError('Invalid design output record')
    root=_output_dir(environ)
    path=root/row['output_file']
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
        raise StudioError('Output missing or unsafe')
    # Defend against tampered disk output before exposing through private preview.
    with path.open('rb') as fh:
        digest=hashlib.file_digest(fh,'sha256').hexdigest()
    if digest != row['output_sha256']:
        raise StudioError('Output integrity check failed')
    return path
