"""Operator-only SQLite online backup and health checks.

No HTTP endpoints or arbitrary user-specified paths. Backups contain sensitive
administrator and private application data; file permissions are restricted.
"""
import argparse
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def check_database(db_path):
    db_path = Path(db_path).resolve(strict=True)
    with sqlite3.connect(f'{db_path.as_uri()}?mode=ro', uri=True) as src:
        value = src.execute('PRAGMA quick_check').fetchone()[0]
    if value != 'ok':
        raise RuntimeError('SQLite integrity check failed')
    return {'integrity': value, 'file': db_path.name}


def backup_database(db_path, backup_dir, label='control_center'):
    """Use SQLite online backup API (WAL-consistent), restricted local directory.

    Caller must secure the parent directory.  An atomic rename publishes a
    complete backup only after integrity validation.
    """
    db_path = Path(db_path).resolve(strict=True)
    backup_dir = Path(backup_dir)
    if backup_dir.is_symlink():
        raise ValueError('Refusing a symlink backup directory')
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup_dir = backup_dir.resolve(strict=True)
    if not backup_dir.is_dir():
        raise ValueError('Invalid backup directory')
    try:
        backup_dir.chmod(0o700)
    except OSError:
        pass
    if not label.replace('_','').isalnum() or len(label)>40:
        raise ValueError('Invalid backup label')
    date = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    name = f'{label}-{date}-{secrets.token_hex(4)}.sqlite3'
    output = backup_dir/name
    tmp = backup_dir/f'.{name}.{secrets.token_hex(4)}.tmp'
    fd = os.open(tmp, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with sqlite3.connect(f'{db_path.as_uri()}?mode=ro', uri=True) as source:
            with sqlite3.connect(tmp) as target:
                source.backup(target, pages=128, sleep=0.05)
        check_database(tmp)
        os.chmod(tmp, 0o600)
        os.replace(tmp, output)
        return output
    finally:
        if tmp.exists():
            tmp.unlink()


def backup_private_data(data_dir):
    data_dir=Path(data_dir).resolve(strict=True)
    # Back up only known SQLite stores. Never package OAuth tokens or uploaded media.
    result=[]
    for name in ('control_center.sqlite3','application_receipts.sqlite3'):
        file=data_dir/name
        if file.is_file() and not file.is_symlink():
            result.append(backup_database(file,data_dir/'backups',name.removesuffix('.sqlite3')))
    return result


def main():
    parser=argparse.ArgumentParser(description='Local ALTRON maintenance (operator only)')
    parser.add_argument('operation',choices=('check','backup'))
    args=parser.parse_args()
    root=Path(os.environ.get('ALTRON_DATA_DIR','./altron_private_data')).resolve()
    if args.operation=='check':
        print(check_database(root/'control_center.sqlite3'))
    else:
        for path in backup_private_data(root):
            print('Private backup created:',path)


if __name__=='__main__':
    main()
