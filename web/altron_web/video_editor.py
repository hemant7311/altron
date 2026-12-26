"""V12: local-only FFmpeg video editor with private assets and durable jobs.

No URLs or downloads, no arbitrary commands, no third-party sends. Rendering is
separate from the HTTP request and only performed by an opt-in local worker.
Unknown/interrupted renders require explicit owner re-queue as a fresh job.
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
from datetime import datetime, timezone
from pathlib import Path

from .media_tools import inspect_local_video


class EditorError(ValueError):
    pass


FILE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:mp4|srt)$', re.I)
ASPECT = {'original': None, '16:9': (1280, 720), '9:16': (720, 1280), '1:1': (1080, 1080)}
MAX_ASSET_BYTES = 2 * 1024**3  # Storage/resource cap, not a video-duration limit
MAX_SUBTITLE_BYTES = 1024**2


def stamp():
    return datetime.now(timezone.utc).isoformat()


def install(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS media_edits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        spec_json TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN
          ('QUEUED','RUNNING','RENDERED','FAILED','INTERRUPTED')),
        result_name TEXT NOT NULL DEFAULT '',
        result_sha256 TEXT NOT NULL DEFAULT '',
        result_duration REAL,
        error_code TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS media_edits_state ON media_edits(state,id);
    ''')


def _media_dir(environ=None):
    env = os.environ if environ is None else environ
    path = env.get('ALTRON_MEDIA_DIR', '')
    if not path:
        raise EditorError('ALTRON_MEDIA_DIR is required; use a private folder of authorized files')
    try:
        root = Path(path).resolve(strict=True)
        if not root.is_dir():
            raise EditorError('Media root must be a directory')
        return root
    except OSError as exc:
        raise EditorError('Private media directory not available') from exc


def _output_dir(environ=None):
    env = os.environ if environ is None else environ
    parent = Path(env.get('ALTRON_DATA_DIR', './altron_private_data')).resolve()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = (parent / 'rendered_video').resolve()
    if not folder.is_relative_to(parent):
        raise EditorError('Render directory must be inside private data')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder


def _asset(name, extensions, environ=None, max_bytes=MAX_ASSET_BYTES):
    if not isinstance(name, str) or not FILE_RE.fullmatch(name) or '..' in name or Path(name).suffix.lower() not in extensions:
        raise EditorError('Use a plain authorized media filename (MP4 or SRT only)')
    root = _media_dir(environ)
    try:
        path = root / name
        if path.is_symlink():
            raise EditorError('Symlink assets are not allowed')
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.stat().st_size > max_bytes or resolved.stat().st_size == 0:
            raise EditorError('Asset outside authorized media folder or invalid size')
        return resolved
    except OSError as exc:
        raise EditorError('Asset missing or inaccessible') from exc


def _srt_file(name, environ=None):
    path = _asset(name, {'.srt'}, environ, MAX_SUBTITLE_BYTES)
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (UnicodeDecodeError, OSError) as exc:
        raise EditorError('Subtitles must be valid UTF-8 SRT') from exc
    if '-->' not in text or '\x00' in text or len(text) > MAX_SUBTITLE_BYTES:
        raise EditorError('Invalid SRT subtitles')
    return path


def _float(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise EditorError(f'{label} must be a finite number')
    return float(value)


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def validate(spec, environ=None):
    """Validate source files & normalized edit plan before ever queuing work."""
    if not isinstance(spec, dict) or set(spec) - {'operation','files','start','end','aspect','mute','volume','subtitle','rights_checked'}:
        raise EditorError('Unsupported edit fields')
    if spec.get('rights_checked') is not True:
        raise EditorError('Media editing permission required: confirm you own or may edit these files')
    op = spec.get('operation')
    if op not in ('trim','concat','transcode'):
        raise EditorError('Supported operations: trim, concat, transcode')
    names = spec.get('files')
    if not isinstance(names, list) or not 1 <= len(names) <= 8 or any(not isinstance(x, str) for x in names):
        raise EditorError('Provide between one and eight media filenames')
    if (op == 'concat' and len(names) < 2) or (op != 'concat' and len(names) != 1):
        raise EditorError('Concat requires at least two videos; other jobs require one')
    if len(set(names)) != len(names):
        raise EditorError('Duplicated input video')
    if spec.get('aspect', 'original') not in ASPECT:
        raise EditorError('Choose original, 16:9, 9:16 or 1:1 aspect')
    if not isinstance(spec.get('mute', False), bool):
        raise EditorError('Mute must be a boolean')
    volume = _float(spec.get('volume', 1.0), 'Volume')
    if not 0.0 <= volume <= 3.0:
        raise EditorError('Volume gain must be 0.0–3.0')
    if spec.get('mute') and volume != 1.0:
        raise EditorError('Cannot use audio gain and mute together')
    subtitle = spec.get('subtitle', '')
    if not isinstance(subtitle, str):
        raise EditorError('Subtitle must be a plain filename')
    if subtitle:
        _srt_file(subtitle, environ)
    videos = [_asset(name,{'.mp4'},environ) for name in names]
    metadata = []
    for path in videos:
        if not shutil.which('ffprobe'):
            raise EditorError('FFprobe is not installed')
        try:
            info = inspect_local_video(path, _media_dir(environ))
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            raise EditorError('Unable to inspect video input') from exc
        metadata.append(info)
    if op == 'trim':
        start = _float(spec.get('start', 0.0), 'Start')
        end = _float(spec.get('end', 0.0), 'End')
        if start < 0 or end <= start or end > metadata[0]['duration_seconds'] + 0.025:
            raise EditorError('Trim times must lie within the actual video duration')
    elif 'start' in spec or 'end' in spec:
        raise EditorError('Trim times are only supported for trim operation')
    else:
        start, end = 0., 0.
    if op == 'concat':
        # Native concat demuxer needs compatible streams. Reject mismatches rather than
        # produce corrupt output or discard audio tracks without warning.
        keys = ('width','height','video_codec','audio_present','audio_codec')
        if any(tuple(m[k] for k in keys) != tuple(metadata[0][k] for k in keys) for m in metadata[1:]):
            raise EditorError('Concat inputs must have matching video dimensions, codecs and audio layout')
    if not spec.get('mute', False) and volume != 1.0 and not metadata[0]['audio_present']:
        raise EditorError('Audio volume change requested but source has no audio')
    if any(m['duration_seconds'] <= 0 for m in metadata):
        raise EditorError('Invalid media duration')
    return {
        'operation':op,'files':names,'start':start,'end':end,
        'aspect':spec.get('aspect','original'),'mute':spec.get('mute',False),
        'volume':volume,'subtitle':subtitle,
        'input_durations':[round(m['duration_seconds'],3) for m in metadata],
        'inputs_have_audio':metadata[0]['audio_present'],
        'source_sha256':[_sha256(p) for p in videos],
        'subtitle_sha256':_sha256(_srt_file(subtitle,environ)) if subtitle else '',
    }


def create(db, spec, environ=None):
    plan = validate(spec, environ)
    t = stamp()
    cursor = db.execute('''INSERT INTO media_edits (spec_json,state,created_at,updated_at)
          VALUES (?,'QUEUED',?,?)''',(json.dumps(plan,sort_keys=True),t,t))
    return {'id':cursor.lastrowid,'state':'QUEUED','external_action':False}


def list_jobs(db):
    return [dict(row) for row in db.execute('''SELECT id,state,result_name,result_sha256,result_duration,
            error_code,created_at,updated_at FROM media_edits ORDER BY id DESC LIMIT 100''')]


def _concat_playlist(files, folder):
    target = folder / 'inputs.txt'
    # All input paths come from the validated private media directory. Escape
    # ffmpeg single-quoted concat list names, not shell commands.
    with target.open('w',encoding='utf-8') as fh:
        fh.write('ffconcat version 1.0\n')
        for f in files:
            escaped = str(f).replace("'", "'\\''")
            fh.write(f"file '{escaped}'\n")
    return target


def _args(plan, output, temp_folder, environ=None):
    if not shutil.which('ffmpeg'):
        raise EditorError('FFmpeg is not installed')
    videos = [_asset(n,{'.mp4'},environ) for n in plan['files']]
    prefix = ['ffmpeg','-hide_banner','-nostdin','-v','error','-xerror','-y',
              '-protocol_whitelist','file']
    if plan['operation'] == 'concat':
        playlist = _concat_playlist(videos,temp_folder)
        command = prefix + ['-f','concat','-safe','0','-i',str(playlist)]
    else:
        if plan['operation'] == 'trim':
            prefix += ['-ss',str(plan['start']),'-t',str(plan['end']-plan['start'])]
        command = prefix + ['-i',str(videos[0])]
    if plan['subtitle']:
        command += ['-i',str(_srt_file(plan['subtitle'],environ))]
    command += ['-map','0:v:0']
    if not plan['mute'] and plan['inputs_have_audio']:
        command += ['-map','0:a:0']
    if plan['subtitle']:
        command += ['-map','1:0']
    filters = []
    shape=ASPECT[plan['aspect']]
    if shape:
        w,h=shape
        filters.append(f'scale={w}:{h}:force_original_aspect_ratio=decrease')
        filters.append(f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2')
        filters.append('setsar=1')
    if filters:
        command += ['-vf',','.join(filters)]
    command += ['-c:v','libx264','-preset','veryfast','-crf','24','-pix_fmt','yuv420p']
    if plan['mute'] or not plan['inputs_have_audio']:
        command += ['-an']
    else:
        if plan['volume'] != 1.0:
            command += ['-af',f"volume={plan['volume']:.3f}"]
        command += ['-c:a','aac','-b:a','128k']
    if plan['subtitle']:
        command += ['-c:s','mov_text']
    command += ['-movflags','+faststart','-f','mp4',str(output)]
    return command


def _timeout(env):
    value = (os.environ if env is None else env).get('ALTRON_MEDIA_RENDER_TIMEOUT','1800')
    try:
        seconds=int(value)
    except (ValueError,TypeError) as exc:
        raise EditorError('Invalid media render timeout configuration') from exc
    if not 30 <= seconds <= 86400:
        raise EditorError('Media render timeout must be 30–86400 seconds')
    return seconds


def render_one(plan, job_id, environ=None):
    """Create an actual MP4, verify with ffprobe, and publish atomically to private disk."""
    root=_output_dir(environ)
    output=root / f'altron_edit_{job_id}.mp4'
    partial=root / f'altron_edit_{job_id}.partial.mp4'
    if output.exists():
        raise EditorError('Existing rendered output requires manual reconciliation')
    try:
        partial.unlink(missing_ok=True)
    except OSError as exc:
        raise EditorError('Unable to prepare rendering workspace') from exc
    with tempfile.TemporaryDirectory(prefix='altron-render-',dir=root) as temp:
        cmd=_args(plan,partial,Path(temp),environ)
        try:
            result=subprocess.run(cmd,timeout=_timeout(environ),capture_output=True,text=True,check=False)
            if result.returncode != 0:
                raise EditorError('FFmpeg rendering failed (review media codecs and input integrity)')
            if not partial.exists() or partial.stat().st_size < 100:
                raise EditorError('FFmpeg did not create a valid output')
            info=inspect_local_video(partial, root)
            if info['duration_seconds'] <= 0:
                raise EditorError('Rendered video has invalid duration')
            digest=hashlib.sha256()
            with partial.open('rb') as fh:
                for chunk in iter(lambda:fh.read(1024*1024),b''):
                    digest.update(chunk)
            os.replace(partial,output)
            try:output.chmod(0o600)
            except OSError:pass
            return {'filename':output.name,'sha256':digest.hexdigest(),'duration':info['duration_seconds']}
        except subprocess.TimeoutExpired as exc:
            raise EditorError('Render exceeded configured worker time; no partial output retained') from exc
        finally:
            partial.unlink(missing_ok=True)


def claim(db):
    db.execute('BEGIN IMMEDIATE')
    row=db.execute("SELECT * FROM media_edits WHERE state='QUEUED' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        return None
    db.execute("UPDATE media_edits SET state='RUNNING',updated_at=? WHERE id=?",(stamp(),row['id']))
    return dict(row)


def recover_interrupted(db):
    # A crashed worker may leave a partially written file. Never auto-retry.
    db.execute("UPDATE media_edits SET state='INTERRUPTED',error_code='WORKER_INTERRUPTED',updated_at=? WHERE state='RUNNING'",(stamp(),))


def process_one(database_factory, environ=None):
    with database_factory() as db:
        row=claim(db)
    if row is None:
        return None
    try:
        plan=json.loads(row['spec_json'])
        # Revalidate source after queue delay: file may have changed or been removed.
        original={'rights_checked':True,**{key:plan[key] for key in ('operation','files','aspect','mute','volume','subtitle')},}
        if plan['operation']=='trim':original.update(start=plan['start'],end=plan['end'])
        fresh=validate(original,environ)
        # Aborts if sources changed materially since owner queued their edit.
        if (fresh['input_durations'] != plan['input_durations'] or
                fresh['source_sha256'] != plan['source_sha256'] or
                fresh['subtitle_sha256'] != plan['subtitle_sha256']):
            raise EditorError('Source media changed since job was queued')
        result=render_one(fresh,row['id'],environ)
        with database_factory() as db:
            db.execute("""UPDATE media_edits SET state='RENDERED',result_name=?,result_sha256=?,
                          result_duration=?,error_code='',updated_at=? WHERE id=? AND state='RUNNING'""",
                       (result['filename'],result['sha256'],result['duration'],stamp(),row['id']))
    except Exception as exc:
        with database_factory() as db:
            db.execute("UPDATE media_edits SET state='FAILED',error_code=?,updated_at=? WHERE id=? AND state='RUNNING'",
                       (type(exc).__name__,stamp(),row['id']))
    return row['id']


def get_output(db, job_id, environ=None):
    row=db.execute("SELECT state,result_name FROM media_edits WHERE id=?",(job_id,)).fetchone()
    if not row or row['state']!='RENDERED':
        raise EditorError('Rendered media not available')
    filename=row['result_name']
    if not re.fullmatch(r'altron_edit_[0-9]+\.mp4',filename):
        raise EditorError('Invalid rendered media record')
    target=_output_dir(environ) / filename
    if target.is_symlink() or not target.is_file() or not target.resolve().is_relative_to(_output_dir(environ)):
        raise EditorError('Rendered output missing or unsafe')
    return target
