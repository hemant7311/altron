"""V18 private, rights-declared local visual asset library.

No URLs are fetched; the owner uploads images and supplies provenance. This
metadata records a declaration, not an independent license verification.
Images are decoded under pixel/byte limits, re-encoded to strip metadata,
and stored immutably in private storage. All reads verify SHA-256.
"""
from __future__ import annotations
import base64
import binascii
import hashlib
import io
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD = 3 * 1024 * 1024
MAX_PIXELS = 10_000_000
MAX_SIDE = 3000
LICENSES = ('owned', 'cc0', 'cc_by', 'licensed')

class AssetError(ValueError):
    pass


def install(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS visual_assets (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       sha256 TEXT NOT NULL UNIQUE,
       title TEXT NOT NULL,
       license_type TEXT NOT NULL,
       license_ref TEXT NOT NULL,
       attribution TEXT NOT NULL,
       width INTEGER NOT NULL,
       height INTEGER NOT NULL,
       created_at TEXT NOT NULL
    );''')


def _text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise AssetError('Invalid asset metadata')
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise AssetError('Invalid asset metadata')
    return value.strip()


def _root(environ=None):
    e = os.environ if environ is None else environ
    parent = Path(e.get('ALTRON_DATA_DIR', './altron_private_data')).resolve()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = (parent / 'visual_assets').resolve()
    if not root.is_relative_to(parent):
        raise AssetError('Unsafe asset directory')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try: root.chmod(0o700)
    except OSError: pass
    return root


def _normalize(image_base64):
    if not isinstance(image_base64,str) or len(image_base64) > (4*MAX_UPLOAD//3 + 10):
        raise AssetError('Image too large')
    try:
        raw = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AssetError('Invalid image encoding') from exc
    if not raw or len(raw) > MAX_UPLOAD:
        raise AssetError('Image exceeds 3 MiB upload limit')
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if original.format not in ('PNG','JPEG','WEBP') or getattr(original,'n_frames',1) != 1:
                raise AssetError('Only static PNG, JPEG or WebP images are supported')
            w,h=original.size
            if w < 128 or h < 128 or w*h>MAX_PIXELS:
                raise AssetError('Invalid image dimensions')
            original.load()
            flat=ImageOps.exif_transpose(original).convert('RGB')
            flat.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            buffer=io.BytesIO()
            flat.save(buffer,'PNG',optimize=True)
            return buffer.getvalue(),flat.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise AssetError('Invalid or unsafe image data') from exc


def register(db, image_base64, title, license_type, license_ref='', attribution='', rights_checked=False, environ=None):
    if rights_checked is not True:
        raise AssetError('Confirm permission to use this asset')
    title=_text(title,100,True)
    if license_type not in LICENSES:
        raise AssetError('Unsupported license classification')
    license_ref=_text(license_ref,500)
    attribution=_text(attribution,200)
    if license_type == 'cc_by' and (not attribution or not license_ref):
        raise AssetError('CC BY requires attribution and license/source reference')
    if license_type == 'licensed' and not license_ref:
        raise AssetError('Licensed asset requires a license reference')
    if license_ref and license_ref.startswith(('http:', 'https:')):
        parsed=urlsplit(license_ref)
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
            raise AssetError('External license URLs must be HTTPS')
    content,size=_normalize(image_base64)
    digest=hashlib.sha256(content).hexdigest()
    existing=db.execute('SELECT id FROM visual_assets WHERE sha256=?',(digest,)).fetchone()
    if existing:
        return {'id':existing['id'],'duplicate':True,'stored_privately':True}
    root=_root(environ)
    path=root/(digest+'.png')
    if path.is_symlink():
        raise AssetError('Unsafe existing asset path')
    if path.exists():
        # File may exist after interrupted transaction; only reuse if integrity holds.
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise AssetError('Asset file hash mismatch')
    else:
        fd,tmp=tempfile.mkstemp(prefix='.upload-',suffix='.png',dir=root)
        try:
            with os.fdopen(fd,'wb') as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp,0o600)
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    try:
        cur=db.execute('INSERT INTO visual_assets (sha256,title,license_type,license_ref,attribution,width,height,created_at) VALUES (?,?,?,?,?,?,?,?)',
            (digest,title,license_type,license_ref,attribution,*size,datetime.now(timezone.utc).isoformat()))
    except sqlite3.IntegrityError:
        row=db.execute('SELECT id FROM visual_assets WHERE sha256=?',(digest,)).fetchone()
        if not row: raise
        return {'id':row['id'],'duplicate':True,'stored_privately':True}
    return {'id':cur.lastrowid,'duplicate':False,'stored_privately':True}


def list_assets(db):
    rows=db.execute('SELECT id,title,license_type,license_ref,attribution,width,height,created_at FROM visual_assets ORDER BY id DESC LIMIT 100')
    return [dict(row) for row in rows]


def resolve(db, asset_id, environ=None, expected_sha=None):
    if isinstance(asset_id,bool) or not isinstance(asset_id,int) or asset_id<=0:
        raise AssetError('Invalid asset reference')
    row=db.execute('SELECT sha256,license_type,license_ref,attribution FROM visual_assets WHERE id=?',(asset_id,)).fetchone()
    if row is None:
        raise AssetError('Asset not found')
    digest=row['sha256']
    if not re.fullmatch(r'[0-9a-f]{64}',digest):
        raise AssetError('Invalid asset integrity record')
    if expected_sha is not None and digest!=expected_sha:
        raise AssetError('Asset was changed since design approval')
    root=_root(environ)
    file=root/(digest+'.png')
    if file.is_symlink() or not file.is_file() or not file.resolve().is_relative_to(root):
        raise AssetError('Asset file is unavailable')
    with file.open('rb') as handle:
        current=hashlib.file_digest(handle,'sha256').hexdigest()
    if current!=digest:
        raise AssetError('Asset integrity check failed')
    return file
