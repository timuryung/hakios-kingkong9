#!/usr/bin/env python3
"""
Put a bare-metal program in front of Android's kernel (header v2 or experimental v4).

  chainboot.py <android-boot.img> <program.bin> <out.img> [payload.bin]

LK decompresses the kernel to 0x40080000 and enters it there. The new kernel is gzip of:
program.bin, padded to CHAIN_OFFSET, then Android's own (uncompressed) Image. The program runs
first and then moves the Image down to 0x40080000 and starts it (mtkloader/fbdiag.c). An optional
payload (mtkloader's "XNUP") follows the Image, 16-aligned. The program's own arm64 header gets
the Image's length in res2 (0x28), the payload's offset in res3 (0x30) and a covering image_size.
Everything else - header fields, cmdline, ramdisk, dtb - is copied from the Android image.
For v4, vendor_boot is a separate image and is never changed. Pass both
--partition-size BYTES and --allow-unsigned; the old GKI signature and AVB
footer are discarded. The program's text_offset must match the stock kernel.
This packs bytes only; it does not validate a loader's memory map or drivers.
"""
import argparse
import gzip
import hashlib
import struct
import sys
from pathlib import Path

import bootimg_v4

CHAIN_OFFSET = 0x40000
BOOT_PARTITION = 32 << 20


def pad(b, n):
    return b + b'\0' * (-len(b) % n)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('src')
    parser.add_argument('program')
    parser.add_argument('out')
    parser.add_argument('payload', nargs='?')
    parser.add_argument('--partition-size', type=lambda value: int(value, 0))
    parser.add_argument('--allow-unsigned', action='store_true')
    args = parser.parse_args()
    src, prog_path, out = args.src, args.program, args.out
    if Path(out).resolve() in {Path(p).resolve() for p in (src, prog_path, args.payload) if p}:
        parser.error('output must not overwrite an input')
    payload = open(args.payload, 'rb').read() if args.payload else b''
    d = open(src, 'rb').read()
    if len(d) < 44 or d[:8] != b'ANDROID!':
        parser.error('not an Android boot image')
    ksize, _, rsize, _, ssize, _, _, page, hver = struct.unpack_from('<9I', d, 8)
    if hver == 4:
        if args.partition_size is None or not args.allow_unsigned:
            parser.error('v4 requires --partition-size and --allow-unsigned')
        parts = bootimg_v4.parse(d)
        kernel, ramdisk = parts['kernel'], parts['ramdisk']
        second = rdo = dtb = b''
        page = bootimg_v4.PAGE
    elif hver == 2:
        rdo_size = struct.unpack_from('<I', d, 1632)[0]
        dtb_size = struct.unpack_from('<I', d, 1648)[0]
        if page < 1660 or page & (page - 1):
            parser.error('invalid v2 page size')
    else:
        parser.error(f'unsupported boot header v{hver}')

    def pages(n):
        return (n + page - 1) // page * page

    if hver == 2:
        off = page
        extracted = []
        for size in (ksize, rsize, ssize, rdo_size, dtb_size):
            if off + size > len(d):
                parser.error('truncated v2 section')
            extracted.append(d[off:off + size])
            off += pages(size)
        kernel, ramdisk, second, rdo, dtb = extracted

    image = gzip.decompress(kernel) if kernel[:2] == b'\x1f\x8b' else kernel
    if len(image) < 64 or image[0x38:0x3c] != b'ARM\x64':
        parser.error('Android kernel is not an arm64 Image')
    linux_image_size = struct.unpack_from('<Q', image, 0x10)[0]

    prog = bytearray(open(prog_path, 'rb').read())
    if len(prog) < 64 or prog[0x38:0x3c] != b'ARM\x64':
        parser.error('program has no arm64 header')
    if len(prog) > CHAIN_OFFSET:
        parser.error('program too large')
    if hver == 4 and prog[8:16] != image[8:16]:
        parser.error('program text_offset differs from the stock kernel; port the loader first')
    payload_off = CHAIN_OFFSET + len(pad(image, 16)) if payload else 0
    total = max(CHAIN_OFFSET + linux_image_size, CHAIN_OFFSET + len(image), payload_off + len(payload))
    struct.pack_into('<Q', prog, 0x10, (total + 0xfffff) & ~0xfffff)
    struct.pack_into('<Q', prog, 0x28, len(image))
    struct.pack_into('<Q', prog, 0x30, payload_off)
    blob = bytes(prog) + b'\0' * (CHAIN_OFFSET - len(prog)) + image
    if payload:
        blob = pad(blob, 16) + payload
    new_kernel = gzip.compress(blob, 9, mtime=0)

    limit = args.partition_size if args.partition_size is not None else BOOT_PARTITION
    if hver == 4:
        img = bootimg_v4.replace_kernel(d, new_kernel, partition_size=limit,
                                        allow_unsigned=args.allow_unsigned)
    else:
        hdr = bytearray(d[:page])
        struct.pack_into('<I', hdr, 8, len(new_kernel))
        if rdo:
            struct.pack_into('<Q', hdr, 1636, page + pages(len(new_kernel)) + pages(len(ramdisk)) + pages(len(second)))
        sha = hashlib.sha1()
        for part in (new_kernel, ramdisk, second, rdo, dtb):
            sha.update(part)
            sha.update(struct.pack('<I', len(part)))
        hdr[576:608] = pad(sha.digest(), 32)
        img = bytes(hdr) + pad(new_kernel, page) + pad(ramdisk, page) + pad(second, page) + pad(rdo, page) + pad(dtb, page)
    # boot_a on the first phone is 32 MB: an image any larger is refused by fastboot, and a script that
    # sends fastboot's output nowhere would carry on as if it had been flashed
    if len(img) > limit:
        raise SystemExit(f'{out}: {len(img)} bytes exceeds partition size {limit}')
    open(out, 'wb').write(img)
    print(f'{out}: {len(img)} bytes (program {len(prog)}, Image {len(image)}, payload {len(payload)}, kernel gz {len(new_kernel)})')


if __name__ == '__main__':
    main()
