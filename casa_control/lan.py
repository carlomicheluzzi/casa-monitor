"""Casa Control LAN support. Keep the original macOS inventory tools unchanged."""
import asyncio
import ipaddress
import json
import platform
import subprocess
import threading
import time

_lock = threading.Lock()
_discovery = None


def run(args):
    return subprocess.check_output(args, timeout=5, text=True)


def network():
    if platform.system() == 'Darwin':
        from lan_inventory import network as native
        return native()
    routes = json.loads(run(['ip', '-j', '-4', 'route', 'show', 'default']))
    for route in sorted(routes, key=lambda r: r.get('metric', 0)):
        interface = route.get('dev')
        if not interface:
            continue
        interfaces = json.loads(run(['ip', '-j', '-4', 'address', 'show', 'dev', interface]))
        for item in interfaces:
            for address in item.get('addr_info', []):
                if address.get('family') != 'inet' or address.get('scope') != 'global':
                    continue
                ip = ipaddress.ip_address(address['local'])
                if not ip.is_private or ip.is_loopback:
                    continue
                return {'interface': interface, 'ipv4': str(ip),
                        'subnet': str(ipaddress.ip_network(f'{ip}/{address["prefixlen"]}', strict=False)),
                        'gateway': route.get('gateway')}
    raise RuntimeError('Nessuna rete locale IPv4 disponibile')


def addresses(host):
    if platform.system() == 'Darwin':
        from lan_inventory import addresses as native
        return native(host)
    if not host.lower().rstrip('.').endswith('.local'):
        return []
    try:
        output = run(['avahi-resolve-host-name', '-4', host.rstrip('.')])
        value = ipaddress.ip_address(output.split()[-1])
        return [str(value)] if value.is_private and not value.is_loopback else []
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return []


class Discovery:
    def __init__(self):
        from zeroconf import RecordUpdateListener, ServiceBrowser, Zeroconf
        self.names = {}
        self.condition = threading.Condition()
        self.receipts = {}
        self.zc = Zeroconf()
        owner = self

        class WireListener(RecordUpdateListener):
            def async_update_records(self, zc, now, records):
                # question=None below prevents replaying the existing cache.
                with owner.condition:
                    for update in records:
                        record = update.new
                        if record.type != 16 or not record.name.lower().endswith('._ewelink._tcp.local.'):
                            continue
                        key = record.name.lower()
                        if record.ttl > 0:
                            owner.receipts[key] = (record.text, time.monotonic())
                            if len(owner.receipts) > 256:
                                owner.receipts.pop(next(iter(owner.receipts)))
                        else:
                            owner.receipts.pop(key, None)

        self.wire_listener = WireListener()
        self.zc.add_listener(self.wire_listener, None)
        self.browser = ServiceBrowser(self.zc, ['_hap._tcp.local.', '_ewelink._tcp.local.'], handlers=[self.changed])

    def query_sonoff(self):
        from zeroconf import DNSOutgoing, DNSQuestion
        # Older Sonoff firmware answers PTR discovery, not direct TXT queries.
        outgoing = DNSOutgoing(0)
        outgoing.add_question(DNSQuestion('_ewelink._tcp.local.', 12, 1))
        self.zc.send(outgoing)

    def changed(self, zeroconf, service_type, name, state_change):
        from zeroconf import ServiceStateChange
        with self.condition:
            names = self.names.setdefault(service_type, set())
            if state_change == ServiceStateChange.Removed:
                names.discard(name)
            else:
                names.add(name)
            self.condition.notify_all()

    def info(self, service_type, name):
        info = self.zc.get_service_info(service_type, name, timeout=3000)
        if not info:
            return None
        props = {k.decode('utf-8', 'replace'): (v or b'').decode('utf-8', 'replace')
                 for k, v in info.properties.items()}
        with self.condition:
            receipt = self.receipts.get(name.lower())
        # Never attach the timestamp of a different (possibly newer) payload.
        received_at = receipt[1] if receipt and receipt[0] == info.text else None
        return {'properties': props, 'addresses': info.parsed_scoped_addresses(), 'port': info.port,
                'received_at': received_at}

    def gateways(self):
        kind = '_hap._tcp.local.'
        with self.condition:
            if not self.names.get(kind):
                self.condition.wait(timeout=3)
            names = sorted(self.names.get(kind, set()))[:64]
        return [info for name in names if (info := self.info(kind, name))]

    def close(self):
        self.zc.remove_listener(self.wire_listener)
        self.browser.cancel()
        self.zc.close()


def discovery():
    global _discovery
    with _lock:
        if _discovery is None:
            _discovery = Discovery()
        return _discovery


def gateway_record(expected_id):
    if platform.system() == 'Darwin':
        from bticino_probe import gateway_record as native
        return native(expected_id)
    subnet = ipaddress.ip_network(network()['subnet'])
    matches = []
    for info in discovery().gateways():
        props = info['properties']
        if props.get('id', '').lower() != expected_id.lower():
            continue
        if 'legrand' not in props.get('md', '').lower():
            raise ValueError('Modello del gateway inatteso')
        ips = [a for a in info['addresses'] if ':' not in a and ipaddress.ip_address(a) in subnet]
        if ips:
            matches.append({'addresses': ips, 'port': info['port']})
    if len(matches) != 1:
        raise ValueError('Gateway richiesto non trovato univocamente in LAN')
    return matches[0]


async def read_sonoff(device, decrypt, force_wire=False):
    if platform.system() == 'Darwin' and not force_wire:
        from sonoff_probe import read_lan
        return await read_lan(device, decrypt)
    from sonoff_probe import safe_state
    did = device['deviceid']
    kind = '_ewelink._tcp.local.'
    info = await asyncio.to_thread(lambda: discovery().info(kind, f'eWeLink_{did}.{kind}'))
    if not info:
        return {'deviceid': did}
    props = info['properties']
    if props.get('id', '').lower() != did.lower() or info['port'] != 8081:
        raise ValueError('Identità dell’annuncio Sonoff inattesa')
    raw = ''.join(props.get('data'+str(i), '') for i in range(1, 5))
    if not raw:
        return {'deviceid': did}
    data = decrypt({'data': raw, 'iv': props['iv']}, device['devicekey']) if props.get('encrypt') == 'true' else raw
    state = json.loads(data)
    if not isinstance(state, dict):
        raise ValueError('Formato stato Sonoff inatteso')
    return {'deviceid': did, 'addresses': info['addresses'], 'port': info['port'],
            'sequence': props.get('seq'), 'received_at': info.get('received_at'), 'state': safe_state(state)}


async def refresh_sonoff(force_wire=False):
    if platform.system() == 'Linux' or force_wire:
        await asyncio.to_thread(lambda: discovery().query_sonoff())
        await asyncio.sleep(.35)


def close():
    global _discovery
    with _lock:
        if _discovery:
            _discovery.close()
            _discovery = None
