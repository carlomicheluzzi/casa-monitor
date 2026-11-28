#!/usr/bin/env python3
"""Read Sonoff LAN state; interactive eWeLink login only to obtain device keys.

Uses the MIT-licensed SonoffLAN provider, pinned under .local/sonoff-tools/.
No relay commands, configuration changes, resets, or firmware operations.
Passwords and account tokens are never persisted. Keys stay in .local/sonoff/.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import getpass
import importlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import types
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT/".local/sonoff-tools"
PRIVATE = ROOT/".local/sonoff"
CACHE = PRIVATE/"device-keys.json"
PROVIDER_REVISION = "5f376c25c89fcd7cd198d2e4b6fb5bb4a24a2a6c"
CLOUD_HOSTS = {"eu-apia.coolkit.cc", "us-apia.coolkit.cc", "as-apia.coolkit.cc", "cn-apia.coolkit.cn"}


def allowed_cloud_request(method, url):
    u = urlsplit(str(url))
    return (u.scheme == "https" and u.hostname in CLOUD_HOSTS and u.port in (None, 443)
            and not u.username and not u.password and not u.fragment
            and (method, u.path) in {("POST", "/v2/user/login"),
                                     ("GET", "/v2/family"), ("GET", "/v2/device/thing")})


class ReadOnlyCloudSession:
    """Allowlist isolates the provider's login/inventory methods from device control."""
    def __init__(self, session):
        self.session = session

    async def request(self, method, url, **kwargs):
        if not allowed_cloud_request(method, url):
            raise ValueError("Operazione cloud non consentita nello script di lettura")
        kwargs["allow_redirects"] = False
        response = await self.session.request(method, url, **kwargs)
        if response.status != 200:
            response.release()
            raise RuntimeError("Risposta HTTP eWeLink non valida")
        return response

    async def post(self, url, **kwargs):
        return await self.request("POST", url, **kwargs)

    async def get(self, url, **kwargs):
        return await self.request("GET", url, **kwargs)


def provider_modules():
    package = types.ModuleType("casa_sonoff_provider")
    package.__path__ = [str(TOOLS/"provider")]
    sys.modules.setdefault(package.__name__, package)
    cloud = importlib.import_module(package.__name__+".cloud")
    local = importlib.import_module(package.__name__+".local")
    return cloud, local


def save_private(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(value, out, indent=2, ensure_ascii=False)
            out.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def device_for_cache(device):
    result = {k: device[k] for k in ("deviceid", "name", "brandName", "productModel", "devicekey") if k in device}
    extra = device.get("extra")
    if isinstance(extra, dict) and isinstance(extra.get("uiid"), int):
        result["uiid"] = extra["uiid"]
    return result


def safe_state(data):
    result = {k: data[k] for k in ("switch", "online", "power", "voltage", "current") if k in data}
    if isinstance(data.get("switches"), list):
        result["switches"] = [{k: outlet[k] for k in ("outlet", "switch") if k in outlet}
                              for outlet in data["switches"] if isinstance(outlet, dict)]
    return result


def native_announcement(did):
    from lan_inventory import command, addresses
    name = "eWeLink_"+did
    # Prime Bonjour's service cache; some older MINI units answer discovery
    # more reliably than a standalone SRV/TXT lookup.
    command(["/usr/bin/dns-sd", "-B", "_ewelink._tcp", "local."], 3)
    output = command(["/usr/bin/dns-sd", "-L", name, "_ewelink._tcp", "local."], 7)
    match = re.search(r"can be reached at (\S+):(\d+) \(interface \d+\)", output)
    if not match:
        return None
    host, port = match.groups()
    props = {key: re.sub(r"\\(.)", r"\1", value) for key, value in
             re.findall(r"(?:^|\s)([\w#-]+)=((?:\\.|[^\s])*)", output)}
    # The ciphertext is used in memory only, never logged or persisted.
    return {"properties": props, "addresses": addresses(host), "port": int(port)}


async def read_lan(device, decrypt):
    did = device["deviceid"]
    info = await asyncio.to_thread(native_announcement, did)
    result = {k: device[k] for k in ("deviceid", "name", "productModel", "uiid") if k in device}
    if not info:
        return dict(result, status="Nessun annuncio LAN completo nel tempo disponibile")
    props = info["properties"]
    # Cryptographic binding uses the key of the exact device ID selected.
    if props.get("id", "").lower() != did.lower():
        raise ValueError("Identità dell'annuncio LAN inattesa")
    result["addresses"] = info["addresses"]
    result["port"] = info["port"]
    raw = "".join(props.get("data"+str(i), "") for i in range(1, 5))
    if not raw:
        return dict(result, status="Annuncio trovato; stato non incluso")
    if props.get("encrypt") == "true":
        key = device.get("devicekey")
        if not key:
            return dict(result, status="Chiave LAN non disponibile per questo account")
        state = json.loads(decrypt({"data": raw, "iv": props["iv"]}, key))
    else:
        state = json.loads(raw)
    if not isinstance(state, dict):
        raise ValueError("Formato stato Sonoff inatteso")
    result.update(status="Stato decifrato dalla LAN", source="LAN mDNS", sequence=props.get("seq"), state=safe_state(state))
    return result


async def run(args, selected, username=None, password=None):
    import aiohttp
    cloud_module, local_module = provider_modules()
    cached = json.loads(CACHE.read_text()) if CACHE.exists() else {"schema": 1, "devices": []}
    if args.login:
        print("Accesso HTTPS a eWeLink e recupero dell'inventario…", flush=True)
        async with aiohttp.ClientSession(trust_env=False) as session:
            provider = cloud_module.XRegistryCloud(ReadOnlyCloudSession(session))
            try:
                await provider.login(username, password, country_code=args.country_code)
                homes = await provider.get_homes()
                devices = await provider.get_devices(list(homes))
                matching = [device_for_cache(d) for d in devices if d.get("deviceid") in selected]
            finally:
                # No session token or password is written to a file or output.
                provider.auth = None
        if not matching:
            raise ValueError("Nessuno degli ID LAN selezionati risulta accessibile da questo account")
        by_id = {d["deviceid"]: d for d in cached.get("devices", [])}
        by_id.update({d["deviceid"]: d for d in matching})
        cached = {"schema": 1, "devices": list(by_id.values())}
        save_private(CACHE, cached)
        print("Chiavi dei dispositivi selezionati salvate nella cartella privata.", flush=True)
    chosen = [d for d in cached.get("devices", []) if d.get("deviceid") in selected]
    missing = selected-{d["deviceid"] for d in chosen}
    if missing:
        print("Chiave da recuperare con --login per:", ", ".join(sorted(missing)))
    if not chosen:
        raise ValueError("Eseguire il comando con --login per il primo accesso")
    results = await asyncio.gather(*(read_lan(d, local_module.decrypt) for d in chosen), return_exceptions=True)
    report = {"observed_at_utc": datetime.now(timezone.utc).isoformat(), "provider_revision": PROVIDER_REVISION, "devices": []}
    for device, result in zip(chosen, results):
        if isinstance(result, Exception):
            result = {"deviceid": device["deviceid"], "name": device.get("name", "Sonoff"),
                      "status": "Lettura LAN non riuscita", "error_type": type(result).__name__}
        report["devices"].append(result)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    save_private(PRIVATE/"last-readings.json", report)
    return 0 if all("state" in r for r in report["devices"]) and not missing else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--device", help="ID eWeLink di 10 cifre/caratteri esadecimali")
    group.add_argument("--all-lan", action="store_true", help="Seleziona soltanto gli ID scoperti sulla LAN attuale")
    group.add_argument("--check-setup", action="store_true", help="Verifica moduli senza rete o credenziali")
    parser.add_argument("--login", action="store_true", help="Chiede le credenziali nel Terminale; non salva password o token")
    parser.add_argument("--country-code", default="+39", help="Prefisso del paese dell'account eWeLink, predefinito +39")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    if args.check_setup:
        provider_modules()
        print("Provider SonoffLAN e dipendenze pronti; nessun accesso alla rete.")
        return 0
    if args.device and not re.fullmatch(r"[0-9a-fA-F]{10}", args.device):
        parser.error("ID dispositivo non valido")
    cloud_module, _ = provider_modules()
    if args.country_code not in cloud_module.REGIONS:
        parser.error("Prefisso paese non supportato dal provider")
    if args.device:
        selected = {args.device.lower()}
    else:
        from lan_inventory import browse
        print("Ricerca dei Sonoff presenti sulla LAN…", flush=True)
        selected = {r["instance"][8:18].lower() for r in browse("_ewelink._tcp")
                    if re.fullmatch(r"eWelink_[0-9a-f]{10}", r["instance"], re.IGNORECASE)}
        if not selected:
            raise ValueError("Nessun Sonoff annunciato nella LAN")
    username = password = None
    if args.login:
        if not sys.stdin.isatty():
            raise ValueError("L'accesso richiede il Terminale interattivo del Mac")
        username = input("Email o numero di telefono dell'account eWeLink: ").strip()
        if username.lower() == "token" or not username:
            raise ValueError("Inserire l'account eWeLink, non un token")
        password = getpass.getpass("Password eWeLink (non viene mostrata né salvata): ")
        if not password:
            raise ValueError("Password vuota")
    try:
        return asyncio.run(run(args, selected, username, password))
    finally:
        username = password = None


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nOperazione interrotta.")
        sys.exit(130)
    except ModuleNotFoundError:
        print("Usare .local/sonoff-tools/venv312/bin/python3 per eseguire questo script.", file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        # Provider exceptions can contain server text; keep it out of logs.
        print("Operazione non riuscita ("+type(exc).__name__+"). Verificare account, paese e connessione.", file=sys.stderr)
        sys.exit(1)
