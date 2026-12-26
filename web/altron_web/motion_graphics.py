"""V17 offline 2D motion renderer with animated typography and scene transitions.

All text and artwork are created from owner-supplied content using Pillow. RGB
frames are streamed to a local FFmpeg process. No HTML, template code, external
images, requests, publishing, or user-controlled FFmpeg filter strings.
"""
from __future__ import annotations

import math
import shutil
import subprocess
import time
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None

TEMPLATES = ('cinematic', 'minimal', 'kinetic')
TEXT_EFFECTS = ('rise', 'slide', 'fade', 'typewriter')
CAMERA_MOTIONS = ('drift', 'push', 'none')
TRANSITIONS = ('crossfade', 'wipe', 'slide', 'cut')
MAX_FRAMES = 1350  # <=90 seconds at 15fps; V16's existing resource budget.
MAX_RENDER_SECONDS = 300


def smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0*x)


def _rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i+2], 16) for i in (1, 3, 5))


def _fit(draw, text, font, limit, max_lines=3):
    """Fit owner text without allowing it to cross canvas boundaries."""
    words = text.split()
    lines, current = [], ''
    for word in words:
        candidate = (current+' '+word).strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] <= limit:
            current = candidate
        else:
            if current:
                lines.append(current)
            # Character-bound clipping for unusually long words/URLs. Never
            # draw owner text beyond the canvas margin.
            if draw.textbbox((0,0),word,font=font)[2] > limit:
                word = word
                while word and draw.textbbox((0,0),word+'…',font=font)[2] > limit:
                    word = word[:-1]
                word = word+'…' if word else '…'
            current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(' '.join(lines)) < len(text):
        last = lines[-1]
        while last and draw.textbbox((0, 0), last+'…', font=font)[2] > limit:
            last = last[:-1]
        lines[-1] = last.rstrip()+'…'
    return lines


def _font(size, text='', bold=False):
    # Reuse V16 Hindi/English font fallback without duplicating fragile paths.
    from .graphics_studio import _font as installed_font
    return installed_font(size, bold=bold, text=text)


class MotionScene:
    def __init__(self, plan, slide, index, count, dimensions):
        if Image is None:
            raise RuntimeError('Pillow required')
        self.plan = plan
        self.index = index
        self.count = count
        self.w, self.h = dimensions
        w, h = dimensions
        self.margin = round(w*.074)
        self.unit = min(w, h)/540
        self.colors = [_rgb(c) for c in plan['palette_colors']]
        self.bg = self._background()
        self.title_layer = self._title(slide)
        self.subtitle_layer = self._subtitle(slide)

    def _background(self):
        w, h = self.w, self.h
        first, second, accent, white, muted = self.colors
        gradient = Image.new('RGB',(1,h))
        pix = gradient.load()
        for y in range(h):
            p=y/max(h-1,1)
            pix[0,y]=tuple(round(first[c]*(1-p)+second[c]*p) for c in range(3))
        img=gradient.resize((w,h))
        draw=ImageDraw.Draw(img)
        template=self.plan['template']
        if template=='cinematic':
            draw.ellipse((int(w*.62),-int(h*.27),int(w*1.13),int(h*.72)),outline=accent,width=max(2,round(self.unit*3)))
            draw.ellipse((int(w*.70),-int(h*.12),int(w*1.04),int(h*.56)),outline=muted,width=1)
            draw.rounded_rectangle((int(w*.68),int(h*.58),int(w*.96),int(h*.61)),radius=7,fill=accent)
        elif template=='kinetic':
            for j in range(5):
                x=round(w*(.62 + j*.08))
                draw.polygon([(x,0),(x+round(w*.08),0),(x-round(w*.04),h),(x-round(w*.12),h)],fill=second)
            draw.rectangle((0,round(h*.81),w,round(h*.82)),fill=accent)
        else:
            draw.line((self.margin,round(h*.19),w-self.margin,round(h*.19)),fill=accent,width=2)
            draw.line((self.margin,round(h*.82),w-self.margin,round(h*.82)),fill=muted,width=1)
        draw.text((self.margin,round(h*.085)),self.plan['brand'],font=_font(18*self.unit,self.plan['brand'],True),fill=accent)
        draw.text((w-self.margin-round(58*self.unit),round(h*.085)),f'{self.index+1:02d} / {self.count:02d}',font=_font(13*self.unit),fill=muted)
        return img

    def _title(self, slide):
        w, h = self.w, self.h
        layer=Image.new('RGBA',(w,h),(0,0,0,0))
        d=ImageDraw.Draw(layer)
        text=slide['title']
        font=_font((57 if w>h else 42)*self.unit,text,True)
        limit=min(round(w*.78),w-2*self.margin)
        y=round(h*(.29 if w>h else .34))
        for line in _fit(d,text,font,limit,3):
            d.text((self.margin,y),line,font=font,fill=(*self.colors[3],255))
            y+=round(68*self.unit if w>h else 54*self.unit)
        self.subtitle_y=min(y+round(22*self.unit),round(h*.77))
        return layer

    def _subtitle(self, slide):
        w,h=self.w,self.h
        layer=Image.new('RGBA',(w,h),(0,0,0,0))
        d=ImageDraw.Draw(layer)
        font=_font(22*self.unit,slide['subtitle'])
        y=self.subtitle_y
        for line in _fit(d,slide['subtitle'],font,min(round(w*.77),w-2*self.margin),3):
            d.text((self.margin,y),line,font=font,fill=(*self.colors[4],255))
            y+=round(31*self.unit)
        return layer

    def _text_motion(self, base, layer, progress, effect, lag=0.0):
        w,h=self.w,self.h
        t=smooth((progress-lag)/max(.01,.40-lag))
        if t<=0:
            return
        offset_x=offset_y=0
        if effect=='rise':
            offset_y=round((1-t)*h*.11)
        elif effect=='slide':
            offset_x=round((1-t)*w*.20)
        if effect=='typewriter':
            fraction=t
            # Crop from the left, revealing the actual raster text over time.
            visible=max(1,round(w*fraction))
            layer=layer.crop((0,0,visible,h))
        elif t<1:
            alpha=layer.getchannel('A').point(lambda p:round(p*t))
            layer=layer.copy()
            layer.putalpha(alpha)
        base.paste(layer,(offset_x,offset_y),layer)

    def frame(self, frame_index, frames_per_scene, fps):
        w,h=self.w,self.h
        progress=frame_index/max(frames_per_scene-1,1)
        base=self.bg.copy()
        d=ImageDraw.Draw(base)
        accent=self.colors[2]
        # Deterministic 2D motion on every scene, with no external assets.
        motion=self.plan['camera_motion']
        if motion!='none':
            shift=round((progress-.5)*w*(.07 if motion=='drift' else .035))
            radius=round(min(w,h)*(.17+(progress*.08 if motion=='push' else 0)))
            cx=round(w*.84)+shift;cy=round(h*.74)-round(progress*h*.08)
            d.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),outline=accent,width=max(2,round(self.unit*3)))
            d.ellipse((cx-7,cy-7,cx+7,cy+7),fill=accent)
        self._text_motion(base,self.title_layer,progress,self.plan['text_effect'])
        self._text_motion(base,self.subtitle_layer,progress,self.plan['text_effect'],lag=.17)
        bar_y=round(h*.91)
        d=ImageDraw.Draw(base)
        d.rounded_rectangle((self.margin,bar_y,w-self.margin,bar_y+max(3,round(4*self.unit))),radius=2,fill=self.colors[1])
        d.rounded_rectangle((self.margin,bar_y,self.margin+max(2,round((w-2*self.margin)*progress)),bar_y+max(3,round(4*self.unit))),radius=2,fill=accent)
        return base


def _transition(a, b, transition, blend):
    if transition=='cut':
        return a
    t=smooth(blend)
    w,h=a.size
    if transition=='crossfade':
        return Image.blend(a,b,t)
    result=a.copy()
    if transition=='wipe':
        limit=round(w*t)
        if limit:
            result.paste(b.crop((0,0,limit,h)),(0,0))
    elif transition=='slide':
        dx=round(w*t)
        result=Image.new('RGB',(w,h))
        result.paste(a,(-dx,0))
        result.paste(b,(w-dx,0))
    return result


def build_timeline(slide_count, per_slide, fps, duration=0.4, transition='crossfade'):
    segment_frames=max(1,round(per_slide*fps))
    overlap=0 if transition=='cut' or slide_count==1 or duration<=0 else min(segment_frames//3,max(1,round(duration*fps)))
    # Keep V16 total clip duration while drawing the outgoing scene into
    # the next scene's first overlap frames (no shortened output).
    starts=[i*segment_frames for i in range(slide_count)]
    total=slide_count*segment_frames
    if total>MAX_FRAMES:
        raise ValueError('Motion rendering resource budget exceeded')
    return segment_frames, overlap, starts, total


def render_video(plan, output_path: Path, dimensions, fps=15):
    """Stream original 2D animation frames to FFmpeg without buffering whole video."""
    if not shutil.which('ffmpeg'):
        raise RuntimeError('FFmpeg required for motion rendering')
    if Image is None:
        raise RuntimeError('Pillow required for motion rendering')
    if len(plan['slides'])<1 or len(plan['slides'])>6:
        raise ValueError('Invalid slides')
    width,height=dimensions
    if width<=0 or height<=0 or width%2 or height%2 or width*height>960*960:
        raise ValueError('Unsupported animation dimensions')
    transition=plan['transition']
    segment,overlap,starts,total=build_timeline(len(plan['slides']),plan['seconds_per_slide'],fps,plan['transition_duration'],transition)
    scenes=[MotionScene(plan,slide,i,len(plan['slides']),dimensions) for i,slide in enumerate(plan['slides'])]
    args=['ffmpeg','-hide_banner','-nostdin','-loglevel','error','-y',
          '-f','rawvideo','-pixel_format','rgb24','-video_size',f'{width}x{height}',
          '-framerate',str(fps),'-i','pipe:0','-an','-c:v','libx264',
          '-preset','ultrafast','-crf','25','-pix_fmt','yuv420p','-movflags','+faststart',str(output_path)]
    proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    started=time.monotonic()
    try:
        current=0
        for f in range(total):
            if time.monotonic()-started>MAX_RENDER_SECONDS:
                raise TimeoutError('Motion render time limit exceeded')
            while current+1<len(starts) and f>=starts[current+1]:
                current+=1
            local=f-starts[current]
            frame=scenes[current].frame(local,segment+overlap if current+1<len(scenes) else segment,fps)
            if overlap and current>0 and local<overlap:
                previous=scenes[current-1].frame(f-starts[current-1],segment+overlap,fps)
                frame=_transition(previous,frame,transition,(local+1)/overlap)
            if proc.stdin is None:
                raise RuntimeError('FFmpeg encoder input unavailable')
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        try:
            rc=proc.wait(timeout=max(1,int(MAX_RENDER_SECONDS-(time.monotonic()-started))))
        except subprocess.TimeoutExpired as e:
            raise RuntimeError('FFmpeg encoder timeout') from e
        if rc!=0 or not output_path.is_file() or output_path.stat().st_size<100:
            raise RuntimeError('Motion renderer failed to produce MP4')
        return {'frames':total,'fps':fps,'duration':total/fps,'template':plan['template']}
    except (BrokenPipeError, OSError, TimeoutError) as exc:
        raise RuntimeError('Motion rendering failed safely') from exc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdin is not None and not proc.stdin.closed:
            proc.stdin.close()
