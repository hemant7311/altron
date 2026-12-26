"""Safe local media inspection (no downloader or URL fetcher)."""
import json
import shutil
import subprocess
from pathlib import Path


def inspect_local_video(path, allowed_root):
    """Inspect a locally available authorized video using ffprobe.

    No hard-coded duration limit; resource/time limits belong to processing workers.
    The caller must supply an allowed_root that contains the file.
    """
    root = Path(allowed_root).resolve(strict=True)
    candidate = Path(path).resolve(strict=True)
    if not candidate.is_file() or not candidate.is_relative_to(root):
        raise ValueError('Video must be a file within the authorized media directory')
    if not shutil.which('ffprobe'):
        raise RuntimeError('ffprobe is required; install ffmpeg')
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams',
                             '-of', 'json', str(candidate)],
                            text=True, capture_output=True, timeout=20, check=False)
    if result.returncode:
        raise ValueError('Unable to read video metadata')
    try:
        info = json.loads(result.stdout)
        video = next(s for s in info.get('streams', []) if s.get('codec_type') == 'video')
        audio = next((s for s in info.get('streams', []) if s.get('codec_type') == 'audio'), None)
        duration = info.get('format', {}).get('duration') or video.get('duration')
        if duration is None:
            raise ValueError('Duration is not available for this video')
        duration = float(duration)
        if duration <= 0:
            raise ValueError('Duration is invalid')
        return {'duration_seconds': duration, 'width': int(video['width']),
                'height': int(video['height']), 'video_codec':video.get('codec_name'),
                'audio_codec': audio.get('codec_name') if audio else None,
                'audio_present': audio is not None,
                'status': 'INSPECTED_ONLY'}
    except (KeyError, StopIteration, TypeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid or non-video media') from exc
