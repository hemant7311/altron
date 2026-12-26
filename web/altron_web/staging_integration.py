"""V26: Stage legacy CLI beside the standalone dashboard without modifying source.

This copies only specifically allowlisted source files; never credentials, Git
metadata, user data, models or tokens. Neither application runs automatically.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from . import integration_audit

LEGACY_FILES = (
    'main.py', 'agent_core.py', 'auto_apply_bot.py', 'whatsapp_manager.py',
    'config.py', 'content_brain.py', 'job_hunter.py', 'voice_interface.py',
    'requirements.txt', 'README.md', 'social_connectors/__init__.py',
    'social_connectors/youtube_connector.py', 'social_connectors/meta_connector.py',
)
SECRET_NAME = re.compile(r'(?:PASSWORD|API_KEY|SECRET|ACCESS_TOKEN|PRIVATE_KEY)$', re.I)
MAX_FILE = 2_000_000


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def within(path: Path, base: Path) -> bool:
    return path == base or base in path.parents


def check_source(data: bytes, name: str) -> None:
    if not name.endswith('.py'):
        return
    try:
        tree=ast.parse(data.decode('utf-8'), filename=name)
    except (SyntaxError, UnicodeDecodeError) as e:
        raise ValueError('Invalid legacy Python source: ' + name) from e
    for node in ast.walk(tree):
        names=[]
        if isinstance(node,ast.Assign):
            names=[t.id for t in node.targets if isinstance(t,ast.Name)]
            val=node.value
        elif isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name):
            names=[node.target.id]
            val=node.value
        else: continue
        if isinstance(val,ast.Constant) and isinstance(val.value,str):
            value=val.value.strip().lower()
            if len(value)>=12 and any(SECRET_NAME.search(n) for n in names):
                if not any(mark in value for mark in ('example','placeholder','replace','your_','changeme','dummy','test_')):
                    raise ValueError('Possible hardcoded credential: ' + name)


def stage(original: str | Path, output: str | Path, web_source: str | Path | None=None) -> dict:
    original=Path(original).expanduser()
    output=Path(output).expanduser()
    source=Path(web_source).expanduser() if web_source else Path(__file__).resolve().parents[1]
    if original.is_symlink() or not original.is_dir():
        raise ValueError('Original checkout must be a regular directory')
    if source.is_symlink() or not (source/'altron_web/app.py').is_file():
        raise ValueError('Web source directory unavailable')
    if output.exists() or output.is_symlink():
        raise ValueError('Output exists; never overwrite')
    original,source,output=original.resolve(),source.resolve(),output.resolve(strict=False)
    if any((within(output,original),within(original,output),within(output,source),within(source,output))):
        raise ValueError('Staging directory must be separate from source directories')
    if not output.parent.is_dir() or output.parent.is_symlink():
        raise ValueError('Staging parent directory invalid')
    audit=integration_audit.audit(original, source/'patches')
    if not audit['original_files_complete']:
        raise ValueError('Required original repository files are missing')
    prepared=[]
    for relative in LEGACY_FILES:
        file=original/relative
        if file.is_symlink():
            raise ValueError('Symlinked original source not allowed: '+relative)
        if not file.is_file(): continue
        if not file.resolve().is_relative_to(original):
            raise ValueError('File escapes original source directory')
        if file.stat().st_size>MAX_FILE:
            raise ValueError('Original source exceeds maximum size')
        content=file.read_bytes()
        check_source(content,relative)
        prepared.append((relative,content))
    tmp=Path(tempfile.mkdtemp(prefix='.altron-v26-',dir=output.parent))
    try:
        os.chmod(tmp,0o700)
        legacy=tmp/'legacy'; web=tmp/'web'
        legacy.mkdir(mode=0o700); web.mkdir(mode=0o700)
        manifest=[]
        for relative,content in prepared:
            target=legacy/relative;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content)
            manifest.append({'path':'legacy/'+relative,'sha256':digest(content)})
        for path in sorted((source/'altron_web').rglob('*')):
            if path.is_symlink():raise ValueError('Web source symlink not allowed')
            if not path.is_file():continue
            relative=path.relative_to(source)
            if any(part.startswith('.') or part=='__pycache__' for part in relative.parts):continue
            if path.suffix not in ('.py','.html','.css','.js'):continue
            if path.stat().st_size>MAX_FILE:raise ValueError('Web file too large')
            content=path.read_bytes()
            target=web/relative;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content)
            manifest.append({'path':'web/'+relative.as_posix(),'sha256':digest(content)})
        requirements=source/'requirements.txt'
        if requirements.is_symlink() or not requirements.is_file():raise ValueError('Web requirements missing')
        (web/'requirements.txt').write_bytes(requirements.read_bytes())
        report={'version':'V26','production_ready':False,'original_unchanged':True,
                'live_integrations_verified':False,'legacy_job_auto_apply_safe_to_run':False,
                'patches_applied':False,'legacy_youtube_preserved':True,'files':manifest}
        (tmp/'MANIFEST.json').write_text(json.dumps(report,indent=2))
        (tmp/'README.md').write_text('''# V26 local compatibility staging\n\nThis is a **safe side-by-side checkout**, NOT an automatic merge.\nThe original source was not changed. YouTube source is preserved.\nNo private `.env`, tokens, account data or user database was copied.\n\n- Legacy code lives in `legacy/` (DO NOT run autonomous auto-apply: it has known false-success logic).\n- New dashboard lives in `web/`. Create a fresh virtual environment there, install `requirements.txt`, set your own high-entropy `ALTRON_SETUP_TOKEN`, then launch with `python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8765`.\n- No data or credentials are shared between the legacy CLI and the dashboard.\n- No live provider connections were tested or triggered by this stage builder.\n''')
        os.replace(tmp,output)
        return report
    except BaseException:
        shutil.rmtree(tmp,ignore_errors=True)
        raise


def main(argv=None):
    parser=argparse.ArgumentParser(description='Read-only source, isolated ALTRON V26 staging')
    parser.add_argument('--original',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args(argv)
    result=stage(args.original,args.output)
    print(json.dumps({'version':result['version'],'production_ready':False,
          'original_unchanged':True,'staged_file_count':len(result['files'])},indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
