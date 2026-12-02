#!/usr/bin/env python3
"""Build signed Raspberry artifacts from committed, allowlisted source files only."""
import argparse
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--init-key', action='store_true')
    parser.add_argument('--commit', default='HEAD')
    args = parser.parse_args()
    key_path = ROOT/'.local/casa-control-release-signing/private.pem'
    public_path = ROOT/'casa_control/update-public-key.pem'
    if args.init_key:
        if key_path.exists() or public_path.exists():
            raise SystemExit('Chiave già presente: non viene sostituita.')
        key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        key = Ed25519PrivateKey.generate()
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        key_path.chmod(0o600)
        public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        print('Chiave Raspberry creata. Solo la chiave pubblica va in Git.')
        return
    commit = git('rev-parse', args.commit).decode().strip()
    # Use the updater belonging to this commit, not a dirty worktree's schema.
    import types
    updater = types.ModuleType('release_updater')
    exec(compile(git('show', commit+':casa_control/updater.py'), 'updater.py', 'exec'), updater.__dict__)
    init = git('show', commit+':casa_control/__init__.py').decode()
    namespace = {}
    exec(compile(init, '__init__.py', 'exec'), namespace)
    ver = namespace['VERSION']
    updater.version(ver)
    tag = 'casa-control-v'+ver
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    public = git('show', commit+':casa_control/update-public-key.pem')
    if key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo) != public:
        raise SystemExit('Chiave privata diversa dalla chiave pubblica del commit.')
    output = ROOT/'.local/casa-control-releases'/ver
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = {}
    for path in git('ls-tree', '-r', '--name-only', commit).decode().splitlines():
        if updater.allowed_file(path):
            files[path] = git('show', commit+':'+path)
    meta = dict(target=updater.TARGET, version=ver, commit=commit)
    files['release.json'] = (json.dumps(meta, sort_keys=True)+'\n').encode()
    data = io.BytesIO()
    with gzip.GzipFile(fileobj=data, mode='wb', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as archive:
            for name, raw in sorted(files.items()):
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode, entry.mtime = len(raw), 0o600, 0
                archive.addfile(entry, io.BytesIO(raw))
    raw = data.getvalue()
    name = f'casa-control-{ver}-rpi5-arm64.tar.gz'
    (output/name).write_bytes(raw)
    manifest = dict(schema=1, channel='stable', **meta, url=updater.bundle_url(ver),
                    size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    payload = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    signed = json.dumps(dict(payload=base64.b64encode(payload).decode(),
                             signature=base64.b64encode(key.sign(payload)).decode()), indent=2)+'\n'
    (output/'casa-control-manifest.json').write_text(signed)
    template = git('show', commit+':casa_control/deploy/enable_remote_updates.py').decode()
    bootstrap = template.replace('@SOURCE_COMMIT@', commit).replace('@UPDATER_SHA256@', hashlib.sha256(files['casa_control/updater.py']).hexdigest()).replace('@PUBLIC_KEY@', public.decode())
    (output/'enable-remote-updates.py').write_text(bootstrap)
    (output/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in (output/name, output/'casa-control-manifest.json', output/'enable-remote-updates.py')))
    print(json.dumps(dict(output=str(output), tag=tag, commit=commit, files=len(files), size=len(raw)), indent=2))


if __name__ == '__main__':
    main()
