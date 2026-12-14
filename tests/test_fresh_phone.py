"""Host-only tests. All phone I/O is fake; no ADB or Fastboot is launched."""
import copy
import hashlib
import importlib.util
import json
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("fresh_phone", Path(__file__).resolve().parents[1] / "tools/fresh_phone.py")
fp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fp)


def geometry():
    block = bytearray(4096)
    struct.pack_into("<II", block, 0, 0x616c4467, 52)
    struct.pack_into("<III", block, 40, 65536, 3, 4096)
    block[8:40] = hashlib.sha256(block[:52]).digest()
    return bytes(4096) + block + block


def header(lba, entries):
    block = bytearray(4096)
    block[:8] = b"EFI PART"
    struct.pack_into("<II", block, 8, 0x10000, 92)
    struct.pack_into("<QQQQ", block, 24, lba, 255 if lba == 1 else 1, 8, 247)
    block[56:72] = b"fixture-guid-123"
    struct.pack_into("<QIII", block, 72, 2 if lba == 1 else 254, 32, 128, zlib.crc32(entries))
    struct.pack_into("<I", block, 16, zlib.crc32(block[:92]))
    return bytes(block)


class FakeDevice:
    serial = "TEST_ONLY"

    def __init__(self):
        self.props = dict(zip(fp.PROPS, ["KINGKONG 9", "KINGKONG_9", "mt6789", fp.FIRMWARE,
                                       "_a", "0", "unlocked", "1"]))
        self.battery = 80
        self.root = b"0\n"
        self.snapshot = b"Update state: none\nUsing snapuserd: 0\n"
        self.state = b"device\n"
        self.commands = []
        self.bad_hash = False
        self.reads = []
        self.meta = geometry() + bytes(1048576 - 12288)

    def run(self, *args, **kwargs):
        if args == ("get-state",):
            return self.state
        raise AssertionError("Unexpected transport call " + repr(args))

    def shell(self, command, root=False, timeout=60):
        self.commands.append(command)
        if command == "cat /sys/class/net/wlan0/address":
            return b"02:10:20:30:40:50\n"
        if command.startswith("getprop "):
            return self.props[command.split()[1]].encode()
        if command == "dumpsys battery":
            return f"level: {self.battery}\nscale: 100\nUSB powered: true\n".encode()
        if command == "id -u":
            return self.root
        if command == "snapshotctl dump":
            return self.snapshot
        if command == "ls -1 /dev/block/by-name":
            return "\n".join(sorted(fp.REQUIRED)).encode()
        if command.startswith("blockdev --getsize64 /dev/block/by-name/"):
            name = command.rsplit("/", 1)[1]
            return str(64 * 1024 * 1024 if name.startswith("boot_") else 4096).encode()
        if command == "readlink -f /dev/block/by-name/super":
            return b"/dev/block/sdc25\n"
        if command == "blockdev --getss /dev/block/sdc":
            return b"4096\n"
        if command == "blockdev --getsize64 /dev/block/sdc":
            return str(256 * 4096).encode()
        if command.startswith("sha256sum /dev/block/by-name/"):
            name = command.rsplit("/", 1)[1]
            length = 64 * 1024 * 1024 if name.startswith("boot_") else 4096
            digest = "0" * 64 if self.bad_hash else fp.sha(self.partition(name, length))
            return (digest + "  partition\n").encode()
        if command == "cat /sys/firmware/fdt":
            return b"\xd0\x0d\xfe\xed" + struct.pack(">I", 40) + bytes(32)
        if command == "cat /proc/iomem":
            return b"00000000-00000fff : fixture\n"
        raise AssertionError("Unapproved shell command: " + command)

    @staticmethod
    def partition(name, length):
        result = bytearray(length)
        if name.startswith("boot_"):
            result[:8] = b"ANDROID!"
            struct.pack_into("<I", result, 40, 4)
        if name.startswith("vendor_boot_"):
            result[:8] = b"VNDRBOOT"
            struct.pack_into("<I", result, 8, 4)
        return bytes(result)

    def read(self, path, offset, length, unit=4096):
        self.reads.append((path, offset, length))
        if path == "/dev/block/by-name/super":
            return self.meta[offset:offset + length]
        if path == "/dev/block/sdc":
            if offset // unit in (1, 255):
                return header(offset // unit, bytes(4096))
            return bytes(length)
        return self.partition(path.rsplit("/", 1)[1], length)


class FreshPhoneTests(unittest.TestCase):
    def setUp(self):
        self.device = FakeDevice()

    def test_inventory_does_not_request_root(self):
        result = fp.inventory(self.device)
        self.assertTrue(all(result["checks"].values()))
        self.assertFalse(result["ready_to_flash"])
        self.assertNotIn("id -u", self.device.commands)
        self.assertEqual(self.device.reads, [])

    def test_wrong_model_firmware_slot_and_low_battery_stop_before_reads(self):
        for prop, value in (("ro.product.model", "OTHER"), ("ro.product.device", "OTHER"),
                            ("ro.board.platform", "other"), ("ro.build.display.id", "OTHER"),
                            ("ro.boot.slot_suffix", ""), ("sys.boot_completed", "0")):
            with self.subTest(prop=prop):
                device = FakeDevice()
                device.props[prop] = value
                with self.assertRaises(ValueError):
                    fp.backup_guard(device, fp.inventory(device))
                self.assertEqual(device.reads, [])
        self.device.battery = 49
        with self.assertRaises(ValueError):
            fp.backup_guard(self.device, fp.inventory(self.device))

    def test_locked_bootloader_and_missing_root_stop(self):
        self.device.props["ro.boot.flash.locked"] = "1"
        with self.assertRaisesRegex(ValueError, "unlocked"):
            fp.backup_guard(self.device, fp.inventory(self.device))
        self.device.props["ro.boot.flash.locked"] = "0"
        self.device.root = b"2000\n"
        with self.assertRaisesRegex(ValueError, "root"):
            fp.backup_guard(self.device, fp.inventory(self.device))

    def test_snapshot_active_unknown_or_snapuserd_stops(self):
        for value in (b"Update state: merging\nUsing snapuserd: 0\n", b"", b"permission denied",
                      b"Update state: none\nUsing snapuserd: 1\n"):
            with self.subTest(value=value):
                self.device.snapshot = value
                with self.assertRaisesRegex(ValueError, "snapshot"):
                    fp.backup_guard(self.device, fp.inventory(self.device))

    def test_offline_connection_stops(self):
        self.device.state = b"offline\n"
        with self.assertRaises(ValueError):
            fp.inventory(self.device)

    def test_geometry_checksum_and_copy_validation(self):
        self.assertEqual(fp.super_geometry(geometry()), 405504)
        for index in (4096, 4104, 8192):
            damaged = bytearray(geometry())
            damaged[index] ^= 1
            with self.assertRaises(ValueError):
                fp.super_geometry(damaged)

    def test_gpt_checksum_and_bounds(self):
        valid = header(1, bytes(4096))
        self.assertEqual(fp.gpt_header(valid, 1, 256, 4096)["entries_lba"], 2)
        bad = bytearray(valid)
        bad[16] ^= 1
        with self.assertRaisesRegex(ValueError, "checksum"):
            fp.gpt_header(bad, 1, 256, 4096)
        with self.assertRaisesRegex(ValueError, "location"):
            fp.gpt_header(valid, 255, 256, 4096)
        bad = bytearray(valid)
        struct.pack_into("<Q", bad, 72, 250)
        struct.pack_into("<I", bad, 16, 0)
        struct.pack_into("<I", bad, 16, zlib.crc32(bad[:92]))
        with self.assertRaisesRegex(ValueError, "overlap"):
            fp.gpt_header(bad, 1, 256, 4096)

    def test_output_cannot_overwrite_or_enter_repository(self):
        with self.assertRaises(ValueError):
            fp.new_output(fp.REPO / "private-capture-test")
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                fp.new_output(Path(temp))
            self.assertTrue(fp.new_output(Path(temp) / "new").is_dir())

    def test_transport_checks_serial_exit_status_and_short_read(self):
        for serial in ("", "-x", "abc;bad", "abc\nxyz"):
            with self.assertRaises(ValueError):
                fp.Device("adb", serial)
        device = fp.Device("adb", "TEST_ONLY")
        with patch.object(fp.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, b"", b"offline")):
            with self.assertRaises(ValueError):
                device.run("get-state")
        with patch.object(fp.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"short", b"")) as run:
            with self.assertRaisesRegex(ValueError, "Short read"):
                device.read("/dev/block/by-name/boot_a", 0, 4096)
            command = run.call_args.args[0]
            self.assertEqual(command[:6], ["adb", "-s", "TEST_ONLY", "exec-out", "su", "-c"])
            self.assertNotIn("of=", command[-1])
            self.assertNotIn("shell", run.call_args.kwargs)

    def test_binary_read_excludes_remote_dd_status_and_keeps_failure_checks(self):
        device = fp.Device("adb", "TEST_ONLY")
        payload = bytes(range(256)) * 16
        status = b"1+0 records in\n1+0 records out\n4096 bytes transferred\n"

        def merged_exec_out(args, **kwargs):
            output = payload if args[-1].endswith("2>/dev/null") else payload + status
            return subprocess.CompletedProcess(args, 0, output, b"")

        with patch.object(fp.subprocess, "run", side_effect=merged_exec_out):
            self.assertEqual(device.read("/dev/block/by-name/boot_a", 0, 4096), payload)
        for code, output in ((1, payload), (0, payload + status), (0, payload[:-1])):
            with self.subTest(code=code, length=len(output)):
                with patch.object(fp.subprocess, "run", return_value=subprocess.CompletedProcess([], code, output, b"")):
                    with self.assertRaises(ValueError):
                        device.read("/dev/block/by-name/boot_a", 0, 4096)

    def test_block_read_rejects_injection_and_misalignment(self):
        device = fp.Device("adb", "TEST_ONLY")
        for path, offset, size in (("/dev/block/sdc;bad", 0, 4096), ("/dev/block/sdc", 1, 4096),
                                   ("/dev/block/sdc", 0, 0)):
            with self.assertRaises(ValueError):
                device.read(path, offset, size)

    def test_full_capture_verify_corruption_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            result = fp.capture_backup(self.device, folder, fp.inventory(self.device))
            self.assertTrue(result["complete"])
            self.assertFalse(result["slots_boot_tested"])
            self.assertFalse(result["device_partition_writes"])
            self.assertEqual(fp.verify_backup(folder), len(result["files"]))
            saved = folder / "backup-manifest.json"
            original = json.loads(saved.read_text())
            unsafe = copy.deepcopy(original)
            unsafe["files"]["../escape.bin"] = {"bytes": 1, "sha256": "0" * 64}
            saved.write_bytes(fp.json_bytes(unsafe))
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                fp.verify_backup(folder)
            missing = copy.deepcopy(original)
            del missing["files"]["boot_b.img"]
            saved.write_bytes(fp.json_bytes(missing))
            with self.assertRaisesRegex(ValueError, "missing"):
                fp.verify_backup(folder)
            saved.write_bytes(fp.json_bytes(original))
            (folder / "iomem.txt").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Corrupt"):
                fp.verify_backup(folder)

    def test_bad_device_hash_leaves_no_complete_manifest(self):
        self.device.bad_hash = True
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                fp.capture_backup(self.device, folder, fp.inventory(self.device))
            self.assertFalse((folder / "backup-manifest.json").exists())

    def test_missing_manifest_is_not_a_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(OSError):
                fp.verify_backup(Path(temp))


if __name__ == "__main__":
    unittest.main()
