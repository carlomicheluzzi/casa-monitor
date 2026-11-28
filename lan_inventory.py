#!/usr/bin/env python3
"""Read-only macOS Bonjour inventory. No pairing or device commands.

Private reports go to .local/lan-inventory/ (excluded from Git).
Uses macOS dns-sd, no third-party dependencies and no account credentials.
Default scope: HomeKit/BTicino, Sonoff/eWeLink, Thread and Matter.
Pass --include-shelly to also discover HTTP services and read Shelly meters.
"""
import argparse
import concurrent.futures
from datetime import datetime, timezone
import http.client
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import time

ROOT = Path(__file__).resolve().parent
SERVICES = ("_http._tcp", "_shelly._tcp", "_hap._tcp", "_ewelink._tcp",
            "_meshcop._udp", "_matter._tcp", "_matterc._udp")
# Do not retain arbitrary TXT data: vendors may advertise tokens or ciphertext.
TXT_KEYS = {"md", "pv", "sf", "ff", "ci", "c#", "s#", "txtvers", "id",
            "type", "encrypt", "apivers", "version", "gen", "model", "fw_id",
            "arch", "app", "auth_en", "nn", "vn", "mn", "tv", "SII", "SAI",
            "SAT", "T", "ICD", "VP", "DT", "DN", "D", "CM", "RI"}


def command(args, timeout=5):
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        out = proc.communicate(timeout=timeout)[0]
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            out = proc.communicate(timeout=2)[0]
        except subprocess.TimeoutExpired:
            proc.kill()
            out = proc.communicate()[0]
    # Thread TXT records can include arbitrary binary bytes, not UTF-8 strings.
    return out.decode("utf-8", errors="backslashreplace")


def network():
    route = command(["/sbin/route", "-n", "get", "default"])
    match = re.search(r"interface:\s+(\w+)", route)
    if not match:
        raise RuntimeError("Interfaccia non leggibile: eseguire con accesso alla rete locale del Mac.")
    interface = match.group(1)
    config = command(["/sbin/ifconfig", interface])
    address = re.search(r"inet (\d+\.\d+\.\d+\.\d+) netmask (0x[0-9a-f]+)", config)
    if not address:
        raise RuntimeError("Nessun indirizzo IPv4 sull'interfaccia predefinita.")
    ip, mask = address.groups()
    subnet = ipaddress.ip_network((ip, int(mask, 16).bit_count()), strict=False)
    if not subnet.is_private or subnet.num_addresses > 4096:
        raise RuntimeError("Attesa una sottorete privata domestica di dimensioni limitate.")
    gateway = re.search(r"gateway:\s+([\d.]+)", route)
    return {"interface": interface, "ipv4": ip, "subnet": str(subnet),
            "gateway": gateway.group(1) if gateway else None}


def browse(service):
    out = command(["/usr/bin/dns-sd", "-B", service, "local."], 8)
    records = {}
    for line in out.splitlines():
        parts = line.split(None, 6)
        if len(parts) != 7 or parts[1] not in ("Add", "Rmv"):
            continue
        _, action, _, interface, domain, _, instance = parts
        key = (interface, domain, instance)
        if action == "Rmv":
            records.pop(key, None)
        else:
            records[key] = {"service": service, "instance": instance,
                            "interface_index": interface, "domain": domain}
    return list(records.values())


def resolve(record):
    out = command(["/usr/bin/dns-sd", "-L", record["instance"],
                   record["service"], record["domain"]], 4)
    match = re.search(r"can be reached at (\S+):(\d+) \(interface (\d+)\)", out)
    result = dict(record)
    if not match:
        result["resolution"] = "Non risolto nel tempo disponibile"
        return result
    host, port, interface = match.groups()
    result.update(host=host, port=int(port), interface_index=interface)
    txt = {}
    # Escaped spaces remain part of their value. Only keep an explicit allowlist.
    for item in re.finditer(r"(?:^|\s)([\w#-]+)=((?:\\.|[^\s])*)", out):
        key, value = item.groups()
        if key in TXT_KEYS:
            txt[key] = value[:256]
    result["txt"] = txt
    return result


def addresses(host):
    if not host.lower().endswith(".local."):
        return []
    out = command(["/usr/bin/dns-sd", "-G", "v4v6", host], 3)
    found = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[1] != "Add":
            continue
        for token in parts[4:]:
            try:
                value = ipaddress.ip_address(token.split("%", 1)[0])
            except ValueError:
                continue
            if not value.is_global and not value.is_multicast and not value.is_unspecified:
                if value.version == 6 and not value.is_link_local:
                    # dns-sd prints %<0> for unscoped IPv6 addresses.
                    token = token.split("%", 1)[0]
                elif value.version == 6 and ("%" not in token or token.endswith("%<0>")):
                    token = token.split("%", 1)[0] + "%" + parts[3]
                found.add(token)
    return sorted(found)


def http_json(ip, port, path):
    # All requests are unauthenticated GETs; never follow redirects or use proxies.
    connection = http.client.HTTPConnection(ip, port, timeout=1.5)
    try:
        connection.request("GET", path, headers={"Connection": "close", "Accept": "application/json"})
        reply = connection.getresponse()
        if reply.status != 200:
            return {"http_status": reply.status}
        data = reply.read(65537)
        if len(data) > 65536:
            return {"error": "Risposta oltre il limite di 64 KiB"}
        parsed = json.loads(data)
        return parsed if isinstance(parsed, dict) else {"error": "JSON inatteso"}
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return {"error": type(exc).__name__}
    finally:
        connection.close()


def shelly_probe(record, subnet):
    host = record.get("host", "")
    if not host.lower().startswith("shelly") or record.get("port") != 80:
        return None
    ip = next((a for a in record["addresses"] if ":" not in a and ipaddress.ip_address(a) in subnet), None)
    if not ip:
        return None
    identity = http_json(ip, 80, "/shelly")
    if not (identity.get("mac") and (identity.get("type") or identity.get("model"))):
        return {"address": ip, "error": "Identità Shelly non verificata", "detail": identity.get("error", identity.get("http_status"))}
    generation = identity.get("gen", 1)
    result = {"address": ip, "identity": {key: identity[key] for key in
              ("type", "model", "mac", "id", "gen", "fw", "ver", "auth", "auth_en") if key in identity}}
    path = "/status" if generation == 1 else "/rpc/Shelly.GetStatus"
    status = http_json(ip, 80, path)
    # Retain readings and health only, not SSIDs, configuration, or vendor extras.
    safe = {key: status[key] for key in ("uptime", "ram_free", "ram_total", "fs_free", "temperature", "overtemperature", "http_status", "error") if key in status}
    for key, value in status.items():
        if key in ("emeters", "meters") and isinstance(value, list):
            safe[key] = [{k: meter[k] for k in ("power", "voltage", "current", "total", "total_returned", "is_valid") if k in meter} for meter in value if isinstance(meter, dict)]
        elif key.startswith(("switch:", "em:", "em1:", "emdata:", "em1data:")) and isinstance(value, dict):
            safe[key] = {k: value[k] for k in ("id", "output", "apower", "voltage", "current", "aenergy", "total_act_power", "total_act_energy", "act_power", "errors") if k in value}
    result["status"] = safe
    return result


def announced_tcp_check(record, subnet):
    if record["service"] not in ("_hap._tcp", "_ewelink._tcp") or "port" not in record:
        return None
    ip = next((a for a in record["addresses"] if ":" not in a and ipaddress.ip_address(a) in subnet), None)
    if not ip:
        return None
    result = {"instance": record["instance"], "service": record["service"],
              "address": ip, "port": record["port"]}
    try:
        with socket.create_connection((ip, record["port"]), timeout=1.5):
            result["tcp_connected"] = True
    except OSError as exc:
        result.update(tcp_connected=False, error=type(exc).__name__)
    if result["tcp_connected"] and record["service"] == "_hap._tcp":
        conn = http.client.HTTPConnection(ip, record["port"], timeout=1.5)
        try:
            conn.request("GET", "/accessories", headers={"Connection": "close"})
            # Status code only: no credentials, pairing, or accessory changes.
            result["unauthenticated_accessories_http_status"] = conn.getresponse().status
        except (OSError, http.client.HTTPException) as exc:
            result["accessories_error"] = type(exc).__name__
        finally:
            conn.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-shelly", action="store_true", help="Aggiunge gli Shelly, già operativi, all'inventario")
    args = parser.parse_args()
    if platform.system() != "Darwin":
        raise SystemExit("Questo script usa il Bonjour nativo di macOS.")
    started = time.monotonic()
    net = network()
    services = SERVICES if args.include_shelly else tuple(s for s in SERVICES if s not in ("_http._tcp", "_shelly._tcp"))
    print("Rete:", net["subnet"], "Mac:", net["ipv4"], flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
        batches = list(pool.map(browse, services))
        records = list(pool.map(resolve, [r for batch in batches for r in batch][:64]))
        hosts = sorted({r["host"] for r in records if "host" in r})
        resolved = dict(zip(hosts, pool.map(addresses, hosts)))
    for record in records:
        record["addresses"] = resolved.get(record.get("host"), [])
    # Probe at most one status per Shelly host; no relay control or authentication.
    subnet = ipaddress.ip_network(net["subnet"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        checks = list(pool.map(lambda r: announced_tcp_check(r, subnet), records))
    shelly = []
    seen = set()
    for record in records:
        host = record.get("host")
        if host in seen:
            continue
        probe = shelly_probe(record, subnet) if args.include_shelly else None
        if probe:
            seen.add(host)
            shelly.append(probe)
    arp = command(["/usr/sbin/arp", "-an"])
    neighbors = []
    for ip, mac, interface in re.findall(r"\(([\d.]+)\) at ([0-9a-f:]+) on (\w+)", arp):
        if ipaddress.ip_address(ip) in subnet and ip != str(subnet.broadcast_address) and interface == net["interface"]:
            neighbors.append({"ipv4": ip, "mac": mac, "interface": interface})
    report = {"started_at_utc": datetime.now(timezone.utc).isoformat(), "network": net,
              "services": records, "shelly_get_probes": shelly, "arp_neighbors": neighbors,
              "advertised_tcp_endpoint_checks": [r for r in checks if r],
              "duration_seconds": round(time.monotonic()-started, 1),
              "limits": ["Annunci Bonjour non equivalgono a dispositivi fisici distinti.",
                         "Nessuna autenticazione, associazione Matter/HomeKit o comando di commutazione.",
                         "Nessuna scansione delle porte della sottorete; nessun accesso al cloud.",
                         "Assenza di annunci non dimostra assenza del dispositivo."]}
    folder = ROOT/".local"/"lan-inventory"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True, mode=0o700)
    os.chmod(folder, 0o700)
    output = folder/"inventory.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
    os.chmod(output, 0o600)
    for service in services:
        group = [r for r in records if r["service"] == service]
        print(f"{service}: {len(group)} annunci")
        for r in group:
            print(" ", r["instance"], r.get("host", "non risolto"), r.get("port", ""), ", ".join(r["addresses"]))
    if args.include_shelly:
        print("Shelly interrogati:", len(shelly))
    for device in shelly:
        print(" ", device["address"], json.dumps(device.get("status", device), ensure_ascii=False))
    print("Rapporto privato:", output)


if __name__ == "__main__":
    main()
