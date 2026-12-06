"""Host-only Android boot v4 parsing/repacking. No phone or partition access.

Format: AOSP system/tools/mkbootimg/include/bootimg/bootimg.h.
Repacking changes the kernel, so neither the GKI signature nor the device AVB
footer can be reused. Output is explicitly unsigned and requires separate
device-specific bootloader/AVB validation; it is not proof of bootability.
"""
import struct

PAGE = 4096
HEADER_SIZE = 1584


def align(size):
    return (size + PAGE - 1) // PAGE * PAGE


def parse(data):
    if len(data) < PAGE or data[:8] != b'ANDROID!':
        raise ValueError('not a complete Android boot image')
    version = struct.unpack_from('<I', data, 40)[0]
    header_size = struct.unpack_from('<I', data, 20)[0]
    if version != 4 or header_size != HEADER_SIZE:
        raise ValueError('expected Android boot header v4, size 1584')
    kernel_size, ramdisk_size = struct.unpack_from('<II', data, 8)
    signature_size = struct.unpack_from('<I', data, 1580)[0]
    if not kernel_size:
        raise ValueError('empty kernel')
    ramdisk_offset = PAGE + align(kernel_size)
    signature_offset = ramdisk_offset + align(ramdisk_size)
    for offset, size in ((PAGE, kernel_size), (ramdisk_offset, ramdisk_size),
                         (signature_offset, signature_size)):
        if offset + size > len(data):
            raise ValueError('truncated boot image section')
    return {
        'header': data[:PAGE],
        'kernel': data[PAGE:PAGE + kernel_size],
        'ramdisk': data[ramdisk_offset:ramdisk_offset + ramdisk_size],
        'signature': data[signature_offset:signature_offset + signature_size],
    }


def replace_kernel(data, kernel, *, partition_size, allow_unsigned=False):
    if not allow_unsigned:
        raise ValueError('modified v4 images are unsigned; explicit --allow-unsigned required')
    if not kernel or len(kernel) >= 2 ** 32:
        raise ValueError('invalid replacement kernel size')
    if partition_size <= 0 or partition_size % PAGE:
        raise ValueError('partition size must be positive and page-aligned')
    parts = parse(data)
    header = bytearray(parts['header'])
    struct.pack_into('<I', header, 8, len(kernel))
    struct.pack_into('<I', header, 1580, 0)
    ramdisk = parts['ramdisk']
    size = PAGE + align(len(kernel)) + align(len(ramdisk))
    if size > partition_size:
        raise ValueError(f'image needs {size} bytes, partition has {partition_size}')
    # Padding/footer from the original image is deliberately not copied.
    return (bytes(header) + kernel + bytes(align(len(kernel)) - len(kernel))
            + ramdisk + bytes(align(len(ramdisk)) - len(ramdisk)))
