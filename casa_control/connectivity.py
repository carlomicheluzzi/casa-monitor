"""Connectivity checks run locally, without an account or a smart-home command."""
import asyncio
import ipaddress
import os
import platform
import re
import socket
import subprocess
import time

import aiohttp

from .model import read_json, write_json

# Only sites already used by the panel. No credentials, device IDs or redirects.
HOSTS = ('api.open-meteo.com', 'raw.githubusercontent.com')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')


async def internet_check():
    """A verified HTTPS response establishes connectivity, even for a missing root page."""
    resolved = False
    async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=4)) as session:
        for host in HOSTS:
            try:
                async with session.head('https://' + host + '/', allow_redirects=False):
                    return 'online'
            except (OSError, aiohttp.ClientError, asyncio.TimeoutError):
                try:
                    await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
                        host, 443, type=socket.SOCK_STREAM), 1.5)
                    resolved = True
                except (OSError, asyncio.TimeoutError):
                    pass
    return 'unreachable' if resolved else 'dns'


def router_check(address):
    # Some routers block ping. An unanswered ping alone never triggers a reset.
    try:
        gateway = ipaddress.IPv4Address(address)
        if not gateway.is_private or gateway.is_loopback or gateway.is_unspecified:
            return None
        return subprocess.run(['ping', '-n', '-c', '1', str(gateway)], timeout=2,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except subprocess.TimeoutExpired:
        return False
    except (ValueError, OSError):
        return None


def nm(*args):
    return subprocess.check_output(['/usr/bin/nmcli', *args], timeout=5,
                                   stderr=subprocess.DEVNULL, env={**os.environ, 'LC_ALL':'C'},
                                   text=True).strip()


def wifi_retry(path, interface):
    """Retry only a previously connected, auto-enabled profile. Never disconnect or create one."""
    if platform.system() != 'Linux':
        return None
    try:
        if interface == 'wlan0':
            profile = nm('-g', 'GENERAL.CON-UUID', 'device', 'show', 'wlan0')
            if UUID.fullmatch(profile) and read_json(path, None) != profile:
                write_json(path, profile)
            return None
        if interface:
            return None
        if nm('radio', 'wifi') != 'enabled':
            return 'disabled'
        state = nm('-g', 'GENERAL.STATE', 'device', 'show', 'wlan0').split(' ', 1)[0]
        if state not in ('30', '120'):
            return 'waiting'
        profile = read_json(path, None)
        if not isinstance(profile, str) or not UUID.fullmatch(profile):
            # First start after an Ethernet update. Only select a previously
            # successful Wi-Fi profile if there is exactly one candidate.
            rows = nm('-t', '-f', 'UUID,TYPE,TIMESTAMP', 'connection', 'show')
            known = [row[0] for line in rows.splitlines() if len(row := line.split(':')) == 3
                     and UUID.fullmatch(row[0]) and row[1] in ('wifi', '802-11-wireless')
                     and row[2].isdigit() and int(row[2]) > 0]
            if len(known) != 1:
                nm('--wait', '3', 'device', 'wifi', 'rescan', 'ifname', 'wlan0')
                return 'scan'
            profile = known[0]
        if nm('-g', 'connection.autoconnect', 'connection', 'show', 'uuid', profile) != 'yes':
            return 'manual'
        # --wait 0 lets NetworkManager finish DHCP independently of the UI.
        nm('--wait', '0', 'connection', 'up', 'uuid', profile, 'ifname', 'wlan0')
        return 'retry'
    except (OSError, subprocess.SubprocessError):
        return 'manual'


class Monitor:
    def __init__(self, data):
        self.profile = data / 'last-wifi.json'
        self.request = asyncio.Event()
        self.next_check = self.next_wifi = self.next_reset = 0
        self.empty_since = None
        self.result = {}

    async def probe(self, network, manual=False, changed=False):
        now = time.monotonic()
        online = network.get('status') == 'online'
        if not (manual or changed or now >= self.next_check or (not online and now >= self.next_wifi)):
            return False
        previous = self.result.get('internet')
        wifi = self.result.get('wifi')
        if changed or now >= self.next_wifi or (manual and not online and self.next_wifi-now <= 45):
            self.next_wifi = now + (300 if online else 60)
            wifi = await asyncio.to_thread(wifi_retry, self.profile, network.get('interface'))
        if online:
            router, internet = await asyncio.gather(
                asyncio.to_thread(router_check, network.get('gateway')), internet_check())
        else:
            router, internet = None, 'offline'
        self.result = dict(router=router, internet=internet, wifi=wifi, tested_at=time.time())
        self.next_check = now + (180 if internet == 'online' else 45)
        return internet == 'online' and previous not in (None, 'online')

    def needs_reset(self, home, network, changed=False):
        now = time.monotonic()
        if (changed or network.get('status') != 'online' or not home.devices
                or any(home.available(d) for d in home.devices.values())):
            self.empty_since = None
            return False
        if self.empty_since is None:
            self.empty_since = now
        if now-self.empty_since < 60 or now < self.next_reset:
            return False
        self.next_reset = now + 180
        return True
