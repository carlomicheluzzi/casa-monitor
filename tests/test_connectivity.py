"""Simulate delayed DHCP, router outages and local-only operation."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from casa_control import connectivity as net, server
from casa_control.model import Home, write_json

PROFILE = '11111111-2222-3333-4444-555555555555'
LAN = dict(interface='wlan0', ipv4='192.168.1.164', gateway='192.168.1.1')


class WiFiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'last-wifi.json'
        linux = patch('casa_control.connectivity.platform.system', return_value='Linux')
        linux.start()
        self.addCleanup(linux.stop)

    @patch('casa_control.connectivity.nm')
    def test_only_saved_wifi_and_only_when_disconnected(self, nm):
        nm.return_value = PROFILE
        net.wifi_retry(self.path, 'wlan0')
        nm.assert_called_once()
        nm.reset_mock()
        net.wifi_retry(self.path, 'eth0')
        nm.assert_not_called()
        nm.side_effect = ['enabled', '30 (disconnected)', 'yes', '']
        self.assertEqual(net.wifi_retry(self.path, None), 'retry')
        nm.assert_called_with('--wait', '0', 'connection', 'up', 'uuid', PROFILE, 'ifname', 'wlan0')

    @patch('casa_control.connectivity.nm')
    def test_preserve_manual_choices_and_ongoing_dhcp(self, nm):
        write_json(self.path, PROFILE)
        for replies, expected in [(['disabled'], 'disabled'), (['enabled','70 (DHCP)'], 'waiting'),
                                  (['enabled','30','no'], 'manual'), ([OSError()], 'manual')]:
            nm.side_effect = replies
            self.assertEqual(net.wifi_retry(self.path, None), expected)
        self.assertFalse(any('up' in c.args for c in nm.call_args_list))

    @patch('casa_control.connectivity.nm', side_effect=['enabled','30','',''])
    def test_unknown_profile_rescan_only(self, nm):
        self.assertEqual(net.wifi_retry(self.path, None), 'scan')
        self.assertIn('rescan', nm.call_args.args)

    @patch('casa_control.connectivity.nm')
    def test_first_boot_after_ethernet_update(self, nm):
        used = PROFILE + ':802-11-wireless:123456'
        other = PROFILE.replace('11111111','99999999') + ':wifi:'
        nm.side_effect = ['enabled','30',used+'\n'+other+'0','yes','']
        self.assertEqual(net.wifi_retry(self.path, None), 'retry')
        self.assertIn(PROFILE, nm.call_args.args)
        nm.side_effect = ['enabled','30',used+'\n'+other+'123','']
        self.assertEqual(net.wifi_retry(self.path, None), 'scan')
        self.assertIn('rescan', nm.call_args.args)


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Home(Path(tmp.name))
        self.addCleanup(home.history.close)
        home.add(dict(id='lamp', brand='BTicino', serial='test', name='Test', room='cucina', kind='light'))
        self.app = server.create_app(home, live=False)
        self.providers = Mock(network_changed=AsyncMock(), command=AsyncMock())
        self.providers.shutters.timers = {}
        self.app[server.PROVIDERS] = self.providers
        self.monitor = self.app[server.MONITOR]
        for name, result in [('lan.network', LAN), ('connectivity.wifi_retry', 'retry'),
                             ('connectivity.router_check', True), ('connectivity.internet_check', 'online')]:
            p = patch('casa_control.'+name, return_value=result)
            setattr(self, name.split('.')[-1], p.start())
            self.addCleanup(p.stop)

    async def test_router_powers_up_after_panel(self):
        self.network.side_effect = [RuntimeError(), RuntimeError(), LAN, LAN]
        self.app[server.WEATHER].failed = True
        self.app[server.APPLIANCES].status = 'offline'
        for _ in range(2):
            await server.network_tick(self.app)
        self.assertEqual(self.monitor.result['internet'], 'offline')
        self.internet_check.assert_not_awaited()
        self.wifi_retry.assert_called_once()
        for _ in range(2):
            await server.network_tick(self.app)
        self.providers.network_changed.assert_awaited_once()
        self.assertTrue(self.app[server.WEATHER].retry.is_set())
        self.assertTrue(self.app[server.APPLIANCES].retry.is_set())
        self.assertEqual(self.monitor.result['internet'], 'online')
        self.providers.command.assert_not_awaited()

    async def test_same_ip_total_outage_retries_without_storm_or_motor_interruption(self):
        await server.network_tick(self.app)
        await server.network_tick(self.app)
        self.monitor.empty_since -= 70
        self.providers.shutters.timers = {'blind': True}
        await server.network_tick(self.app)
        self.providers.network_changed.assert_not_awaited()
        self.providers.shutters.timers.clear()
        await server.network_tick(self.app)
        await server.network_tick(self.app)
        self.providers.network_changed.assert_awaited_once()
        self.providers.command.assert_not_awaited()

    async def test_internet_down_but_devices_work(self):
        self.home.update('lamp', {'on': True})
        self.internet_check.side_effect = ['dns', 'online']
        self.router_check.return_value = False
        await server.network_tick(self.app)
        self.assertEqual(self.monitor.result['internet'], 'dns')
        self.monitor.request.set()
        await server.network_tick(self.app)
        self.assertFalse(self.monitor.request.is_set())
        self.assertEqual(self.monitor.result['internet'], 'online')
        self.assertFalse(self.monitor.result['router'])
        self.providers.network_changed.assert_not_awaited()

    async def test_probe_failure_does_not_stop_subsequent_checks(self):
        self.internet_check.side_effect = [OSError(), 'online']
        task = asyncio.create_task(server.network_task(self.app))
        async def until(status):
            while self.monitor.result.get('internet') != status:
                await asyncio.sleep(.01)
        try:
            await asyncio.wait_for(until('error'), 2)
            self.monitor.request.set()
            await asyncio.wait_for(until('online'), 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
