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

    def test_rejects_worker_limit_outside_supported_range(self):
        value = '{"abcdefghijklmnopqrstuvwxyz123456":"admin"}'
        with patch.dict(os.environ, {"BEACON_API_KEYS": value, "BEACON_MAX_WORKERS": "0"}, clear=True):
            with self.assertRaisesRegex(ValueError, "BEACON_MAX_WORKERS"):
                Settings.from_env()

    def test_accepts_bounded_worker_and_timeout_settings(self):
        value = '{"abcdefghijklmnopqrstuvwxyz123456":"admin"}'
        env = {"BEACON_API_KEYS": value, "BEACON_MAX_WORKERS": "12", "BEACON_REQUEST_TIMEOUT_SECONDS": "45"}
        with patch.dict(os.environ, env, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.max_workers, 12)
        self.assertEqual(settings.request_timeout_seconds, 45)

    def test_accepts_distinct_role_keys(self):
        value = '{"abcdefghijklmnopqrstuvwxyz123456":"admin","bcdefghijklmnopqrstuvwxyz1234567":"viewer"}'
        with patch.dict(os.environ, {"BEACON_API_KEYS": value}, clear=True):
            settings = Settings.from_env()
        self.assertEqual(set(settings.api_keys.values()), {"admin", "viewer"})


if __name__ == "__main__":
    unittest.main()
