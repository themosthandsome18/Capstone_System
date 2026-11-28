"""Native registration checks: synthetic DEX fixtures, no Android/device access."""
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from verify_android_plugins import verify_apk


def fixture(*, name="registerWith", flags=9, host=True, defined=True, code=True):
    strings = ["Lio/flutter/plugins/GeneratedPluginRegistrant;",
               "Lio/flutter/embedding/engine/FlutterEngine;", "V", name,
               "dev.flutter.pigeon.shared_preferences_android.SharedPreferencesApi.getAll"
               if host else "unrelated"]
    data = bytearray(112 + 4 * len(strings) + 12 + 12 + 8 + 32)
    data[:8] = b"dex\n039\0"
    string_off, type_off, proto_off, method_off, class_off = 112, 132, 144, 156, 164
    for offset, count, table in [(56, 5, string_off), (64, 3, type_off),
                                 (72, 1, proto_off), (88, 1, method_off),
                                 (96, int(defined), class_off)]:
        struct.pack_into("<II", data, offset, count, table)
    for i in range(3):
        struct.pack_into("<I", data, type_off + 4 * i, i)
    params = len(data)
    data.extend(struct.pack("<IH", 1, 1))
    struct.pack_into("<III", data, proto_off, 2, 2, params)
    struct.pack_into("<HHI", data, method_off, 0, 0, 3)
    for i, text in enumerate(strings):
        struct.pack_into("<I", data, string_off + 4 * i, len(data))
        raw = text.encode()
        data.extend(bytes([len(raw)]) + raw + b"\0")
    while len(data) % 4:
        data.append(0)
    code_offset = len(data)
    data.extend(struct.pack("<HHHHIIH", 1, 1, 0, 0, 0, 1, 0x0E))

    def uleb(value):
        out = bytearray()
        while value >= 128:
            out.append((value & 127) | 128)
            value >>= 7
        return out + bytes([value])

    struct.pack_into("<I", data, class_off + 24, len(data))
    data.extend(b"\0\0\1\0" + uleb(0) + uleb(flags) + uleb(code_offset if code else 0))
    struct.pack_into("<I", data, 32, len(data))
    return bytes(data)


class NativeRegistrationTests(unittest.TestCase):
    def verify(self, dex):
        with tempfile.TemporaryDirectory(prefix="capstone-dex-unit-") as directory:
            path = Path(directory) / "synthetic.apk"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("classes.dex", dex)
            return verify_apk(path)

    def test_generated_registration_and_host_are_required(self):
        self.assertTrue(self.verify(fixture())["native_registration_gate"])

    def test_descriptor_string_without_class_definition_is_insufficient(self):
        with self.assertRaisesRegex(ValueError, "registrant"):
            self.verify(fixture(defined=False))

    def test_wrong_registration_method_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "registerWith"):
            self.verify(fixture(name="notRegisterWith"))

    def test_non_static_registration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "registerWith"):
            self.verify(fixture(flags=1))

    def test_registration_without_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "registerWith"):
            self.verify(fixture(code=False))

    def test_missing_native_preferences_channel_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "SharedPreferences"):
            self.verify(fixture(host=False))

    def test_truncated_dex_is_rejected(self):
        with self.assertRaises(ValueError):
            self.verify(fixture()[:50])

    def test_invalid_zip_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="capstone-dex-unit-") as directory:
            path = Path(directory) / "invalid.apk"
            path.write_bytes(b"not an APK")
            with self.assertRaises(ValueError):
                verify_apk(path)


if __name__ == "__main__":
    unittest.main()
