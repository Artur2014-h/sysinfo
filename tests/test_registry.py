"""Tests for read-only registry helpers."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from utils import registry


class _FakeKey:
    def __enter__(self) -> "_FakeKey":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class RegistryTests(unittest.TestCase):
    def test_enum_subkeys_uses_read_only_access_and_view(self) -> None:
        def fake_enum(key, index: int) -> str:
            if index < 2:
                return ["0000", "0001"][index]
            raise OSError("no more data")

        with patch("utils.registry.winreg.OpenKey", return_value=_FakeKey()) as open_key, patch(
            "utils.registry.winreg.EnumKey", side_effect=fake_enum
        ):
            result = registry.enum_subkeys(
                registry.HKEY_LOCAL_MACHINE, "Some\\Path", registry.VIEW_64
            )
        self.assertEqual(result, ["0000", "0001"])
        args = open_key.call_args.args
        self.assertEqual(args[0], registry.HKEY_LOCAL_MACHINE)
        self.assertEqual(args[1], "Some\\Path")
        self.assertEqual(args[2], 0)
        self.assertEqual(args[3], registry.winreg.KEY_READ | registry.VIEW_64)

    def test_enum_subkeys_propagates_missing_key(self) -> None:
        with patch("utils.registry.winreg.OpenKey", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                registry.enum_subkeys(registry.HKEY_LOCAL_MACHINE, "Missing")

    def test_query_value_returns_value_or_none(self) -> None:
        with patch("utils.registry.winreg.QueryValueEx", return_value=("value", 1)):
            self.assertEqual(registry.query_value(object(), "Name"), "value")
        with patch("utils.registry.winreg.QueryValueEx", side_effect=FileNotFoundError):
            self.assertIsNone(registry.query_value(object(), "Missing"))

    def test_read_value_returns_none_when_key_is_absent(self) -> None:
        with patch("utils.registry.winreg.OpenKey", side_effect=FileNotFoundError):
            self.assertIsNone(registry.read_value(registry.HKEY_LOCAL_MACHINE, "Missing", "Name"))

    def test_wow64_constants_are_defined_on_windows(self) -> None:
        self.assertNotEqual(registry.VIEW_64, 0)
        self.assertNotEqual(registry.VIEW_32, 0)
        self.assertNotEqual(registry.VIEW_64, registry.VIEW_32)


if __name__ == "__main__":
    unittest.main()
