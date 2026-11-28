#!/usr/bin/env python3
"""Pair a BTicino/Legrand HomeKit gateway and read its local accessories.

Pairing requires --pair and an interactive setup code. The code is not saved.
Controller keys and reports stay in .local/bticino/ with private permissions.
No light, shutter, outlet, identify, reset, or unpair commands are implemented.
Uses aiohomekit's IP transport with native macOS Bonjour discovery.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import getpass
import ipaddress
import json
import logging
from pathlib import Path
import re
import sys

from lan_inventory import browse, resolve, addresses, network
from sonoff_probe import save_private

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT/".local/bticino"
PAIRING = PRIVATE/"pairing.json"
LABELS = PRIVATE/"device-labels.json"
SERVICES = {"43": "luce", "47": "presa", "49": "interruttore", "8C": "tapparella"}
CHARACTERS = {"25": "on", "8": "brightness_percent", "6D": "current_position_percent",
              "7C": "target_position_percent", "72": "position_state", "8A": "obstruction_detected"}


def normalize_pin(value):
    if not re.fullmatch(r"(?:\d{8}|\d{3}-\d{2}-\d{3}|\d{4}\s\d{4})", value.strip()):
        raise ValueError("Codice HomeKit: occorrono otto cifre")
    digits = re.sub(r"\D", "", value)
    return digits[:3]+"-"+digits[3:5]+"-"+digits[5:]


def short_type(value):
    value = value.upper()
    if "-" in value and not value.endswith("-0000-1000-8000-0026BB765291"):
        return value
    try:
        return format(int(value.split("-")[0], 16), "X")
    except ValueError:
        return value


def gateway_record(expected_id):
    found = []
    for record in browse("_hap._tcp"):
        resolved = resolve(record)
        if resolved.get("txt", {}).get("id", "").lower() == expected_id.lower():
            found.append(resolved)
    if len(found) != 1:
        raise ValueError("Gateway richiesto non trovato univocamente via Bonjour")
    record = found[0]
    if "legrand" not in record["txt"].get("md", "").lower():
        raise ValueError("Modello del gateway inatteso")
    subnet = ipaddress.ip_network(network()["subnet"])
    ips = addresses(record["host"])
    record["addresses"] = [a for a in ips if ":" not in a and ipaddress.ip_address(a) in subnet]
    if not record["addresses"]:
        raise ValueError("Gateway fuori dalla sottorete IPv4 locale")
    return record


def description_from_record(record):
    from aiohomekit.zeroconf import HomeKitService
    from aiohomekit.model.categories import Categories
    from aiohomekit.model.feature_flags import FeatureFlags
    from aiohomekit.model.status_flags import StatusFlags
    txt = record["txt"]
    return HomeKitService(name=record["instance"], id=txt["id"].lower(),
                          model=txt.get("md", "Legrand Gateway"),
                          feature_flags=FeatureFlags(int(txt.get("ff", 0))),
                          status_flags=StatusFlags(int(txt.get("sf", 0))),
                          config_num=int(txt.get("c#", 0)), state_num=int(txt.get("s#", 0)),
                          category=Categories(int(txt.get("ci", 2))), protocol_version=txt.get("pv", "1.1"),
                          type="_hap._tcp.local.", address=record["addresses"][0],
                          addresses=record["addresses"], port=record["port"])


def summarize(accessories, values):
    summary = []
    for accessory in accessories:
        aid = accessory["aid"]
        accessory_name = "Accessorio "+str(aid)
        for service in accessory.get("services", []):
            if short_type(service["type"]) == "3E":
                for char in service.get("characteristics", []):
                    if short_type(char["type"]) == "23" and char.get("value"):
                        accessory_name = char["value"]
        for service in accessory.get("services", []):
            kind = short_type(service["type"])
            if kind not in SERVICES:
                continue
            item = {"aid": aid, "service_iid": service["iid"], "name": accessory_name,
                    "kind": SERVICES[kind], "source": "HomeKit LAN", "state": {}}
            for char in service.get("characteristics", []):
                ctype = short_type(char["type"])
                if ctype == "23" and char.get("value"):
                    # Legrand's service name is often the generic "Lightbulb";
                    # retain the more specific accessory name (Switch 1, etc.).
                    item["service_name"] = char["value"]
                if ctype not in CHARACTERS or "pr" not in char.get("perms", []):
                    continue
                current = values.get((aid, char["iid"]), {})
                if "value" in current:
                    item["state"][CHARACTERS[ctype]] = current["value"]
                elif "status" in current:
                    item.setdefault("read_errors", {})[CHARACTERS[ctype]] = current["status"]
            summary.append(item)
    return summary


def apply_labels(devices, gateway_id, labels):
    if labels.get("schema") != 1 or labels.get("gateway_id", "").lower() != gateway_id.lower():
        return devices
    for device in devices:
        key = str(device["aid"])+"."+str(device["service_iid"])
        name = labels.get("labels", {}).get(key)
        if isinstance(name, str) and name.strip():
            device.setdefault("homekit_name", device["name"])
            device["name"] = name.strip()
        room = labels.get("rooms", {}).get(key)
        if isinstance(room, str) and room.strip():
            device["room"] = room.strip()
    return devices


async def operate(args, record):
    from aiohomekit.characteristic_cache import CharacteristicCacheMemory
    from aiohomekit.controller.ip.controller import IpController
    from aiohomekit.controller.ip.discovery import IpDiscovery
    from aiohomekit.model.status_flags import StatusFlags
    description = description_from_record(record)
    # Native Bonjour has already resolved the endpoint; no BLE or Python mDNS
    # scanner is started. IP connections use the explicit verified description.
    controller = IpController(CharacteristicCacheMemory(), zeroconf_instance=None)
    discovery = IpDiscovery(controller, description)
    controller.discoveries[description.id] = discovery
    pairing = None
    try:
        if PAIRING.exists():
            saved = json.loads(PAIRING.read_text())
            if saved.get("gateway_id", "").lower() != description.id:
                raise ValueError("La chiave salvata appartiene a un altro gateway")
            data = dict(saved["pairing"])
            data.update(AccessoryIP=description.address, AccessoryIPs=description.addresses,
                        AccessoryPort=description.port)
            pairing = controller.load_pairing("bticino", data)
            if not pairing:
                raise ValueError("Chiave HomeKit IP non valida")
        else:
            if not args.pair:
                raise ValueError("Prima eseguire l'associazione con --pair")
            if not description.status_flags & StatusFlags.UNPAIRED:
                raise ValueError("Gateway già associato a un controller HomeKit; nessuna modifica eseguita")
            if not sys.stdin.isatty():
                raise ValueError("Il codice richiede un Terminale interattivo")
            pin = normalize_pin(getpass.getpass("Codice HomeKit di otto cifre (non viene mostrato né salvato): "))
            print("Associazione HomeKit locale in corso…", flush=True)
            try:
                finish = await asyncio.wait_for(discovery.async_start_pairing("bticino"), timeout=20)
                pairing = await asyncio.wait_for(finish(pin), timeout=30)
            finally:
                pin = None
            # Persist controller keys immediately, even if subsequent reads fail.
            save_private(PAIRING, {"schema": 1, "gateway_id": description.id, "pairing": dict(pairing.pairing_data)})
            print("Associazione riuscita; chiavi del controller salvate nella cartella privata.", flush=True)
        print("Lettura locale degli accessori e degli stati…", flush=True)
        accessories = await asyncio.wait_for(pairing.list_accessories_and_characteristics(), timeout=30)
        queries = [(a["aid"], c["iid"]) for a in accessories for s in a.get("services", [])
                   if short_type(s["type"]) in SERVICES for c in s.get("characteristics", [])
                   if short_type(c["type"]) in CHARACTERS and "pr" in c.get("perms", [])]
        values = await asyncio.wait_for(pairing.get_characteristics(queries), timeout=30) if queries else {}
        devices = summarize(accessories, values)
        if LABELS.exists():
            devices = apply_labels(devices, description.id, json.loads(LABELS.read_text()))
        report = {"observed_at_utc": datetime.now(timezone.utc).isoformat(), "gateway_id": description.id,
                  "address": description.address, "paired": True, "source": "HomeKit LAN",
                  "accessory_count": len(accessories), "devices": devices}
        save_private(PRIVATE/"accessories.json", {"accessories": accessories})
        save_private(PRIVATE/"last-readings.json", report)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    finally:
        if pairing:
            await pairing.close()
        await discovery.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-id", required=True, help="Identificativo HomeKit del gateway scoperto")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--discover", action="store_true")
    group.add_argument("--pair", action="store_true")
    group.add_argument("--read", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", args.gateway_id):
        parser.error("Identificativo HomeKit non valido")
    print("Ricerca del gateway HomeKit nella LAN…", flush=True)
    record = gateway_record(args.gateway_id)
    if args.discover:
        print(json.dumps(record, indent=2, ensure_ascii=False))
        return 0
    return asyncio.run(operate(args, record))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nOperazione interrotta.")
        sys.exit(130)
    except Exception as exc:
        # Avoid accidental output of credentials or key material from exceptions.
        print("Operazione HomeKit non riuscita ("+type(exc).__name__+").", file=sys.stderr)
        sys.exit(1)
