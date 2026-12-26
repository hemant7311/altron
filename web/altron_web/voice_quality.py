"""V15: explicit, local-only neural TTS voice selection and safe WAV synthesis.

Voice models are installed by the owner. This module never downloads models,
accepts arbitrary file paths from HTTP requests, or invokes a shell.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


class VoiceError(ValueError):
    pass


VOICE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$')
LANG_CODES = {'en': 'en', 'hi': 'hi'}


def _models_dir(environ=None):
    env = os.environ if environ is None else environ
    raw = env.get('ALTRON_PIPER_VOICES_DIR', '')
    if not raw:
        return None
    root = Path(raw).expanduser()
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        return None
    return root.resolve()


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _voice_info(root, voice_id, *, include_hashes=True):
    if root is None or not isinstance(voice_id, str) or not VOICE_RE.fullmatch(voice_id):
        raise VoiceError('Choose an installed voice from the approved voice list')
    model = root / (voice_id + '.onnx')
    config = root / (voice_id + '.onnx.json')
    if any(f.is_symlink() or not f.is_file() or not f.resolve().is_relative_to(root) for f in (model, config)):
        raise VoiceError('Missing or unsafe local Piper model/config')
    if config.stat().st_size > 1024 * 1024:
        raise VoiceError('Piper configuration too large')
    if model.stat().st_size > 2 * 1024 * 1024 * 1024:
        raise VoiceError('Piper model exceeds local memory safety limit')
    try:
        data = json.loads(config.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise VoiceError('Piper config must contain a JSON object')
        lang = data.get('language', {})
        lang = lang.get('code', '') if isinstance(lang, dict) else lang
        lang = lang.split('_', 1)[0].lower() if isinstance(lang, str) else ''
    except (OSError, ValueError, TypeError) as exc:
        raise VoiceError('Invalid Piper voice configuration') from exc
    if lang not in LANG_CODES:
        raise VoiceError('Piper voice language must be English or Hindi')
    hashes = {'model_sha256': _sha256(model), 'config_sha256': _sha256(config)} if include_hashes else {}
    return {'id': voice_id, 'language': lang, 'model': model, 'config': config, **hashes}


def available_voices(environ=None):
    root = _models_dir(environ)
    if root is None:
        return []
    result = []
    for model in sorted(root.glob('*.onnx'))[:100]:
        if model.is_symlink():
            continue
        try:
            info = _voice_info(root, model.stem, include_hashes=False)
        except VoiceError:
            continue
        result.append({'id': info['id'], 'language': info['language']})
    return result


def voice_metadata(voice_id, language, environ=None):
    if language not in LANG_CODES:
        raise VoiceError('Unsupported target language')
    if not shutil.which('piper'):
        raise VoiceError('Piper executable is not installed')
    result = _voice_info(_models_dir(environ), voice_id)
    if result['language'] != language:
        raise VoiceError('Chosen Piper voice does not match dubbing language')
    return {key: result[key] for key in ('id', 'language', 'model_sha256', 'config_sha256')}


def synthesize(text, voice_id, language, speech_rate, dest, timeout, environ=None):
    """Generate an offline WAV; model is selected by an allowlisted basename only."""
    meta = voice_metadata(voice_id, language, environ)
    root = _models_dir(environ)
    info = _voice_info(root, voice_id)
    if (meta['model_sha256'], meta['config_sha256']) != (info['model_sha256'], info['config_sha256']):
        raise VoiceError('Voice model changed during validation')
    # Piper's length_scale adjusts phoneme duration; 1.0 means model default.
    length_scale = max(0.65, min(1.5, 150 / speech_rate))
    args = [shutil.which('piper'), '--model', str(info['model']), '--config', str(info['config']),
            '--output_file', str(dest), '--length_scale', f'{length_scale:.4f}']
    try:
        proc = subprocess.run(args, input=text + '\n', text=True, capture_output=True,
                              check=False, timeout=min(timeout, 90))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VoiceError('Offline Piper TTS unavailable or timed out') from exc
    if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size < 44:
        raise VoiceError('Piper did not produce usable audio')
    return dest
