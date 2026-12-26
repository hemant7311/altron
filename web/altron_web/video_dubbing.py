"""V13: offline, consent-gated subtitle-to-voice dubbing for *local* authorized videos.

A translated UTF-8 SRT is supplied by the owner. No ASR, translation, voice
cloning, remote API, remote media download, or external publication occurs.
An offline eSpeak voice is rendered per subtitle and laid onto a timestamped
PCM timeline, then FFmpeg mixes it with the original soundtrack (optional).
Output and audit records stay private. No fixed source video duration cap.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import wave
from datetime import datetime, timezone
from pathlib import Path

from . import video_editor, voice_quality
from .media_tools import inspect_local_video


class DubbingError(ValueError):
    pass


LANGUAGES = {'en': 'English', 'hi': 'Hindi'}
SAMPLE_RATE = 16_000
MAX_CUES = 5_000  # Worker safety bound, NOT a video-duration bound.
TIME_PATTERN = re.compile(r'^(\d{2,}):(\d{2}):(\d{2}),(\d{3})$')
SRT_TIMING = re.compile(r'^(.+?)\s+-->\s+(.+?)(?:\s+.*)?$')


def stamp():
    return datetime.now(timezone.utc).isoformat()


def install(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS dubbing_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            spec_json TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('QUEUED','RUNNING','RENDERED','FAILED','INTERRUPTED')),
            result_name TEXT NOT NULL DEFAULT '',
            result_sha256 TEXT NOT NULL DEFAULT '',
            result_duration REAL,
            error_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS dubbing_jobs_state ON dubbing_jobs(state,id);
        CREATE INDEX IF NOT EXISTS dubbing_jobs_fingerprint ON dubbing_jobs(fingerprint,state);
    ''')


def capabilities():
    return {
        'offline_tts_available': bool(shutil.which('espeak') or shutil.which('espeak-ng')),
        'ffmpeg_available': bool(shutil.which('ffmpeg') and shutil.which('ffprobe')),
        'languages': LANGUAGES,
        'automatic_transcription': False,
        'automatic_translation': False,
        'requires_owner_translated_srt': True,
        'external_action': False,
        'piper_available': bool(shutil.which('piper')),
        'piper_voices': voice_quality.available_voices(),
        'sync_modes': ['trim', 'fit', 'strict'],
    }


def _time_ms(value):
    match = TIME_PATTERN.fullmatch(value.strip())
    if not match:
        raise DubbingError('SRT timestamps must use HH:MM:SS,mmm')
    h, m, s, ms = map(int, match.groups())
    if m > 59 or s > 59:
        raise DubbingError('Invalid SRT timestamp')
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def parse_srt(data, duration):
    """Strict SRT parser. Reject overlapping dialogue, malformed timestamps, and oversized cues."""
    if not isinstance(data,str) or not data.strip() or '\x00' in data:
        raise DubbingError('Valid UTF-8 subtitles required')
    data = data.lstrip('\ufeff').replace('\r\n','\n').replace('\r','\n')
    cues=[]
    previous_end=0
    for block in re.split(r'\n\s*\n', data.strip()):
        lines = [line.strip() for line in block.split('\n')]
        if len(lines) < 2:
            raise DubbingError('Malformed subtitle cue')
        if lines[0].isdecimal():
            lines = lines[1:]
        if len(lines) < 2:
            raise DubbingError('Subtitle timing or text missing')
        mt=SRT_TIMING.match(lines[0])
        if not mt:
            raise DubbingError('Invalid subtitle timing')
        start = _time_ms(mt.group(1))
        end = _time_ms(mt.group(2))
        text = ' '.join(lines[1:]).strip()
        if not text or len(text)>700 or any(ord(c)<32 for c in text):
            raise DubbingError('Subtitle text must be non-empty plain text (max 700 characters)')
        if start < previous_end:
            raise DubbingError('Overlapping subtitles require manual timing correction')
        if end <= start or end / 1000 > duration + 0.1:
            raise DubbingError('Subtitle timestamps exceed source video duration')
        cues.append({'start_ms':start,'end_ms':end,'text':text})
        previous_end=end
        if len(cues)>MAX_CUES:
            raise DubbingError('Too many cues for a single dubbing worker job')
    if not cues:
        raise DubbingError('Subtitles must include speech cues')
    return cues


def validate(spec, environ=None):
    if not isinstance(spec,dict) or set(spec) - {'video_file','subtitles_file','language','original_audio_gain','speech_rate','rights_checked',
                                               'voice_engine','voice_id','sync_mode','narration_gain'}:
        raise DubbingError('Unsupported dubbing fields')
    if spec.get('rights_checked') is not True:
        raise DubbingError('Confirm you own or have permission to edit and dub these files')
    language=spec.get('language')
    if language not in LANGUAGES:
        raise DubbingError('Supported dubbing voices are English and Hindi')
    gain=spec.get('original_audio_gain',0.12)
    if isinstance(gain,bool) or not isinstance(gain,(float,int)) or not math.isfinite(gain) or not 0<=gain<=1:
        raise DubbingError('Original audio gain must be between 0 and 1')
    rate=spec.get('speech_rate',150)
    if isinstance(rate,bool) or not isinstance(rate,int) or not 110<=rate<=210:
        raise DubbingError('Speech rate must be an integer between 110 and 210')
    engine = spec.get('voice_engine', 'espeak')
    if engine not in ('espeak', 'piper'):
        raise DubbingError('Unknown voice engine')
    voice_id = spec.get('voice_id', '')
    if not isinstance(voice_id, str) or (engine == 'espeak' and voice_id):
        raise DubbingError('Voice selection is invalid for selected engine')
    sync_mode = spec.get('sync_mode', 'trim')
    if sync_mode not in ('trim', 'fit', 'strict'):
        raise DubbingError('Unknown audio synchronization mode')
    narration_gain = spec.get('narration_gain', 1.0)
    if isinstance(narration_gain, bool) or not isinstance(narration_gain, (float, int)) or not math.isfinite(narration_gain) or not 0.5 <= narration_gain <= 2.0:
        raise DubbingError('Narration gain must be between 0.5 and 2.0')
    try:
        voice_meta = voice_quality.voice_metadata(voice_id, language, environ) if engine == 'piper' else {}
    except voice_quality.VoiceError as exc:
        raise DubbingError(str(exc)) from exc
    try:
        video=video_editor._asset(spec.get('video_file'),{'.mp4'},environ)
        srt=video_editor._srt_file(spec.get('subtitles_file'),environ)
        info=inspect_local_video(video,video_editor._media_dir(environ))
        text=srt.read_text(encoding='utf-8-sig')
    except (OSError,ValueError,RuntimeError,UnicodeDecodeError) as exc:
        raise DubbingError('Authorized video or UTF-8 subtitle file invalid') from exc
    cues=parse_srt(text,info['duration_seconds'])
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise DubbingError('FFmpeg/FFprobe required')
    if engine == 'espeak' and not (shutil.which('espeak') or shutil.which('espeak-ng')):
        raise DubbingError('Offline eSpeak TTS engine required')
    return {
        'video_file':video.name, 'subtitles_file':srt.name,
        'language':language,'original_audio_gain':float(gain),'speech_rate':rate,
        'video_sha256':video_editor._sha256(video),
        'srt_sha256':video_editor._sha256(srt),
        'duration':round(info['duration_seconds'],3),
        'source_has_audio':info['audio_present'],
        'cue_count':len(cues),
        'voice_engine':engine, 'voice_id':voice_id, 'voice_meta':voice_meta,
        'sync_mode':sync_mode, 'narration_gain':float(narration_gain),
    }


def create(db,spec,environ=None):
    plan=validate(spec,environ)
    canonical=json.dumps(plan,sort_keys=True,separators=(',',':'))
    digest=hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    exists=db.execute('''SELECT id,state FROM dubbing_jobs WHERE fingerprint=?
                   AND state IN ('QUEUED','RUNNING','RENDERED') LIMIT 1''',(digest,)).fetchone()
    if exists:
        raise DubbingError(f'Duplicate dubbing job already exists: #{exists["id"]} ({exists["state"]})')
    t=stamp()
    cur=db.execute('''INSERT INTO dubbing_jobs (spec_json,fingerprint,state,created_at,updated_at)
          VALUES (?,?,'QUEUED',?,?)''',(canonical,digest,t,t))
    return {'id':cur.lastrowid,'state':'QUEUED','external_action':False,'cue_count':plan['cue_count']}


def list_jobs(db):
    return [dict(r) for r in db.execute('''SELECT id,state,result_name,result_sha256,result_duration,error_code,
                 created_at,updated_at FROM dubbing_jobs ORDER BY id DESC LIMIT 100''')]


def _silence(wav, frame_count):
    while frame_count>0:
        frames=min(frame_count, 64_000)
        wav.writeframesraw(b'\x00\x00'*frames)
        frame_count-=frames


def _speak_cue(text,lang,rate,temp,sequence,timeout,engine="espeak",voice_id="",environ=None):
    executable=shutil.which('espeak-ng') or shutil.which('espeak')
    if engine == 'espeak' and executable is None:
        raise DubbingError('Offline speech engine unavailable')
    input_file=temp / f'cue_{sequence}.txt'
    output=temp / f'cue_{sequence}.wav'
    normalized=temp / f'cue_{sequence}_pcm.wav'
    input_file.write_text(text,encoding='utf-8')
    try:
        # Never call a shell. Speech content stays in a private text file.
        if engine == 'piper':
            try:
                voice_quality.synthesize(text, voice_id, lang, rate, output, timeout, environ)
            except voice_quality.VoiceError as exc:
                raise DubbingError(str(exc)) from exc
        else:
            done=subprocess.run([executable,'-v',lang,'-s',str(rate),'-w',str(output),'-f',str(input_file)],
                                capture_output=True,timeout=min(timeout,45),check=False)
            if done.returncode!=0 or not output.is_file():
                raise DubbingError('Offline TTS failed (language voice may be unavailable)')
        done=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-v','error','-xerror','-y',
                             '-i',str(output),'-ac','1','-ar',str(SAMPLE_RATE),'-c:a','pcm_s16le',str(normalized)],
                            capture_output=True,timeout=min(timeout,45),check=False)
        if done.returncode!=0 or not normalized.is_file():
            raise DubbingError('Unable to normalize offline TTS audio')
        return normalized
    finally:
        input_file.unlink(missing_ok=True)
        output.unlink(missing_ok=True)


def _voice_timeline(cues, lang, rate, duration, output, temp, timeout,
                    engine="espeak", voice_id="", sync_mode="trim", environ=None):
    """Stream silence and speech at SRT timestamps (no full-length audio in RAM)."""
    total_frames=round(duration*SAMPLE_RATE)
    written=0
    with wave.open(str(output),'wb') as timeline:
        timeline.setnchannels(1)
        timeline.setsampwidth(2)
        timeline.setframerate(SAMPLE_RATE)
        for seq,cue in enumerate(cues,1):
            start=round(cue['start_ms']*SAMPLE_RATE/1000)
            end=min(total_frames,round(cue['end_ms']*SAMPLE_RATE/1000))
            if end<=start or start<written:
                raise DubbingError('Invalid or overlapping SRT cue timing')
            _silence(timeline,start-written)
            written=start
            spoken=_speak_cue(cue['text'],lang,rate,temp,seq,timeout,engine,voice_id,environ)
            processed = None
            try:
                with wave.open(str(spoken),'rb') as probe:
                    original_frames = probe.getnframes()
                slot_frames = end - written
                if original_frames > slot_frames:
                    if sync_mode == 'strict':
                        raise DubbingError('Spoken cue is longer than its SRT time window')
                    if sync_mode == 'fit':
                        tempo = (original_frames / slot_frames) * 1.025
                        if tempo > 4.0:
                            raise DubbingError('Cue cannot fit in its time window without excessive speeding')
                        processed = temp / f'cue_{seq}_fitted.wav'
                        command = ['ffmpeg','-hide_banner','-nostdin','-v','error','-xerror','-y',
                                   '-i',str(spoken),'-af',f'atempo={tempo:.5f}',
                                   '-ac','1','-ar',str(SAMPLE_RATE),'-c:a','pcm_s16le',str(processed)]
                        try:
                            fit = subprocess.run(command,capture_output=True,timeout=min(timeout,45),check=False)
                        except subprocess.TimeoutExpired as exc:
                            raise DubbingError('Cue synchronization timed out') from exc
                        if fit.returncode or not processed.is_file():
                            raise DubbingError('Unable to fit speech into subtitle timing')
                with wave.open(str(processed or spoken),'rb') as speech:
                    if (speech.getnchannels(),speech.getsampwidth(),speech.getframerate()) != (1,2,SAMPLE_RATE):
                        raise DubbingError('Unexpected TTS PCM format')
                    remaining=end-written
                    while remaining:
                        chunk=speech.readframes(min(32_000,remaining))
                        if not chunk:
                            break
                        count=len(chunk)//2
                        timeline.writeframesraw(chunk)
                        remaining-=count
                        written+=count
            finally:
                spoken.unlink(missing_ok=True)
                if processed is not None:
                    processed.unlink(missing_ok=True)
        _silence(timeline,total_frames-written)
    return output


def render(plan,job_id,environ=None):
    root=video_editor._output_dir(environ)
    target=root / f'altron_dub_{job_id}.mp4'
    partial=root / f'altron_dub_{job_id}.partial.mp4'
    if target.exists():
        raise DubbingError('Existing dubbed output requires manual reconciliation')
    partial.unlink(missing_ok=True)
    video=video_editor._asset(plan['video_file'],{'.mp4'},environ)
    srt=video_editor._srt_file(plan['subtitles_file'],environ)
    text=srt.read_text(encoding='utf-8-sig')
    cues=parse_srt(text,plan['duration'])
    with tempfile.TemporaryDirectory(prefix='altron-dub-',dir=root) as tmp:
        temp=Path(tmp)
        voice=_voice_timeline(cues,plan['language'],plan['speech_rate'],plan['duration'],temp/'voice.wav',temp,
                              video_editor._timeout(environ),plan['voice_engine'],plan['voice_id'],
                              plan['sync_mode'],environ)
        args=['ffmpeg','-hide_banner','-nostdin','-v','error','-xerror','-y',
              '-i',str(video),'-i',str(voice),'-i',str(srt),'-map','0:v:0']
        if plan['original_audio_gain']>0 and plan['source_has_audio']:
            args+=['-filter_complex',f"[0:a:0]volume={plan['original_audio_gain']:.4f}[original];"
                   f"[1:a:0]volume={plan['narration_gain']:.4f}[spoken];"
                   f"[original][spoken]amix=inputs=2:duration=longest:dropout_transition=0,alimiter=limit=0.95[a]",'-map','[a]']
        else:
            args+=['-filter_complex',f"[1:a:0]volume={plan['narration_gain']:.4f},alimiter=limit=0.95[a]",'-map','[a]']
        args+=['-map','2:s:0','-c:v','copy','-c:a','aac','-b:a','160k',
               '-c:s','mov_text','-t',str(plan['duration']),'-movflags','+faststart',
               '-f','mp4',str(partial)]
        try:
            done=subprocess.run(args,capture_output=True,timeout=video_editor._timeout(environ),check=False)
            if done.returncode!=0 or not partial.exists() or partial.stat().st_size<500:
                raise DubbingError('FFmpeg dubbing render failed')
            info=inspect_local_video(partial,root)
            if not info['audio_present'] or abs(info['duration_seconds']-plan['duration'])>0.4:
                raise DubbingError('Dubbed output audio or duration verification failed')
            os.replace(partial,target)
            try: target.chmod(0o600)
            except OSError:pass
            return {'filename':target.name,'sha256':video_editor._sha256(target),'duration':info['duration_seconds']}
        except subprocess.TimeoutExpired as exc:
            raise DubbingError('Dubbing rendering exceeded worker timeout') from exc
        finally:
            partial.unlink(missing_ok=True)


def claim(db):
    db.execute('BEGIN IMMEDIATE')
    row=db.execute("SELECT * FROM dubbing_jobs WHERE state='QUEUED' ORDER BY id LIMIT 1").fetchone()
    if not row:return None
    db.execute("UPDATE dubbing_jobs SET state='RUNNING',updated_at=? WHERE id=?",(stamp(),row['id']))
    return dict(row)


def recover_interrupted(db):
    db.execute("UPDATE dubbing_jobs SET state='INTERRUPTED',error_code='WORKER_INTERRUPTED',updated_at=? WHERE state='RUNNING'",(stamp(),))


def process_one(database_factory,environ=None):
    with database_factory() as db:
        row=claim(db)
    if row is None:return None
    try:
        plan=json.loads(row['spec_json'])
        fresh=validate({'video_file':plan['video_file'],'subtitles_file':plan['subtitles_file'],
                        'language':plan['language'],'original_audio_gain':plan['original_audio_gain'],
                        'speech_rate':plan['speech_rate'],'rights_checked':True,
                        'voice_engine':plan['voice_engine'],'voice_id':plan['voice_id'],
                        'sync_mode':plan['sync_mode'],'narration_gain':plan['narration_gain']},environ)
        if fresh!=plan:
            raise DubbingError('Media or subtitle content changed since dubbing was queued')
        output=render(fresh,row['id'],environ)
        with database_factory() as db:
            db.execute('''UPDATE dubbing_jobs SET state='RENDERED',result_name=?,result_sha256=?,
                         result_duration=?,error_code='',updated_at=? WHERE id=? AND state='RUNNING' ''',
                       (output['filename'],output['sha256'],output['duration'],stamp(),row['id']))
    except Exception as exc:
        with database_factory() as db:
            db.execute("UPDATE dubbing_jobs SET state='FAILED',error_code=?,updated_at=? WHERE id=? AND state='RUNNING'",
                       (type(exc).__name__,stamp(),row['id']))
    return row['id']


def get_output(db,job_id,environ=None):
    row=db.execute('SELECT state,result_name FROM dubbing_jobs WHERE id=?',(job_id,)).fetchone()
    if not row or row['state']!='RENDERED':
        raise DubbingError('Dubbed video not available')
    name=row['result_name']
    if not re.fullmatch(r'altron_dub_[0-9]+\.mp4',name):
        raise DubbingError('Unsafe video record')
    dest=video_editor._output_dir(environ)/name
    if dest.is_symlink() or not dest.is_file() or not dest.resolve().is_relative_to(video_editor._output_dir(environ)):
        raise DubbingError('Missing or unsafe dubbed video')
    return dest
