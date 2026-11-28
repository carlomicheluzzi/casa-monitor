import unittest
from bticino_probe import normalize_pin, short_type, summarize


class HomeKitReadTests(unittest.TestCase):
    def test_setup_code_formats_and_rejection(self):
        for value in ("01234567", "012-34-567", "0123 4567"):
            self.assertEqual(normalize_pin(value), "012-34-567")
        for value in ("0123456", "012345678", "abc-34-567", "012-34567x"):
            with self.assertRaises(ValueError): normalize_pin(value)

    def test_vendor_uuid_cannot_masquerade_as_standard_characteristic(self):
        self.assertEqual(short_type("00000025-0000-1000-8000-0026BB765291"), "25")
        self.assertNotEqual(short_type("00000025-1111-2222-3333-444444444444"), "25")

    def test_specific_name_and_fresh_readings_are_preserved(self):
        accessories = [{"aid": 7, "services": [
            {"iid": 1, "type": "3E", "characteristics": [{"iid": 2, "type": "23", "value": "Dimmer switch 7"}]},
            {"iid": 8, "type": "43", "characteristics": [
                {"iid": 9, "type": "23", "value": "Lightbulb"},
                {"iid": 10, "type": "25", "perms": ["pr", "pw"], "value": False},
                {"iid": 11, "type": "8", "perms": ["pr", "pw"], "value": 1}]}]}]
        result = summarize(accessories, {(7, 10): {"value": True}, (7, 11): {"value": 42}})
        self.assertEqual(result[0]["name"], "Dimmer switch 7")
        self.assertEqual(result[0]["service_name"], "Lightbulb")
        self.assertEqual(result[0]["state"], {"on": True, "brightness_percent": 42})


if __name__ == "__main__":
    unittest.main()
