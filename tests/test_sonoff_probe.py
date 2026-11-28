import asyncio
import importlib.util
import json
import stat
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sonoff_probe as probe


class SonoffReadOnlyTests(unittest.TestCase):
    def test_cloud_allowlist_cannot_send_device_commands(self):
        origin = "https://eu-apia.coolkit.cc"
        self.assertTrue(probe.allowed_cloud_request("POST", origin+"/v2/user/login"))
        self.assertTrue(probe.allowed_cloud_request("GET", origin+"/v2/device/thing"))
        for method, url in [
            ("POST", origin+"/v2/device/thing/status"),
            ("POST", "http://192.168.1.27:8081/zeroconf/switch"),
            ("GET", "https://eu-apia.coolkit.cc.attacker.test/v2/device/thing"),
            ("GET", "https://user:pass@eu-apia.coolkit.cc/v2/device/thing"),
            ("GET", "https://eu-apia.coolkit.cc:8443/v2/device/thing"),
        ]:
            self.assertFalse(probe.allowed_cloud_request(method, url))

    def test_redirects_are_rejected_before_credentials_can_be_forwarded(self):
        class Response:
            status = 302
            released = False
            def release(self): self.released = True
        class Session:
            response = Response()
            async def request(self, method, url, **kwargs):
                self.kwargs = kwargs
                return self.response
        session = Session()
        guard = probe.ReadOnlyCloudSession(session)
        with self.assertRaises(RuntimeError):
            asyncio.run(guard.get("https://eu-apia.coolkit.cc/v2/device/thing"))
        self.assertIs(session.kwargs["allow_redirects"], False)
        self.assertTrue(session.response.released)

    def test_private_cache_retains_only_selected_device_data(self):
        raw = {"deviceid": "0123456789", "name": "Test", "devicekey": "fake-device-key",
               "password": "fake-password", "at": "fake-token", "apikey": "fake-api-key",
               "params": {"ssid": "fake-private-network"}, "extra": {"uiid": 1}}
        safe = probe.device_for_cache(raw)
        self.assertEqual(set(safe), {"deviceid", "name", "devicekey", "uiid"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"private"/"keys.json"
            probe.save_private(path, {"devices": [safe]})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertNotIn("fake-password", path.read_text())
            self.assertNotIn("fake-token", path.read_text())
            self.assertEqual(json.loads(path.read_text())["devices"][0]["devicekey"], "fake-device-key")

    @unittest.skipUnless(importlib.util.find_spec("aiohttp") and importlib.util.find_spec("zeroconf")
                         and (probe.TOOLS/"provider/local.py").exists(), "Ambiente privato Sonoff non preparato")
    def test_lan_state_is_decrypted_without_http_requests(self):
        _, local = probe.provider_modules()
        key = "fake-test-device-key"
        encrypted = local.encrypt({"data": {"switch": "off", "devicekey": "do-not-export"}}, key)
        info = {"addresses": ["192.168.1.27"], "port": 8081,
                "properties": {"encrypt": "true", "iv": encrypted["iv"],
                               "data1": encrypted["data"], "id": "0123456789"}}
        with patch("sonoff_probe.native_announcement", return_value=info):
            result = asyncio.run(probe.read_lan({"deviceid": "0123456789", "devicekey": key}, local.decrypt))
        self.assertEqual(result["state"], {"switch": "off"})
        self.assertNotIn("devicekey", json.dumps(result))
        self.assertEqual(result["source"], "LAN mDNS")


if __name__ == "__main__":
    unittest.main()
