import os
import unittest
from unittest.mock import patch

from beacon.config import Settings


class ConfigTests(unittest.TestCase):
    def test_rejects_duplicate_api_key_entries(self):
        value = '{"abcdefghijklmnopqrstuvwxyz123456":"admin","abcdefghijklmnopqrstuvwxyz123456":"viewer"}'
        with patch.dict(os.environ, {"BEACON_API_KEYS": value}, clear=True):
            with self.assertRaisesRegex(ValueError, "duplicate keys"):
                Settings.from_env()

    def test_rejects_short_api_key(self):
        with patch.dict(os.environ, {"BEACON_API_KEYS": '{"short":"admin"}'}, clear=True):
            with self.assertRaisesRegex(ValueError, "24 characters"):
                Settings.from_env()

    def test_accepts_distinct_role_keys(self):
        value = '{"abcdefghijklmnopqrstuvwxyz123456":"admin","bcdefghijklmnopqrstuvwxyz1234567":"viewer"}'
        with patch.dict(os.environ, {"BEACON_API_KEYS": value}, clear=True):
            settings = Settings.from_env()
        self.assertEqual(set(settings.api_keys.values()), {"admin", "viewer"})


if __name__ == "__main__":
    unittest.main()
