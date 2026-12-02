"""Signed Raspberry-only pull updates. Also runs as a pinned, standalone user service.

No device credentials, root privileges, inbound ports or git working tree required.
Release code and dependencies are isolated; .local always points to existing live data.
"""
import argparse
import base64
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.request
from urllib.parse import urlsplit

REPOSITORY = 'carlomicheluzzi/casa-monitor'
BRANCH = 'codex/casa-control-10'
TARGET = 'casa-control-rpi5-arm64'
FEED_URL = f'https://raw.githubusercontent.com/{REPOSITORY}/{BRANCH}/casa_control/releases/stable.json'
MAX_BUNDLE = 20_000_000
MAX_UNPACKED = 50_000_000
CORE_FILES = {'sonoff_probe.py', 'bticino_probe.py', 'lan_inventory.py', 'release.json',
              'casa_control/requirements.txt', 'casa_control/package.json',
              'casa_control/package-lock.json', 'casa_control/matter_worker.cjs',
              'casa_control/update-public-key.pem'}
STATIC_FILES = {'index.html', 'app.js', 'style.css', 'manifest.webmanifest'}


def allowed_file(name):
    p = PurePosixPath(name)
    if str(p) != name or p.is_absolute() or any(v.startswith('.') for v in p.parts):
        return False
    return (name in CORE_FILES or
            len(p.parts) == 2 and p.parts[0] == 'casa_control' and p.suffix == '.py' or
            len(p.parts) == 3 and p.parts[:2] == ('casa_control', 'static') and p.name in STATIC_FILES)


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', value):
        raise ValueError('Versione non valida')
    return tuple(map(int, value.split('.')))


def bundle_url(ver):
    version(ver)
    return f'https://github.com/{REPOSITORY}/releases/download/casa-control-v{ver}/casa-control-{ver}-rpi5-arm64.tar.gz'


def verify_manifest(raw, public_key):
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature
    try:
        if len(raw) > 32768:
            raise ValueError()
        envelope = json.loads(raw)
        payload = base64.b64decode(envelope['payload'], validate=True)
        signature = base64.b64decode(envelope['signature'], validate=True)
        key = load_pem_public_key(public_key)
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError()
        key.verify(signature, payload)
        m = json.loads(payload)
        version(m['version'])
        if (m['schema'] != 1 or m['target'] != TARGET or m['channel'] != 'stable' or
                m['url'] != bundle_url(m['version']) or
                not re.fullmatch(r'[0-9a-f]{64}', m['sha256']) or
                not re.fullmatch(r'[0-9a-f]{40}', m['commit']) or
                type(m['size']) is not int or not 1 <= m['size'] <= MAX_BUNDLE):
            raise ValueError()
        return m
    except (ValueError, KeyError, TypeError, InvalidSignature):
        raise ValueError('Manifest Casa Control non valido o firma non verificata') from None


def approved_url(url):
    u = urlsplit(url)
    return (u.scheme == 'https' and u.hostname in {
        'github.com', 'raw.githubusercontent.com', 'release-assets.githubusercontent.com',
        'objects.githubusercontent.com'} and u.port in (None, 443) and
        not u.username and not u.password and not u.fragment)


class GithubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not approved_url(newurl):
            raise ValueError('Redirect aggiornamento rifiutato')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    if not approved_url(url):
        raise ValueError('URL aggiornamento rifiutato')
    # Do not forward proxy/environment credentials to a release server.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), GithubRedirect())
    req = urllib.request.Request(url, headers={'User-Agent': 'Casa-Control-Updater/1', 'Cache-Control': 'no-cache'})
    with opener.open(req, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Pacchetto troppo grande')
    return data


def extract_bundle(raw, manifest, destination):
    if len(raw) != manifest['size'] or hashlib.sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('Checksum o dimensione pacchetto errati')
    destination = Path(destination)
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
        members, names, size = [], set(), 0
        for member in archive:
            size += member.size
            if (not member.isfile() or not allowed_file(member.name) or
                    member.name in names or size > MAX_UNPACKED or len(members) >= 100):
                raise ValueError('Contenuto pacchetto non consentito')
            names.add(member.name)
            members.append(member)
        if not {'release.json', 'casa_control/server.py', 'casa_control/__init__.py',
                'casa_control/requirements.txt', 'casa_control/package-lock.json'} <= names:
            raise ValueError('Pacchetto incompleto')
        for member in members:
            target = destination/member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source:
                target.write_bytes(source.read())
            target.chmod(0o600)
    meta = read_json(destination/'release.json')
    if meta != {k: manifest[k] for k in ('target', 'version', 'commit')}:
        raise ValueError('Identità pacchetto errata')


def read_json(path):
    try:
        path = Path(path)
        if path.stat().st_size > 32768:
            return {}
        result = json.loads(path.read_text())
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, pending = tempfile.mkstemp(dir=path.parent, prefix='.pending-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(pending):
            os.unlink(pending)


def replace_link(path, target):
    pending = path.with_name(path.name+'.pending')
    pending.unlink(missing_ok=True)
    pending.symlink_to(target, target_is_directory=True)
    os.replace(pending, path)


def local_json(endpoint):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:8780/api/'+endpoint, timeout=3) as response:
        data = response.read(500001)
    if len(data) > 500000:
        raise ValueError('Risposta locale troppo grande')
    return json.loads(data)


def idle_state(state):
    """Legacy migration only: stale/unknown motor states defer installation."""
    return all(d.get('available') and d.get('state', {}).get('active_direction') == 'stopped'
               for d in state.get('devices', []) if d.get('kind') == 'blind')


class Updater:
    def __init__(self, config):
        self.root = Path(config['project']).resolve()
        self.share = Path(config['share']).resolve()
        self.private = self.root/'.local'
        self.current = self.share/'current'
        self.releases = self.share/'releases'
        self.agent = self.share/'updater'
        self.status_path = self.private/'casa-control/update-status.json'
        self.maintenance = self.private/'casa-control/update-maintenance.json'
        self.journal = self.agent/'transaction.json'
        self.unit = Path.home()/'.config/systemd/user/casa-control.service'
        self.node = self.share/'node/bin/node'

    def status(self, phase, message, **extra):
        atomic_json(self.status_path, dict(enabled=True, phase=phase, message=message,
                                         checked_at=time.time(), **extra))

    def systemctl(self, *args):
        subprocess.run(['/usr/bin/systemctl', '--user', *args], check=True,
                       timeout=40, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def command(self, args, cwd, env):
        subprocess.run(args, cwd=cwd, env=env, check=True, timeout=600,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def prepare(self, manifest):
        self.releases.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = self.releases/manifest['version']
        if target.exists():
            # Only reuse a fully prepared candidate from an interrupted check.
            if read_json(target/'.prepared.json') == manifest:
                return target
            if self.current.is_symlink() and self.current.resolve() == target:
                raise ValueError('Versione attiva non modificabile')
            shutil.rmtree(target)
        target.mkdir(mode=0o700)
        raw = download(manifest['url'], manifest['size'])
        extract_bundle(raw, manifest, target)
        # No copying/rollback of live pairing state, Matter counters or SQLite.
        (target/'.local').symlink_to(self.private, target_is_directory=True)
        env = dict(os.environ, PATH=str(self.node.parent)+':/usr/bin:/bin',
                   CASA_MATTER_PACKAGE=str(target/'.matter/package.json'))
        python = target/'.venv/bin/python'
        self.command(['/usr/bin/python3', '-m', 'venv', str(target/'.venv')], target, env)
        self.command([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                      '--only-binary=:all:', '-r', 'casa_control/requirements.txt'], target, env)
        matter = target/'.matter'
        matter.mkdir()
        for name in ('package.json', 'package-lock.json'):
            shutil.copyfile(target/'casa_control'/name, matter/name)
        self.command([str(self.node.parent/'npm'), 'ci', '--prefix', str(matter),
                      '--ignore-scripts', '--no-audit', '--no-fund'], target, env)
        # Import checks do NOT construct Home/Providers or start a Matter controller.
        self.command([str(python), '-c', 'import casa_control.server; from sonoff_probe import provider_modules; provider_modules()'], target, env)
        self.command([str(self.node), '--check', 'casa_control/matter_worker.cjs'], target, env)
        self.command([str(self.node), '-e', "const r=require('module').createRequire(process.env.CASA_MATTER_PACKAGE);r('@matter/main');r('@project-chip/matter.js');"], target, env)
        if self.command_version(target) != manifest['version']:
            raise ValueError('Versione Python diversa dal manifest')
        atomic_json(target/'.prepared.json', manifest)
        return target

    def command_version(self, target):
        return subprocess.check_output([str(target/'.venv/bin/python'), '-c',
                                        'from casa_control import VERSION; print(VERSION)'],
                                       cwd=target, timeout=20, text=True).strip()

    def service_text(self):
        return f'''[Unit]
Description=Casa Control Raspberry panel (signed releases)
StartLimitIntervalSec=0
[Service]
Type=exec
WorkingDirectory={self.current}
Environment=PATH={self.node.parent}:/usr/local/bin:/usr/bin:/bin
Environment=CASA_MATTER_PACKAGE={self.current}/.matter/package.json
Environment=CASA_UPDATE_SHARE={self.share}
Environment=PYTHONUNBUFFERED=1
ExecStart={self.current}/.venv/bin/python -m casa_control.server
Restart=always
RestartSec=5
TimeoutStopSec=25
UMask=0077
NoNewPrivileges=yes
[Install]
WantedBy=default.target
'''

    def healthy(self, expected, attempts=30):
        for _ in range(attempts):
            try:
                h = local_json('health')
                if all(h.get(k) == expected[k] for k in ('version', 'target', 'commit')):
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def recover(self):
        transaction = read_json(self.journal)
        if not transaction:
            return
        # A power loss after activation may have left either release running.
        if transaction.get('phase') == 'activating' and self.healthy(transaction['candidate'], attempts=2):
            self.finish(transaction['candidate'])
            return
        self.systemctl('stop', 'casa-control.service')
        previous = transaction['previous']
        if previous:
            replace_link(self.current, previous)
        else:
            self.current.unlink(missing_ok=True)
        self.unit.write_text(transaction['unit'])
        self.unit.chmod(0o600)
        self.systemctl('daemon-reload')
        self.systemctl('start', 'casa-control.service')
        atomic_json(self.agent/'rejected.json', transaction['candidate'])
        self.status('rolled-back', 'Avvio non riuscito: ripristinata la versione precedente.',
                    rejected_version=transaction['candidate']['version'])
        self.journal.unlink()
        self.maintenance.unlink(missing_ok=True)

    def finish(self, manifest):
        atomic_json(self.agent/'installed.json', manifest)
        self.status('installed', 'Versione firmata installata; servizio locale verificato.',
                    installed_version=manifest['version'], source_commit=manifest['commit'])
        self.journal.unlink(missing_ok=True)
        self.maintenance.unlink(missing_ok=True)

    def activate(self, manifest, target):
        atomic_json(self.maintenance, {'until': time.time()+180})
        try:
            # Finish in-flight commands and defer if a shutter is moving/unknown.
            ready = False
            for _ in range(10):
                try:
                    ready = local_json('update-readiness').get('ready') is True
                except Exception:
                    # The first migration from 0.1.0 lacks this endpoint.
                    legacy = local_json('state')
                    ready = legacy.get('version') == '0.1.0' and idle_state(legacy)
                if ready:
                    break
                time.sleep(2)
            if not ready:
                self.status('deferred', 'Aggiornamento rinviato: attendi tapparelle ferme e stati aggiornati.',
                            available_version=manifest['version'])
                return
            transaction = dict(phase='activating', candidate=manifest,
                               previous=str(self.current.resolve()) if self.current.is_symlink() else None,
                               unit=self.unit.read_text())
            atomic_json(self.journal, transaction)
            self.systemctl('stop', 'casa-control.service')
            replace_link(self.current, target)
            self.unit.write_text(self.service_text())
            self.unit.chmod(0o600)
            self.systemctl('daemon-reload')
            self.systemctl('start', 'casa-control.service')
            if not self.healthy(manifest):
                self.recover()
                return
            self.finish(manifest)
            # Reload HTML/JS only after the backend has passed its health check.
            self.systemctl('try-restart', 'casa-control-kiosk.service')
        except Exception:
            if self.journal.exists():
                self.recover()
            raise
        finally:
            if not self.journal.exists():
                self.maintenance.unlink(missing_ok=True)

    def run(self, check_only=False):
        self.agent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.agent/'update.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            self.recover()
            manifest = verify_manifest(download(FEED_URL, 32768), (self.agent/'public-key.pem').read_bytes())
            installed = read_json(self.agent/'installed.json')
            if installed and version(manifest['version']) <= version(installed['version']):
                self.status('current', 'Casa Control è aggiornato.', installed_version=installed['version'])
                return
            if read_json(self.agent/'rejected.json').get('version') == manifest['version']:
                self.status('rolled-back', 'Questa versione ha fallito l’avvio; attendo una release successiva.',
                            rejected_version=manifest['version'])
                return
            if check_only:
                self.status('available', 'Release firmata disponibile.', available_version=manifest['version'])
                return
            if platform.system() != 'Linux' or platform.machine() != 'aarch64':
                raise ValueError('Installazione riservata al Raspberry Pi 64 bit')
            self.status('preparing', 'Preparazione aggiornamento; il pannello continua a funzionare.',
                        available_version=manifest['version'])
            self.activate(manifest, self.prepare(manifest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    updater = Updater(read_json(args.config))
    try:
        updater.run(check_only=args.check)
    except Exception:
        # No exception bodies: dependencies/network errors may contain private paths.
        updater.status('error', 'Aggiornamento non applicato. Riproverò al prossimo controllo.')
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
