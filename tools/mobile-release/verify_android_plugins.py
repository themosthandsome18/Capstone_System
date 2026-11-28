"""APK native registration gate. Real Android channel smoke tests are also required.

Inspect definitions in classes*.dex, not Dart strings or a descriptor reference.
No Android SDK, device, third-party packages, credentials or network required.
"""
import argparse
import json
import re
import struct
import zipfile

REGISTRANT = "Lio/flutter/plugins/GeneratedPluginRegistrant;"
HOST_CHANNEL = "dev.flutter.pigeon.shared_preferences_android.SharedPreferencesApi.getAll"


class Dex:
    def __init__(self, data):
        if len(data) < 112 or not data.startswith(b"dex\n0"):
            raise ValueError("Invalid/truncated DEX")
        self.data = data
        self.string_count, self.string_off = self.u32(56), self.u32(60)
        self.type_count, self.type_off = self.u32(64), self.u32(68)
        self.proto_off, self.method_off = self.u32(76), self.u32(92)
        self.class_count, self.class_off = self.u32(96), self.u32(100)
        self.strings = [self.string(i) for i in range(self.string_count)]

    def u32(self, offset):
        return struct.unpack_from("<I", self.data, offset)[0]

    def uleb(self, offset):
        result = 0
        for shift in range(0, 35, 7):
            value = self.data[offset]
            offset += 1
            result |= (value & 127) << shift
            if value < 128:
                return result, offset
        raise ValueError("Invalid DEX integer")

    def string(self, index):
        _, start = self.uleb(self.u32(self.string_off + index * 4))
        return self.data[start:self.data.index(0, start)].decode("utf-8", errors="replace")

    def type(self, index):
        return self.strings[self.u32(self.type_off + 4 * index)]

    def registration(self):
        for i in range(self.class_count):
            offset = self.class_off + 32 * i
            class_index = self.u32(offset)
            if self.type(class_index) != REGISTRANT:
                continue
            cursor = self.u32(offset + 24)
            if cursor == 0:
                return True, False
            counts = []
            for _ in range(4):
                count, cursor = self.uleb(cursor)
                counts.append(count)
            for _ in range(2 * (counts[0] + counts[1])):
                _, cursor = self.uleb(cursor)
            for count in counts[2:]:
                method_index = 0
                for _ in range(count):
                    delta, cursor = self.uleb(cursor)
                    method_index += delta
                    flags, cursor = self.uleb(cursor)
                    code, cursor = self.uleb(cursor)
                    owner, proto, name = struct.unpack_from(
                        "<HHI", self.data, self.method_off + 8 * method_index)
                    prototype = self.proto_off + 12 * proto
                    parameters = self.u32(prototype + 8)
                    # SDK-generated public static registerWith has one engine argument.
                    # Its type may be obfuscated by R8. Runtime smoke verifies invocation.
                    if (owner == class_index and self.strings[name] == "registerWith"
                            and flags & 9 == 9 and 112 <= code < len(self.data)
                            and self.type(self.u32(prototype + 4)) == "V"
                            and parameters and self.u32(parameters) == 1):
                        return True, True
            return True, False
        return False, False


def verify_apk(path):
    try:
        found, method, host, count = False, False, False, 0
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if not re.fullmatch(r"classes\d*\.dex", entry.filename):
                    continue
                if entry.file_size > 64 * 1024 * 1024:
                    raise ValueError("DEX exceeds verification limit")
                dex = Dex(archive.read(entry))
                declared, implemented = dex.registration()
                found |= declared
                method |= implemented
                host |= HOST_CHANNEL in dex.strings
                count += 1
    except (zipfile.BadZipFile, struct.error, IndexError) as error:
        raise ValueError("Invalid APK/DEX structure") from error
    if not found:
        raise ValueError("Missing native generated plugin registrant class definition")
    if not method:
        raise ValueError("Missing implemented public static registerWith method")
    if not host:
        raise ValueError("Missing native SharedPreferences getAll host channel")
    return {"native_registration_gate": True, "dex_files": count,
            "registrant_defined": found, "registration_method_defined": method,
            "shared_preferences_host_channel_present": host,
            "runtime_smoke_test_still_required": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk")
    arguments = parser.parse_args()
    try:
        print(json.dumps(verify_apk(arguments.apk), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Native plugin gate FAILED: {error}\n")
