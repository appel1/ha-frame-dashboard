"""Tests for TV host validation."""

import sys
import types
import unittest
from pathlib import Path

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.host import normalize_host


class HostTests(unittest.TestCase):
    def test_valid_hosts(self):
        for value, expected in (
            ("192.168.1.10", "192.168.1.10"),
            (" 192.168.1.10 ", "192.168.1.10"),
            ("Frame.LOCAL", "frame.local"),
            ("frame.example.com.", "frame.example.com"),
            ("frame-tv", "frame-tv"),
            ("2001:db8::1", "2001:db8::1"),
            ("[2001:db8::1]", "2001:db8::1"),
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_host(value), expected)

    def test_invalid_hosts(self):
        for value in (
            "",
            " ",
            "https://frame.local",
            "frame.local:8002",
            "frame.local/path",
            "user@frame.local",
            "frame.local?token=123",
            "frame.local#fragment",
            "frame local",
            "-frame.local",
            "frame-.local",
            "frame..local",
            "frame.local..",
            "fe80::1%eth0",
            "[fe80::1%eth0]",
            "[192.168.1.10]",
            "[2001:db8::1]:8002",
            "a" * 64 + ".local",
        ):
            with (
                self.subTest(value=value),
                self.assertRaises(ValueError),
            ):
                normalize_host(value)


if __name__ == "__main__":
    unittest.main()
