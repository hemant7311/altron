"""Read-only compatibility audit of the *original* ALTRON repository.

The modern dashboard is standalone, and the four legacy patches are NOT safe
blind replacements. This tool never writes to the source repository. It emits
non-secret SHA256 metadata, missing-path checks and optional patch previews.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

LEGACY_REQUIRED = (
    'main.py', 'agent_core.py', 'auto_apply_bot.py', 'whatsapp_manager.py',
    'config.py', 'social_connectors/youtube_connector.py',
    'social_connectors/meta_connector.py',
)
PATCHED_FILES = ('agent_core.py', 'auto_apply_bot.py', 'job_hunter.py', 'whatsapp_manager.py')
YOUTUBE_PATH = 'social_connectors/youtube_connector.py'


def _safe_file(root: Path, relative: str):
    item = root / relative
    # Do not follow links outside the checkout or hash linked credentials.
    if item.is_symlink() or not item.is_file() or not item.resolve().is_relative_to(root):
        return None
    return item


def sha256(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(original: str | Path, patch_dir: str | Path | None = None):
    """Read-only report. Missing/modified files explicitly remain unresolved."""
    original = Path(original).expanduser()
    if original.is_symlink() or not original.is_dir():
        raise ValueError('Original repository must be a regular local directory')
    root = original.resolve(strict=True)
    patches = (Path(patch_dir) if patch_dir else Path(__file__).parents[1] / 'patches').resolve()
    if not patches.is_dir():
        raise ValueError('Patch directory missing')
    entries = []
    for rel in LEGACY_REQUIRED:
        file = _safe_file(root, rel)
        entries.append({'path':rel, 'present':file is not None,
                        'sha256':sha256(file) if file else None,
                        'action':'PRESERVE_UNMODIFIED' if rel in (YOUTUBE_PATH,'social_connectors/meta_connector.py') else 'REVIEW'})
    previews = []
    for rel in PATCHED_FILES:
        file = _safe_file(root, rel)
        replacement = _safe_file(patches, rel)
        previews.append({'path':rel, 'original_present':file is not None,
                         'patch_present':replacement is not None,
                         'changes_required':bool(file and replacement and sha256(file) != sha256(replacement)),
                         'patch_sha256':sha256(replacement) if replacement else None})
    complete = all(x['present'] for x in entries)
    return {
        'audit_version':'V25', 'read_only':True, 'compatibility_verified':False,
        'original_files_complete':complete, 'original_files':entries, 'legacy_patches':previews,
        'legacy_youtube_preserved':any(x['path']==YOUTUBE_PATH and x['present'] for x in entries),
        'note':'Code review only: adapter imports, runtime integrations, API permissions and regression compatibility still need staging validation.',
    }


def main(argv=None):
    parser=argparse.ArgumentParser(description='Read-only ALTRON original repository audit')
    parser.add_argument('--original',required=True,help='Path to original local git clone')
    args=parser.parse_args(argv)
    result=audit(args.original)
    print(json.dumps(result,indent=2))
    return 0 if result['original_files_complete'] else 2


if __name__=='__main__':
    raise SystemExit(main())
