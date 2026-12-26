"""V25 regression tests: no destructive integration and verified local restoration."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from altron_web import integration_audit, recovery_drill, operations


class IntegrationAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name)/'legacy'
        self.repo.mkdir()
        self.patch=Path(self.tmp.name)/'patches'
        self.patch.mkdir()
        for rel in integration_audit.LEGACY_REQUIRED:
            file=self.repo/rel
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text('# legacy '+rel+'\n',encoding='utf-8')
        for rel in integration_audit.PATCHED_FILES:
            (self.patch/rel).write_text('# safe patch\n',encoding='utf-8')

    def test_audit_cannot_change_original_youtube_or_any_file(self):
        before={p.relative_to(self.repo).as_posix():p.read_bytes() for p in self.repo.rglob('*') if p.is_file()}
        result=integration_audit.audit(self.repo,self.patch)
        after={p.relative_to(self.repo).as_posix():p.read_bytes() for p in self.repo.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        self.assertTrue(result['original_files_complete'])
        self.assertFalse(result['compatibility_verified'])
        self.assertTrue(result['legacy_youtube_preserved'])
        self.assertTrue(all(x['changes_required'] for x in result['legacy_patches'] if x['original_present']))

    def test_missing_youtube_connector_fails_readiness(self):
        (self.repo/integration_audit.YOUTUBE_PATH).unlink()
        data=integration_audit.audit(self.repo,self.patch)
        self.assertFalse(data['original_files_complete'])
        self.assertFalse(data['legacy_youtube_preserved'])

    def test_linked_source_outside_repo_not_followed(self):
        source=self.repo/'config.py'
        source.unlink()
        outside=Path(self.tmp.name)/'secret.txt'
        outside.write_text('SECRET_VALUE')
        try:source.symlink_to(outside)
        except (OSError,NotImplementedError):self.skipTest('No symlink support')
        report=integration_audit.audit(self.repo,self.patch)
        self.assertFalse(report['original_files_complete'])
        self.assertNotIn('SECRET_VALUE',json.dumps(report))

    def test_non_repository_rejected(self):
        with self.assertRaises(ValueError):
            integration_audit.audit(self.repo/'absent',self.patch)


class RecoveryDrillTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'control_center.sqlite3'
        with sqlite3.connect(self.db) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE admin (id INTEGER PRIMARY KEY,email TEXT,password_hash TEXT)')
            db.execute('CREATE TABLE "odd""name"(id INTEGER PRIMARY KEY, value TEXT)')
            db.execute('INSERT INTO admin VALUES (1,?,?)',('owner@private.test','secret-hash'))
            db.execute('INSERT INTO "odd""name" VALUES (1,?)',('private value',))

    def test_true_backup_restore_does_not_change_db(self):
        before=self.db.read_bytes()
        result=recovery_drill.run_drill(self.db)
        self.assertTrue(result['isolated_restore_verified'])
        self.assertFalse(result['source_modified'])
        self.assertEqual(result['table_row_counts']['admin'],1)
        self.assertEqual(self.db.read_bytes(),before)
        self.assertNotIn('owner@private.test',str(result))
        self.assertNotIn('private value',str(result))
        self.assertFalse(result['media_files_restored'])

    def test_corrupt_database_fails(self):
        corrupt=Path(self.tmp.name)/'broken.sqlite3'
        corrupt.write_bytes(b'not a sqlite database')
        with self.assertRaises((sqlite3.DatabaseError,ValueError)):
            recovery_drill.run_drill(corrupt)

    def test_symlink_database_fails(self):
        linked=Path(self.tmp.name)/'linked.sqlite3'
        try:linked.symlink_to(self.db)
        except (OSError,NotImplementedError):self.skipTest('No symlink support')
        with self.assertRaises(ValueError):
            recovery_drill.run_drill(linked)

    def test_cli_report_contains_no_private_values(self):
        proc=subprocess.run([sys.executable,'-m','altron_web.recovery_drill','--database',str(self.db)],
                            cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr+proc.stdout)
        self.assertNotIn('owner@private.test',proc.stdout)
        self.assertTrue(json.loads(proc.stdout)['isolated_restore_verified'])


class V25PreflightSafetyTests(unittest.TestCase):
    def test_preflight_refuses_symlinked_control_database(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'private'
            root.mkdir(mode=0o700)
            real=Path(temp)/'external.sqlite3'
            with sqlite3.connect(real) as con:
                con.execute('CREATE TABLE admin (id INTEGER PRIMARY KEY,email TEXT)')
                con.execute('INSERT INTO admin VALUES (1,?)',('owner@private.test',))
            path=root/'control_center.sqlite3'
            try:path.symlink_to(real)
            except (OSError,NotImplementedError):self.skipTest('No symlink support')
            env={'ALTRON_SECURE_COOKIES':'1','ALTRON_ORIGIN':'https://altron.test.invalid',
                 'ALTRON_DATA_DIR':str(root),'ALTRON_SETUP_TOKEN':''}
            result=operations.inspect_configuration(env)
            self.assertFalse(result['ready'])
            self.assertIn('Database file must not be a symlink',result['problems'])
            self.assertNotIn('owner@private.test',str(result))


if __name__=='__main__':
    unittest.main()
