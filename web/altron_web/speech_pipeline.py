"""V14 local-only, owner-reviewed speech recognition / subtitle translation.

Optional offline backends: faster-whisper with an administrator-provided LOCAL model,
and Argos Translate with installed language packs. No model downloads, cloud
calls, public posts, dubbing without review, or provider-success simulations.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import video_editor, video_dubbing
from .media_tools import inspect_local_video

LANGUAGES = {'en': 'English', 'hi': 'Hindi'}
MAX_SEGMENTS = 5_000  # worker resource safety, not a video duration cap
MAX_SEGMENT_CHARS = 700


class SpeechError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def install(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS speech_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            spec_json TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN
              ('QUEUED','RUNNING','READY_FOR_REVIEW','APPROVED','FAILED','INTERRUPTED')),
            detected_language TEXT NOT NULL DEFAULT '',
            engine TEXT NOT NULL DEFAULT '',
            source_srt TEXT NOT NULL DEFAULT '',
            target_srt TEXT NOT NULL DEFAULT '',
            source_sha256 TEXT NOT NULL DEFAULT '',
            target_sha256 TEXT NOT NULL DEFAULT '',
            approved_srt TEXT NOT NULL DEFAULT '',
            cue_count INTEGER NOT NULL DEFAULT 0,
            error_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS speech_jobs_states ON speech_jobs(state,id);
        CREATE INDEX IF NOT EXISTS speech_jobs_fingerprint ON speech_jobs(fingerprint,state);
    ''')


def _model_dir(environ=None):
    env = os.environ if environ is None else environ
    configured = env.get('ALTRON_WHISPER_MODEL_DIR', '')
    if not configured:
        return None
    folder = Path(configured).expanduser().resolve()
    if not folder.is_dir() or not all((folder / item).is_file() for item in ('model.bin','config.json','tokenizer.json')):
        return None
    return folder


def _has_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _argos_directions():
    if not _has_module('argostranslate'):
        return []
    try:
        from argostranslate import settings, translate
        if settings.model_provider != settings.ModelProvider.OPENNMT:
            return []  # Cloud providers are forbidden in this local-only pipeline.
        installed = {lang.code: lang for lang in translate.get_installed_languages()}
        return [f'{src}-{tgt}' for src in LANGUAGES for tgt in LANGUAGES
                if src != tgt and src in installed and tgt in installed and
                installed[src].get_translation(installed[tgt]) is not None]
    except Exception:
        return []


def capabilities(environ=None):
    return {
        'ffprobe_available': bool(shutil.which('ffprobe')),
        'whisper_library_installed': _has_module('faster_whisper'),
        'whisper_local_model_configured': _model_dir(environ) is not None,
        'automatic_transcription_ready': _has_module('faster_whisper') and _model_dir(environ) is not None,
        'argos_library_installed': _has_module('argostranslate'),
        'argos_installed_directions': _argos_directions(),
        'languages': LANGUAGES,
        'cloud_requests': False,
        'owner_review_required': True,
        'model_downloads_automatic': False,
    }


def validate(spec, environ=None):
    if not isinstance(spec, dict) or set(spec) - {'video_file','source_language','target_language','rights_checked'}:
        raise SpeechError('Unsupported speech recognition fields')
    if spec.get('rights_checked') is not True:
        raise SpeechError('Confirm you own or have permission to transcribe and translate this video')
    source = spec.get('source_language', 'auto')
    target = spec.get('target_language')
    if source not in ('auto','en','hi') or target not in LANGUAGES:
        raise SpeechError('Supported recognition/translation languages: Hindi and English')
    model = _model_dir(environ)
    if not model or not _has_module('faster_whisper'):
        raise SpeechError('Offline speech model unavailable: install faster-whisper and configure ALTRON_WHISPER_MODEL_DIR')
    try:
        video = video_editor._asset(spec.get('video_file'), {'.mp4'}, environ)
        info = inspect_local_video(video, video_editor._media_dir(environ))
    except (OSError, RuntimeError, ValueError) as exc:
        raise SpeechError('A valid authorized MP4 video is required') from exc
    if not info['audio_present']:
        raise SpeechError('Video contains no audio to transcribe')
    return {'video_file':video.name,
            'video_sha256':video_editor._sha256(video),
            'source_language':source,'target_language':target,
            'duration':round(info['duration_seconds'],3),
            'model_dir':str(model)}


def create(db, spec, environ=None):
    plan = validate(spec,environ)
    encoded = json.dumps(plan,sort_keys=True,separators=(',',':'))
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    existing = db.execute("SELECT id,state FROM speech_jobs WHERE fingerprint=? AND state IN ('QUEUED','RUNNING','READY_FOR_REVIEW','APPROVED')",
                          (digest,)).fetchone()
    if existing:
        raise SpeechError(f'Duplicate speech job #{existing["id"]} ({existing["state"]})')
    stamp = _now()
    cur = db.execute("INSERT INTO speech_jobs (spec_json,fingerprint,state,created_at,updated_at) VALUES (?,?,'QUEUED',?,?)",
                     (encoded,digest,stamp,stamp))
    return {'id':cur.lastrowid,'state':'QUEUED','external_action':False}


def list_jobs(db):
    rows=[]
    for row in db.execute('''SELECT id,state,detected_language,engine,cue_count,
        source_srt,target_srt,approved_srt,error_code,created_at,updated_at,spec_json
        FROM speech_jobs ORDER BY id DESC LIMIT 100'''):
        item=dict(row)
        spec=json.loads(item.pop('spec_json'))
        item['video_file']=spec['video_file']
        item['target_language']=spec['target_language']
        rows.append(item)
    return rows


def _format_ms(value):
    ms = int(round(value))
    hours, remainder = divmod(ms, 3600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}'


def normalize_segments(segments, duration):
    """Fail closed on invalid timing/hallucinated or oversized ASR output."""
    if not isinstance(segments,(tuple,list)) or len(segments) > MAX_SEGMENTS:
        raise SpeechError('Too many recognized speech segments')
    out = []
    previous_end = 0
    for segment in segments:
        try:
            start = round(float(segment['start']) * 1000)
            end = round(float(segment['end']) * 1000)
            text = str(segment['text']).strip()
        except (TypeError,ValueError,KeyError,OverflowError) as exc:
            raise SpeechError('Invalid recognition segment') from exc
        # Enforce monotonic timestamps. Real ASR can produce tiny overlaps.
        start = max(start,previous_end)
        end = min(end,round(duration*1000))
        if not text or len(text) > MAX_SEGMENT_CHARS or '\x00' in text or any(ord(c)<32 for c in text):
            raise SpeechError('Invalid recognized caption text')
        if start < 0 or end <= start:
            raise SpeechError('Invalid or overlapping recognition timestamps')
        out.append({'start_ms':start,'end_ms':end,'text':text})
        previous_end = end
    if not out:
        raise SpeechError('No speech recognized; no subtitles generated')
    return out


def make_srt(cues):
    return '\n\n'.join(f"{i}\n{_format_ms(cue['start_ms'])} --> {_format_ms(cue['end_ms'])}\n{cue['text']}"
                      for i,cue in enumerate(cues,1)) + '\n'


def _load_model(plan):
    from faster_whisper import WhisperModel
    # Explicit directory + local_files_only prevents automatic model downloads.
    return WhisperModel(plan['model_dir'], device='cpu', compute_type='int8', local_files_only=True)


def _recognize(plan, video):
    """Run actual local ML recognition; no fake transcript fallback."""
    model = _load_model(plan)
    language = None if plan['source_language']=='auto' else plan['source_language']
    streamed,info = model.transcribe(str(video), language=language, task='transcribe',
                                     beam_size=3, vad_filter=True)
    source = getattr(info,'language',None)
    if source not in LANGUAGES:
        raise SpeechError('Detected language is not Hindi or English')
    original = normalize_segments([{'start':s.start,'end':s.end,'text':s.text} for s in streamed],plan['duration'])
    if plan['source_language']!='auto' and source!=plan['source_language']:
        raise SpeechError('Detected source language differs from requested language')
    return model,source,original


def _translate_segments(model,plan,video,source,original):
    target=plan['target_language']
    if target == source:
        return original, 'UNCHANGED'
    # Prefer real locally installed Argos language packs; no network install.
    if f'{source}-{target}' in _argos_directions():
        from argostranslate import settings, translate
        if settings.model_provider != settings.ModelProvider.OPENNMT:
            raise SpeechError('Non-local Argos providers are not allowed')
        translated=[]
        for cue in original:
            result=translate.translate(cue['text'], source, target).strip()
            if not result or len(result)>MAX_SEGMENT_CHARS or any(ord(c)<32 for c in result):
                raise SpeechError('Translation model returned invalid text')
            translated.append({**cue,'text':result})
        return translated, 'ARGOS_LOCAL'
    # Whisper can directly translate non-English spoken audio INTO English.
    if target=='en' and source!='en':
        streamed,info=model.transcribe(str(video),language=source,task='translate',beam_size=3,vad_filter=True)
        target_cues=normalize_segments([{'start':s.start,'end':s.end,'text':s.text} for s in streamed],plan['duration'])
        return target_cues,'WHISPER_SPEECH_TO_ENGLISH'
    raise SpeechError('Hindi translation requires an installed offline Argos en-hi language pack')


def _private_srt_path(job_id,kind,environ=None):
    if kind not in ('source','target'):
        raise SpeechError('Unsupported subtitle type')
    return video_editor._output_dir(environ) / f'altron_asr_{int(job_id)}_{kind}.srt'


def _write_subtitles(path,content):
    with path.open('x',encoding='utf-8',newline='\n') as file:
        file.write(content)
    path.chmod(0o600)
    return video_editor._sha256(path)


def _run_recognition(plan,job_id,environ=None):
    video=video_editor._asset(plan['video_file'],{'.mp4'},environ)
    # SHA check happens immediately before loading models or using private audio.
    if video_editor._sha256(video) != plan['video_sha256']:
        raise SpeechError('Source media changed after job was queued')
    if str(_model_dir(environ))!=plan['model_dir']:
        raise SpeechError('Configured offline model changed since job was queued')
    model,source,original=_recognize(plan,video)
    target,translator=_translate_segments(model,plan,video,source,original)
    if video_editor._sha256(video)!=plan['video_sha256']:
        raise SpeechError('Source media changed during speech recognition')
    # Validate generated SRT through the exact parser used by V13 dubbing.
    source_content=make_srt(original)
    target_content=make_srt(target)
    video_dubbing.parse_srt(source_content,plan['duration'])
    video_dubbing.parse_srt(target_content,plan['duration'])
    src=_private_srt_path(job_id,'source',environ)
    dst=_private_srt_path(job_id,'target',environ)
    if src.exists() or dst.exists():
        raise SpeechError('Speech output already exists; reconcile interrupted job before retrying')
    try:
        src_hash=_write_subtitles(src,source_content)
        dst_hash=_write_subtitles(dst,target_content)
    except Exception:
        src.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
        raise
    return {'source_language':source,'translator':translator,'source_hash':src_hash,
            'target_hash':dst_hash,'source_name':src.name,'target_name':dst.name,
            'cue_count':len(target)}


def claim(db):
    db.execute('BEGIN IMMEDIATE')
    row=db.execute("SELECT * FROM speech_jobs WHERE state='QUEUED' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        return None
    db.execute("UPDATE speech_jobs SET state='RUNNING',updated_at=? WHERE id=?",(_now(),row['id']))
    return dict(row)


def recover_interrupted(db):
    db.execute("UPDATE speech_jobs SET state='INTERRUPTED',error_code='WORKER_INTERRUPTED',updated_at=? WHERE state='RUNNING'",
               (_now(),))


def process_one(database_factory,environ=None):
    with database_factory() as db:
        row=claim(db)
    if row is None:
        return None
    try:
        plan=json.loads(row['spec_json'])
        current=validate({'video_file':plan['video_file'],'source_language':plan['source_language'],
                          'target_language':plan['target_language'],'rights_checked':True},environ)
        if plan!=current:
            raise SpeechError('Video/model metadata changed after queueing')
        result=_run_recognition(plan,row['id'],environ)
        with database_factory() as db:
            db.execute('''UPDATE speech_jobs SET state='READY_FOR_REVIEW',detected_language=?,
                    engine=?,source_srt=?,target_srt=?,source_sha256=?,target_sha256=?,cue_count=?,
                    error_code='',updated_at=? WHERE id=? AND state='RUNNING' ''',
                (result['source_language'],'FASTER_WHISPER+'+result['translator'],
                 result['source_name'],result['target_name'],result['source_hash'],
                 result['target_hash'],result['cue_count'],_now(),row['id']))
    except Exception as exc:
        with database_factory() as db:
            db.execute("UPDATE speech_jobs SET state='FAILED',error_code=?,updated_at=? WHERE id=? AND state='RUNNING'",
                       (type(exc).__name__,_now(),row['id']))
    return row['id']


def _result_file(row,kind,environ=None):
    if row['state'] not in ('READY_FOR_REVIEW','APPROVED'):
        raise SpeechError('Subtitles not ready for review')
    name=row['source_srt'] if kind=='source' else row['target_srt']
    digest=row['source_sha256'] if kind=='source' else row['target_sha256']
    expected=f'altron_asr_{row["id"]}_{kind}.srt'
    if name!=expected:
        raise SpeechError('Unexpected subtitle file name')
    path=_private_srt_path(row['id'],kind,environ)
    if path.is_symlink() or not path.is_file() or video_editor._sha256(path)!=digest:
        raise SpeechError('Subtitle output missing or modified')
    return path


def get_subtitles(db,job_id,kind,environ=None):
    if kind not in ('source','target'):
        raise SpeechError('Invalid subtitle kind')
    row=db.execute('SELECT * FROM speech_jobs WHERE id=?',(job_id,)).fetchone()
    if row is None:
        raise SpeechError('Unknown transcription job')
    return _result_file(row,kind,environ)


def approve(db,job_id,*,transcript_checked=False,translation_checked=False,rights_checked=False,environ=None):
    if not (transcript_checked and translation_checked and rights_checked):
        raise SpeechError('Review both subtitle files and confirm rights before approval')
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    row=db.execute('SELECT * FROM speech_jobs WHERE id=?',(job_id,)).fetchone()
    if row is None or row['state']!='READY_FOR_REVIEW':
        raise SpeechError('Only a ready, unapproved transcription can be approved')
    original=_result_file(row,'source',environ)
    result=_result_file(row,'target',environ)
    plan=json.loads(row['spec_json'])
    video=video_editor._asset(plan['video_file'],{'.mp4'},environ)
    if video_editor._sha256(video)!=plan['video_sha256']:
        raise SpeechError('Original media changed after transcription')
    # Export only after explicit review. This SRT is then usable by V13 dubbing.
    media=video_editor._media_dir(environ)
    dest=media / f'altron_reviewed_{job_id}.srt'
    if dest.exists() or dest.is_symlink():
        raise SpeechError('Reviewed subtitle filename is already in use')
    try:
        with dest.open('xb') as out, result.open('rb') as source:
            shutil.copyfileobj(source,out,64*1024)
        dest.chmod(0o600)
        db.execute("UPDATE speech_jobs SET state='APPROVED',approved_srt=?,updated_at=? WHERE id=? AND state='READY_FOR_REVIEW'",
                   (dest.name,_now(),job_id))
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return {'id':job_id,'state':'APPROVED','approved_srt':dest.name,
            'dubbing_language':plan['target_language'],'video_file':plan['video_file'],'external_action':False}
