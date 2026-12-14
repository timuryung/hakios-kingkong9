#!/usr/bin/env python3
"""KingKong 9 preparation: read-only device inventory and local recovery captures.

No unlock, flash, reboot, partition write, or slot selection is implemented.
Python 3.10+; standard library only. Capture directories must be outside the repo.
"""
import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

FIRMWARE = "CUBOT_KINGKONG_9_D071C_V33_20260618"
REPO = Path(__file__).resolve().parents[1]
PROPS = ("ro.product.model", "ro.product.device", "ro.board.platform",
         "ro.build.display.id", "ro.boot.slot_suffix", "ro.boot.flash.locked",
         "ro.boot.vbmeta.device_state", "sys.boot_completed")
PARTITIONS = tuple(f"{p}_{s}" for p in
                   ("boot", "vendor_boot", "dtbo", "vbmeta", "vbmeta_system", "vbmeta_vendor")
                   for s in ("a", "b"))
REQUIRED = {f"{p}_{s}" for p in ("boot", "vendor_boot", "vbmeta") for s in ("a", "b")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Device:
    def __init__(self, adb, serial):
        require(bool(re.fullmatch(r"[A-Za-z0-9_.:-]+", serial)) and not serial.startswith("-"),
                "Invalid serial; use the exact value from adb devices.")
        self.adb, self.serial = adb, serial

    def run(self, *args, timeout=60):
        p = subprocess.run([self.adb, "-s", self.serial, *args],
                           capture_output=True, timeout=timeout)
        require(p.returncode == 0,
                "ADB command failed: " + p.stderr.decode(errors="replace")[:500])
        return p.stdout

    def shell(self, command, root=False, timeout=60):
        args = ("exec-out", "su", "-c", command) if root else ("exec-out", "sh", "-c", command)
        return self.run(*args, timeout=timeout)

    def read(self, path, offset, length, unit=4096):
        require(bool(re.fullmatch(r"/dev/block/(?:by-name/)?[a-zA-Z0-9_]+", path)), "Invalid block path")
        require(offset >= 0 and length > 0 and offset % unit == length % unit == 0,
                "Unaligned block read")
        # exec-out can merge remote stderr into stdout. Keep dd's record counts
        # out of the binary stream; exit status and exact length still gate reads.
        data = self.shell(f"dd if={path} bs={unit} skip={offset // unit} count={length // unit} 2>/dev/null",
                          root=True, timeout=300)
        require(len(data) == length, f"Short read of {path}: wanted {length}, got {len(data)}")
        return data


def inventory(device):
    require(device.run("get-state").strip() == b"device", "Unlock Android and authorize ADB first.")
    props = {p: device.shell("getprop " + p).decode().strip() for p in PROPS}
    battery_text = device.shell("dumpsys battery").decode()
    fields = dict(re.findall(r"^\s*([^:\r\n]+):\s*([^\r\n]+)", battery_text, re.M))
    level = int(fields.get("level", "-1"))
    scale = int(fields.get("scale", "100"))
    battery = level * 100 // scale if scale > 0 and 0 <= level <= scale else -1
    checks = {
        "model_matches": props["ro.product.model"] == "KINGKONG 9",
        "device_matches": props["ro.product.device"] == "KINGKONG_9",
        "soc_matches": props["ro.board.platform"].lower() == "mt6789",
        "tested_firmware_matches": props["ro.build.display.id"] == FIRMWARE,
        "android_finished_booting": props["sys.boot_completed"] == "1",
        "slot_known": props["ro.boot.slot_suffix"] in ("_a", "_b"),
        "battery_at_least_50_percent": battery >= 50,
    }
    return {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "serial": device.serial, "properties": props, "battery_percent": battery,
            "checks": checks, "device_partition_writes": False,
            "ready_to_flash": False,
            "scope": "Inventory only; no root check, slot boot test, or storage compatibility proof."}


def backup_guard(device, info):
    require(all(info["checks"].values()), "Preflight failed; see inventory.json checks. Do not override.")
    props = info["properties"]
    require(props["ro.boot.flash.locked"] == "0" and props["ro.boot.vbmeta.device_state"] == "unlocked",
            "Backup requires an unlocked bootloader; use the fresh-phone guide.")
    require(device.shell("id -u", root=True).strip() == b"0", "Grant root to ADB shell in Magisk.")
    snapshot = device.shell("snapshotctl dump", root=True)
    require(re.search(rb"^\s*Update state: none\s*$", snapshot, re.M) is not None and
            re.search(rb"^\s*Using snapuserd: 0\s*$", snapshot, re.M) is not None,
            "No idle snapshot state proven. Finish/cancel updates and investigate; do not bypass.")
    return snapshot


def super_geometry(prefix):
    require(len(prefix) >= 12288, "Truncated super geometry")
    a, b = prefix[4096:8192], prefix[8192:12288]
    require(a == b, "Super geometry copies differ")
    magic, size = struct.unpack_from("<II", a)
    require(magic == 0x616c4467 and size == 52, "Unsupported super geometry")
    check = bytearray(a[:size])
    check[8:40] = bytes(32)
    require(hashlib.sha256(check).digest() == a[8:40], "Super geometry checksum mismatch")
    maximum, slots, block = struct.unpack_from("<III", a, 40)
    require((maximum, slots, block) == (65536, 3, 4096), "Untested super geometry; stop for review")
    return 12288 + 2 * maximum * slots


def gpt_header(data, lba, sectors, unit):
    require(len(data) == unit and data[:8] == b"EFI PART", "Missing GPT signature")
    size, crc = struct.unpack_from("<II", data, 12)
    require(92 <= size <= unit, "Invalid GPT header length")
    check = bytearray(data[:size])
    check[16:20] = bytes(4)
    require(zlib.crc32(check) == crc, "GPT header checksum mismatch")
    current, alternate, first, last = struct.unpack_from("<QQQQ", data, 24)
    entries_lba, count, entry_size, entries_crc = struct.unpack_from("<QIII", data, 72)
    require(current == lba and alternate == (sectors - 1 if lba == 1 else 1), "GPT location mismatch")
    require(2 < first <= last < sectors - 1, "Invalid GPT usable range")
    require(1 <= count <= 4096 and 128 <= entry_size <= 4096 and entry_size % 128 == 0,
            "Unsupported GPT entry layout")
    length = count * entry_size
    padded = ((length + unit - 1) // unit) * unit
    require(entries_lba > 1 and entries_lba + padded // unit <= sectors - 1, "GPT entries out of bounds")
    require((lba == 1 and entries_lba + padded // unit <= first) or
            (lba == sectors - 1 and entries_lba > last), "GPT entries overlap usable space")
    return {"entries_lba": entries_lba, "length": length, "padded": padded,
            "entries_crc": entries_crc, "disk_guid": data[56:72].hex(),
            "first": first, "last": last}


def save_file(folder, name, data, records, **details):
    path = folder / name
    with path.open("xb") as stream:
        stream.write(data)
    records[name] = {"bytes": len(data), "sha256": sha(data), **details}


def capture_gpt(device, folder, records):
    super_node = device.shell("readlink -f /dev/block/by-name/super", root=True).decode().strip()
    require(re.fullmatch(r"/dev/block/sd[a-z]+[0-9]+", super_node) is not None,
            "Unsupported super block device; do not guess a GPT disk")
    disk = re.sub(r"[0-9]+$", "", super_node)
    unit = int(device.shell("blockdev --getss " + disk, root=True))
    total = int(device.shell("blockdev --getsize64 " + disk, root=True))
    require(unit == 4096 and total % unit == 0 and total >= 1024 * 1024, "Untested UFS disk geometry")
    sectors = total // unit
    tables = []
    for label, lba in (("primary", 1), ("backup", sectors - 1)):
        header = device.read(disk, lba * unit, unit, unit)
        parsed = gpt_header(header, lba, sectors, unit)
        offset = parsed["entries_lba"] * unit
        data = device.read(disk, offset, parsed["padded"], unit)
        entries = data[:parsed["length"]]
        require(zlib.crc32(entries) == parsed["entries_crc"], "GPT entries checksum mismatch")
        save_file(folder, f"gpt-{label}-header.bin", header, records, source=disk, offset=lba * unit)
        save_file(folder, f"gpt-{label}-entries.bin", data, records, source=disk, offset=offset)
        tables.append((parsed["disk_guid"], parsed["first"], parsed["last"], entries))
    require(tables[0] == tables[1], "Primary and backup GPT disagree")
    save_file(folder, "protective-mbr.bin", device.read(disk, 0, unit), records, source=disk, offset=0)
    save_file(folder, "gpt-prefix.bin", device.read(disk, 0, 32768), records, source=disk, offset=0)


def capture_backup(device, folder, info):
    records = {}
    snapshot = backup_guard(device, info)
    save_file(folder, "snapshot-before.txt", snapshot, records)
    listing = set(device.shell("ls -1 /dev/block/by-name", root=True).decode().splitlines())
    require(REQUIRED <= listing, "Required A/B boot, vendor_boot, or vbmeta partition is absent")
    sizes = {}
    for name in PARTITIONS:
        if name in listing:
            size = int(device.shell("blockdev --getsize64 /dev/block/by-name/" + name, root=True))
            require(0 < size <= 128 * 1024 * 1024 and size % 4096 == 0, "Unexpected size: " + name)
            if name.startswith("boot_"):
                require(size == 64 * 1024 * 1024, "Untested boot partition size")
            sizes[name] = size
    require(shutil.disk_usage(folder).free >= sum(sizes.values()) + 256 * 1024 * 1024,
            "Insufficient local free space")
    for name, size in sizes.items():
        path = "/dev/block/by-name/" + name
        data = device.read(path, 0, size)
        if name.startswith("boot_"):
            require(data[:8] == b"ANDROID!" and struct.unpack_from("<I", data, 40)[0] == 4,
                    "Untested Android boot header: " + name)
        if name.startswith("vendor_boot_"):
            require(data[:8] == b"VNDRBOOT" and struct.unpack_from("<I", data, 8)[0] == 4,
                    "Untested vendor boot header: " + name)
        remote = device.shell("sha256sum " + path, root=True, timeout=300).decode().split()[0]
        require(remote == sha(data), "Device/readback checksum mismatch: " + name)
        save_file(folder, name + ".img", data, records, source=path, offset=0)
    prefix = device.read("/dev/block/by-name/super", 0, 12288)
    length = super_geometry(prefix)
    metadata = device.read("/dev/block/by-name/super", 0, length)
    require(metadata[:12288] == prefix, "Super geometry changed during capture")
    save_file(folder, "super-metadata.bin", metadata, records, source="/dev/block/by-name/super", offset=0)
    prefix = device.read("/dev/block/by-name/super", 0, 1048576)
    require(prefix[:length] == metadata, "Metadata changed before full-prefix capture")
    save_file(folder, "super-prefix.bin", prefix, records, source="/dev/block/by-name/super", offset=0)
    capture_gpt(device, folder, records)
    fdt = device.shell("cat /sys/firmware/fdt", root=True)
    require(len(fdt) >= 40 and fdt[:4] == b"\xd0\x0d\xfe\xed" and
            struct.unpack_from(">I", fdt, 4)[0] == len(fdt), "Invalid live FDT")
    save_file(folder, "hardware.dtb", fdt, records)
    save_file(folder, "iomem.txt", device.shell("cat /proc/iomem", root=True), records)
    # Identity metadata only: this does not enable or configure Wi-Fi.
    address = device.shell("cat /sys/class/net/wlan0/address", root=True)
    require(re.fullmatch(rb"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\s*", address) is not None,
            "Cannot capture Wi-Fi identity; keep the incomplete backup for diagnosis")
    save_file(folder, "wifi-address.txt", address, records)
    after = inventory(device)
    after_snapshot = backup_guard(device, after)
    require(after["properties"] == info["properties"], "Phone identity/slot changed during capture")
    require(device.read("/dev/block/by-name/super", 0, length) == metadata, "Super metadata changed during capture")
    require(device.read("/dev/block/by-name/super", 0, 1048576) == prefix, "Super prefix changed during capture")
    save_file(folder, "snapshot-after.txt", after_snapshot, records)
    save_file(folder, "inventory.json", json_bytes(info), records)
    result = {"schema": 1, "complete": True, "files": records, "device_partition_writes": False,
              "missing_optional_partitions": sorted(set(PARTITIONS) - listing),
              "scope": "Boot/recovery metadata capture; excludes user data, full super, and other firmware partitions.",
              "slots_boot_tested": False, "ready_to_flash": False}
    (folder / "backup-manifest.json").write_bytes(json_bytes(result))
    verify_backup(folder)
    return result


def verify_backup(folder):
    manifest = json.loads((folder / "backup-manifest.json").read_text(encoding="utf-8"))
    require(manifest.get("schema") == 1 and manifest.get("complete") is True, "No complete backup manifest")
    files = manifest["files"]
    required = {n + ".img" for n in REQUIRED} | {"inventory.json", "super-metadata.bin", "hardware.dtb",
                "iomem.txt", "snapshot-before.txt", "snapshot-after.txt", "protective-mbr.bin",
                "gpt-primary-header.bin", "gpt-primary-entries.bin", "gpt-backup-header.bin", "gpt-backup-entries.bin"}
    require(required <= set(files), "Required backup files missing from manifest")
    for name, record in files.items():
        require(re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9]+", name) is not None, "Unsafe manifest filename")
        path = folder / name
        require(path.is_file() and not path.is_symlink() and path.resolve().parent == folder.resolve(),
                "Missing or redirected backup file: " + name)
        data = path.read_bytes()
        require(len(data) == record["bytes"] and sha(data) == record["sha256"], "Corrupt backup: " + name)
    return len(files)


def json_bytes(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def new_output(path):
    target = path.expanduser().resolve()
    require(target != REPO and REPO not in target.parents, "Use a private output directory outside this repository")
    require(not target.exists(), "Output already exists; use a new directory (partial backups are never overwritten)")
    target.mkdir(parents=True)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inventory", "backup"):
        p = sub.add_parser(name)
        p.add_argument("--adb", default="adb", help="Path to official Android platform-tools adb")
        p.add_argument("--serial", required=True)
        p.add_argument("--out", required=True, type=Path, help="New private directory outside repository")
    p = sub.add_parser("verify", help="Offline file integrity check; no phone connection")
    p.add_argument("--backup", required=True, type=Path)
    args = parser.parse_args(argv)
    folder = None
    try:
        if args.command == "verify":
            count = verify_backup(args.backup)
            print(f"Verified {count} captured files. This does not certify bootability or a complete phone backup.")
            return 0
        device = Device(args.adb, args.serial)
        folder = new_output(args.out)
        info = inventory(device)
        if args.command == "inventory":
            (folder / "inventory.json").write_bytes(json_bytes(info))
            print(json.dumps({"checks": info["checks"], "ready_to_flash": False}, indent=2))
            return 0 if all(info["checks"].values()) else 2
        (folder / "preflight.json").write_bytes(json_bytes(info))
        result = capture_backup(device, folder, info)
        print(f"Captured and verified {len(result['files'])} files in {folder}. No partitions written.")
        print("Next: follow FRESH-PHONE.md; neither slot bootability nor iOS installation is certified.")
        return 0
    except (ValueError, OSError, KeyError, TypeError, struct.error, subprocess.SubprocessError) as exc:
        print("STOP: " + str(exc), file=sys.stderr)
        if folder:
            print(f"Output retained for inspection at {folder}; do not use an incomplete backup.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
