"""Update trust, extraction and activation failures; no LAN or real systemctl calls."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from casa_control import updater as u


def manifest(ver='0.2.0'):
    return dict(schema=1, target=u.TARGET, channel='stable', version=ver,
                commit='a'*40, size=1, sha256='b'*64, url=u.bundle_url(ver))


class TrustTests(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def signed(self, value):
        raw = json.dumps(value).encode()
        return json.dumps(dict(payload=base64.b64encode(raw).decode(),
                               signature=base64.b64encode(self.key.sign(raw)).decode())).encode()

    def test_only_dedicated_signed_target_and_exact_asset_url_accepted(self):
        self.assertEqual(u.verify_manifest(self.signed(manifest()), self.public), manifest())
        for field, value in [('target', 'ESP32'), ('channel', 'development'),
                             ('version', '../0.2.0'), ('size', True), ('size', 50_000_000),
                             ('url', 'https://example.com/run.tar.gz'), ('commit', 'main')]:
            m = manifest(); m[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                u.verify_manifest(self.signed(m), self.public)

    def test_untrusted_signature_and_modified_payload_rejected(self):
        raw = self.signed(manifest())
        other = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        with self.assertRaises(ValueError): u.verify_manifest(raw, other)
        envelope = json.loads(raw)
        envelope['payload'] = base64.b64encode(json.dumps(manifest('0.3.0')).encode()).decode()
        with self.assertRaises(ValueError): u.verify_manifest(json.dumps(envelope).encode(), self.public)

    def test_download_urls_reject_http_credentials_and_foreign_redirects(self):
        for url in ['http://github.com/x', 'https://github.com.evil/x',
                    'https://user:password@github.com/x', 'https://github.com:444/x']:
            self.assertFalse(u.approved_url(url))
        self.assertTrue(u.approved_url(u.bundle_url('0.2.0')))
        with self.assertRaises(ValueError):
            u.GithubRedirect().redirect_request(None, None, 302, '', {}, 'http://example.com/x')

    def test_numeric_version_order_and_prerelease_rejection(self):
        self.assertGreater(u.version('0.10.0'), u.version('0.9.9'))
        for v in ['v0.2.0', '0.2.0-rc1', '01.2.0', 2]:
            with self.assertRaises(ValueError): u.version(v)


class ArchiveTests(unittest.TestCase):
    def bundle(self, extra=None):
        m = manifest()
        files = {'release.json': json.dumps({k:m[k] for k in ('target','version','commit')}).encode(),
                 'casa_control/server.py': b'', 'casa_control/__init__.py': b'',
                 'casa_control/requirements.txt': b'', 'casa_control/package-lock.json': b'{}'}
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode='w:gz') as archive:
            for name, raw in files.items():
                entry = tarfile.TarInfo(name); entry.size = len(raw)
                archive.addfile(entry, io.BytesIO(raw))
            if extra:
                archive.addfile(extra, io.BytesIO(b''))
        raw = stream.getvalue()
        m.update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        return raw, m

    def test_valid_package_extracts_and_corrupted_checksum_fails(self):
        raw, m = self.bundle()
        with tempfile.TemporaryDirectory() as tmp:
            u.extract_bundle(raw, m, Path(tmp)/'valid')
            self.assertEqual(u.read_json(Path(tmp)/'valid/release.json')['version'], '0.2.0')
            with self.assertRaises(ValueError): u.extract_bundle(raw+b'x', m, Path(tmp)/'bad')

    def test_symlinks_paths_keys_firmware_duplicates_and_hardware_never_extract(self):
        for name in ['../outside.py', '/etc/test.py', '.local/tado/storage/key.json',
                     'casa_control/.local/key.py', 'firmware/firmware.bin',
                     'casa_control/hardware/body.stl', 'casa_control/server.py']:
            entry = tarfile.TarInfo(name)
            raw, m = self.bundle(entry)
            with tempfile.TemporaryDirectory() as tmp, self.subTest(name=name), self.assertRaises(ValueError):
                u.extract_bundle(raw, m, tmp)
        entry = tarfile.TarInfo('casa_control/model.py'); entry.type = tarfile.SYMTYPE; entry.linkname = '/etc/passwd'
        raw, m = self.bundle(entry)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError): u.extract_bundle(raw, m, tmp)


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name).resolve()
        self.agent = u.Updater({'project':str(root/'legacy'), 'share':str(root/'share')})
        self.agent.unit = root/'unit.service'
        self.agent.unit.write_text('previous-unit')
        self.agent.agent.mkdir(parents=True)
        self.old = root/'old'; self.old.mkdir()
        self.target = root/'candidate'; self.target.mkdir()
        u.replace_link(self.agent.current, self.old)
        self.agent.systemctl = Mock()
        self.agent.healthy = Mock(return_value=True)
        self.private = self.agent.private/'tado/storage/counter.json'
        self.private.parent.mkdir(parents=True)
        self.private.write_text('{"live_counter":123456}')

    def tearDown(self): self.tmp.cleanup()

    @patch.object(u, 'local_json', return_value={'ready':True})
    def test_success_switches_code_keeps_live_matter_state_and_clears_maintenance(self, _):
        self.agent.activate(manifest(), self.target)
        self.assertEqual(self.agent.current.resolve(), self.target)
        self.assertEqual(u.read_json(self.agent.agent/'installed.json')['version'], '0.2.0')
        self.assertFalse(self.agent.journal.exists())
        self.assertFalse(self.agent.maintenance.exists())
        self.assertEqual(u.read_json(self.private)['live_counter'], 123456)
        self.agent.systemctl.assert_any_call('try-restart', 'casa-control-kiosk.service')

    @patch.object(u, 'local_json', return_value={'ready':True})
    def test_failed_health_restores_previous_unit_and_link_without_data_rollback(self, _):
        self.agent.healthy.return_value = False
        self.agent.activate(manifest(), self.target)
        self.assertEqual(self.agent.current.resolve(), self.old)
        self.assertEqual(self.agent.unit.read_text(), 'previous-unit')
        self.assertEqual(u.read_json(self.agent.status_path)['phase'], 'rolled-back')
        self.assertEqual(u.read_json(self.private)['live_counter'], 123456)
        self.assertEqual(u.read_json(self.agent.agent/'rejected.json')['version'], '0.2.0')

    @patch.object(u.time, 'sleep')
    @patch.object(u, 'local_json', return_value={'ready':False})
    def test_busy_or_unknown_motors_defer_without_stopping_service(self, *_):
        self.agent.activate(manifest(), self.target)
        self.agent.systemctl.assert_not_called()
        self.assertEqual(self.agent.current.resolve(), self.old)
        self.assertEqual(u.read_json(self.agent.status_path)['phase'], 'deferred')
        self.assertFalse(self.agent.maintenance.exists())

    def test_interrupted_first_migration_restores_legacy_unit_and_removes_current(self):
        u.atomic_json(self.agent.journal, {'phase':'activating', 'candidate':manifest(),
                                         'previous':None, 'unit':'legacy-unit'})
        self.agent.healthy.return_value = False
        self.agent.recover()
        self.assertFalse(self.agent.current.exists())
        self.assertEqual(self.agent.unit.read_text(), 'legacy-unit')

    def test_reboot_after_successful_activation_commits_existing_healthy_candidate(self):
        u.atomic_json(self.agent.journal, {'phase':'activating', 'candidate':manifest(),
                                         'previous':str(self.old), 'unit':'legacy-unit'})
        self.agent.recover()
        self.agent.systemctl.assert_not_called()
        self.assertEqual(u.read_json(self.agent.agent/'installed.json')['version'], '0.2.0')

    @patch.object(u, 'verify_manifest')
    @patch.object(u, 'download', return_value=b'fixture')
    def test_same_version_downgrade_and_rejected_release_never_install(self, _, verify):
        u.atomic_json(self.agent.agent/'installed.json', manifest('0.3.0'))
        (self.agent.agent/'public-key.pem').write_bytes(b'fixture')
        self.agent.prepare = Mock()
        for ver in ['0.2.0', '0.3.0']:
            verify.return_value = manifest(ver)
            self.agent.run()
        u.atomic_json(self.agent.agent/'rejected.json', manifest('0.4.0'))
        verify.return_value = manifest('0.4.0')
        self.agent.run()
        self.agent.prepare.assert_not_called()

    def test_idle_requires_fresh_stopped_motors(self):
        def state(available, direction):
            return {'devices':[{'kind':'blind', 'available':available, 'state':{'active_direction':direction}}]}
        self.assertTrue(u.idle_state(state(True, 'stopped')))
        for available, direction in [(False,'stopped'), (True,'up'), (True,'unknown')]:
            self.assertFalse(u.idle_state(state(available,direction)))

    @patch.object(u, 'extract_bundle')
    @patch.object(u, 'download', return_value=b'fixture')
    def test_preparation_links_existing_data_and_keeps_each_dependency_environment_separate(self, _, extract):
        def extracted(raw, manifest, destination):
            code = destination/'casa_control'; code.mkdir()
            (code/'package.json').write_text('{}')
            (code/'package-lock.json').write_text('{}')
        extract.side_effect = extracted
        self.agent.command = Mock()
        self.agent.command_version = Mock(return_value='0.2.0')
        target = self.agent.prepare(manifest())
        self.assertEqual((target/'.local').resolve(), self.agent.private.resolve())
        self.assertEqual(u.read_json(self.private)['live_counter'], 123456)
        calls = self.agent.command.call_args_list
        self.assertEqual(calls[0].args[0][-1], str(target/'.venv'))
        self.assertIn(str(target/'.matter'), calls[2].args[0])
        self.assertEqual(self.agent.current.resolve(), self.old)
        self.agent.systemctl.assert_not_called()

    @patch.object(u, 'local_json', return_value={'ready':True})
    def test_interruption_after_stop_restores_previous_unit(self, _):
        called = []
        def systemctl(*args):
            called.append(args)
            if args == ('daemon-reload',) and called.count(args) == 1:
                raise RuntimeError('Simulated activation failure')
        self.agent.systemctl.side_effect = systemctl
        self.agent.healthy.return_value = False
        with self.assertRaises(RuntimeError): self.agent.activate(manifest(), self.target)
        self.assertEqual(self.agent.current.resolve(), self.old)
        self.assertEqual(self.agent.unit.read_text(), 'previous-unit')
        self.assertFalse(self.agent.journal.exists())


class UpdateApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_maintenance_blocks_actuation_and_health_never_sends_commands(self):
        from aiohttp.test_utils import TestClient, TestServer
        from casa_control.server import create_app, PROVIDERS
        from casa_control.model import Home
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as tmp:
            home = Home(Path(tmp))
            home.add({'id':'light','name':'Test','kind':'light','brand':'BTicino','room':'soggiorno','serial':'test'})
            home.update('light', {'on':False})
            app = create_app(home, live=False)
            app[PROVIDERS] = Mock(command=AsyncMock())
            async with TestClient(TestServer(app)) as client:
                state = await (await client.get('/api/state')).json()
                u.atomic_json(home.data/'update-maintenance.json', {'until':time.time()+60})
                response = await client.post('/api/devices/light/command', json={'action':'on','value':True},
                                             headers={'X-Casa-Token':state['token']})
                self.assertEqual(response.status, 503)
                self.assertEqual((await (await client.get('/api/health')).json())['target'], u.TARGET)
                self.assertTrue((await (await client.get('/api/update-readiness')).json())['ready'])
                app[PROVIDERS].command.assert_not_awaited()

    async def test_updates_check_rejects_bad_signature_without_installing(self):
        from aiohttp.test_utils import TestClient, TestServer
        from casa_control.server import create_app
        from casa_control.model import Home
        with tempfile.TemporaryDirectory() as tmp:
            home = Home(Path(tmp))
            async with TestClient(TestServer(create_app(home, live=False))) as client:
                state = await (await client.get('/api/state')).json()
                with patch('casa_control.server.download', return_value=b'{}'):
                    result = await client.post('/api/updates/check', json={}, headers={'X-Casa-Token':state['token']})
                self.assertEqual(result.status, 502)
                self.assertFalse((home.data/'update-status.json').exists())


if __name__ == '__main__': unittest.main()
