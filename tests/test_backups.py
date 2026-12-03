import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from casa_control.backup import Backup,copy_snapshot,digest
from casa_control.deploy.pull_backups import verify_archive


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.private=self.root/'private';self.data=self.private/'casa-control';self.data.mkdir(parents=True)
        with sqlite3.connect(self.data/'history.sqlite') as db:db.execute('CREATE TABLE energy (at REAL, watts REAL)');db.execute('INSERT INTO energy VALUES (1,100)')
        (self.data/'settings.json').write_text('{"panel_name":"Casa"}')
        (self.private/'tado/storage').mkdir(parents=True);(self.private/'tado/storage/counter').write_text('123')
        (self.private/'unrelated-secret').write_text('must not be copied')
        self.agent=self.root/'updater';self.agent.mkdir()
        self.b=Backup({'private':str(self.private),'updater_lock':str(self.agent/'update.lock'),'recipient':'age1'+'a'*58})
    def tearDown(self):self.tmp.cleanup()
    def test_coherent_allowlisted_snapshot_and_sqlite_integrity(self):
        out=self.root/'snapshot';out.mkdir();copy_snapshot(self.private,out)
        manifest=json.loads((out/'backup-manifest.json').read_text())
        self.assertNotIn('unrelated-secret',manifest['files']);self.assertEqual((out/'tado/storage/counter').read_text(),'123')
        with sqlite3.connect(out/'casa-control/history.sqlite') as db:self.assertEqual(db.execute('SELECT watts FROM energy').fetchone()[0],100)
        for name,sha in manifest['files'].items():self.assertEqual(digest(out/name),sha)
    def test_links_outside_private_never_enter_archive(self):
        (self.data/'settings.json').unlink();(self.data/'settings.json').symlink_to(self.private/'unrelated-secret')
        out=self.root/'snapshot';out.mkdir()
        with self.assertRaises(ValueError):copy_snapshot(self.private,out)
    def test_busy_house_defers_without_stopping_service(self):
        with patch('casa_control.backup.ready',return_value=False),patch('casa_control.backup.ctl') as ctl:self.b.run()
        ctl.assert_not_called();self.assertFalse(self.b.maintenance.exists())
        self.assertEqual(json.loads(self.b.status_path.read_text())['phase'],'deferred')
    def test_snapshot_failure_restarts_service_and_leaves_no_archive(self):
        with patch('casa_control.backup.ready',return_value=True),patch('casa_control.backup.ctl') as ctl,patch('casa_control.backup.copy_snapshot',side_effect=OSError('disk')):
            with self.assertRaises(OSError):self.b.run()
        self.assertEqual(ctl.call_args_list[0].args,('stop','casa-control.service'))
        self.assertEqual(ctl.call_args_list[1].args,('start','casa-control.service'))
        self.assertFalse(self.b.maintenance.exists());self.assertEqual(self.b.entries(),[])
    def test_updater_journal_defers_backup(self):
        (self.agent/'transaction.json').write_text('{}')
        with patch('casa_control.backup.ctl') as ctl:self.b.run()
        ctl.assert_not_called();self.assertEqual(json.loads(self.b.status_path.read_text())['phase'],'deferred')
    def test_killed_backup_recovery_restarts_without_device_commands(self):
        self.b.recovery.write_text('{}');self.b.maintenance.write_text('{"operation":"backup"}')
        with patch('casa_control.backup.ctl') as ctl:self.b.recover()
        ctl.assert_called_once_with('start','casa-control.service');self.assertFalse(self.b.recovery.exists());self.assertFalse(self.b.maintenance.exists())
    def test_wrong_ack_hash_cannot_mark_copy_external(self):
        bid='casa-control-20261203T120000Z-12345678';archive=self.b.outbox/(bid+'.tar.gz.age');archive.write_bytes(b'ciphertext')
        (self.b.outbox/(bid+'.json')).write_text(json.dumps({'id':bid,'sha256':digest(archive)}))
        with self.assertRaises(ValueError):self.b.acknowledge(bid,'0'*64)
        self.assertFalse(json.loads((self.b.outbox/(bid+'.json')).read_text()).get('copied_to_mac_at'))
    @unittest.skipUnless(shutil.which('age') and shutil.which('age-keygen'),'age CLI integration available locally')
    def test_real_age_roundtrip_checks_sqlite_without_starting_matter(self):
        identity=self.root/'identity';subprocess.run(['age-keygen','-o',str(identity)],check=True,capture_output=True)
        recipient=subprocess.check_output(['age-keygen','-y',str(identity)],text=True).strip()
        out=self.root/'snapshot';out.mkdir();copy_snapshot(self.private,out)
        archive=self.root/'test.tar.gz'
        with tarfile.open(archive,'w:gz') as tar:
            for p in out.rglob('*'):
                if p.is_file():tar.add(p,arcname=p.relative_to(out).as_posix())
        encrypted=self.root/'test.age';subprocess.run(['age','-r',recipient,'-o',str(encrypted),str(archive)],check=True)
        result=verify_archive(encrypted,str(identity),shutil.which('age'))
        self.assertEqual(result['sqlite_integrity'],'ok');self.assertFalse(result['matter_started'])
