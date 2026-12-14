"""Offline checks that boot telemetry cannot hide configuration changes."""
import copy
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from dt_identity import BOOT_TIMINGS, DRAMC, GAUGE, hardware_hash, runtime_hash


class DeviceTreeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            '/bootprof': {name: struct.pack('>I', 100) for name in BOOT_TIMINGS},
            DRAMC: {'mr': bytes(32), 'mr_cnt': struct.pack('>I', 4), 'reg': b'addresses',
                    'dram_type': b'lpddr4', 'rk_size': b'sizes', 'ch_cnt': b'channels', 'freq_step': b'frequencies'},
            GAUGE: {'fg_swocv_i': bytes(4), 'fg_swocv_v': bytes(4), 'shutdown_time': bytes(4), 'compatible': b'known'},
            '/chosen': {'bootargs': b'console=test gftk_cts_auxadc_voltage=906 androidboot.veritymode=enforcing\0',
                        'linux,initrd-start': b'initrd-address',
                        'atag,videolfb': struct.pack('<QIII', 0xfe06c000, 1, 11904, 0x1e50000) + b'panel\0' + bytes(38)},
            '/memory': {'reg': b'ram'}, '/reserved-memory/framebuffer': {'reg': b'framebuffer'},
            '/soc/gpu': {'reg': b'gpu', 'interrupts': b'irq'},
        }

    def dt(self, address=4096, size=4096):
        data = bytearray(80)
        struct.pack_into('>II', data, 0, 0xd00dfeed, len(data))
        struct.pack_into('>I', data, 16, 48)
        struct.pack_into('>QQ', data, 48, address, size)
        return bytes(data)

    def runtime(self, nodes, data=None):
        return runtime_hash(self.dt() if data is None else data, lambda _: nodes.items())

    def test_reboot_samples_change_without_changing_identity_or_input(self):
        other = copy.deepcopy(self.nodes)
        other['/bootprof'] = {name: struct.pack('>I', 200) for name in BOOT_TIMINGS}
        other[DRAMC]['mr'] = bytes(range(32))
        other[GAUGE]['fg_swocv_i'] = b'\xff' * 4
        other[GAUGE]['fg_swocv_v'] = b'\x01' * 4
        other[GAUGE]['shutdown_time'] = b'\x02' * 4
        other['/chosen']['bootargs'] = other['/chosen']['bootargs'].replace(b'=906 ', b'=907 ')
        video = other['/chosen']['atag,videolfb']
        other['/chosen']['atag,videolfb'] = video[:12] + struct.pack('<I', 11834) + video[16:]
        before = copy.deepcopy(other)
        self.assertEqual(hardware_hash(self.nodes), hardware_hash(other))
        self.assertEqual(self.runtime(self.nodes), self.runtime(other))
        self.assertEqual(other, before)

    def test_hardware_and_diagnostic_shapes_remain_bound(self):
        for path, field in ((DRAMC, 'reg'), (DRAMC, 'mr_cnt'), (DRAMC, 'dram_type'), (DRAMC, 'rk_size'),
                            (DRAMC, 'ch_cnt'), (DRAMC, 'freq_step'), ('/soc/gpu', 'interrupts'),
                            (GAUGE, 'compatible'), (GAUGE, 'fg_swocv_v'), (GAUGE, 'shutdown_time'), (DRAMC, 'mr')):
            with self.subTest(path=path, field=field):
                other = copy.deepcopy(self.nodes); other[path][field] += b'x'
                self.assertNotEqual(hardware_hash(self.nodes), hardware_hash(other))
        for field in ('mr', 'mr_cnt'):
            other = copy.deepcopy(self.nodes); del other[DRAMC][field]
            self.assertNotEqual(hardware_hash(self.nodes), hardware_hash(other))

    def test_unrecognized_properties_are_not_ignored(self):
        other = copy.deepcopy(self.nodes); other['/bootprof']['unknown_t'] = bytes(4)
        self.assertNotEqual(hardware_hash(self.nodes), hardware_hash(other))
        other = copy.deepcopy(self.nodes); other[GAUGE]['reg'] = b'changed'
        self.assertNotEqual(hardware_hash(self.nodes), hardware_hash(other))

    def test_runtime_binding_keeps_memory_initrd_and_boot_security(self):
        for path, key in (('/memory', 'reg'), ('/reserved-memory/framebuffer', 'reg'),
                          ('/chosen', 'linux,initrd-start'), ('/chosen', 'bootargs')):
            with self.subTest(path=path, key=key):
                other = copy.deepcopy(self.nodes); other[path][key] += b'changed'
                self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))
        other = copy.deepcopy(self.nodes)
        other['/chosen']['bootargs'] = other['/chosen']['bootargs'].replace(b'enforcing', b'disabled')
        self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))
        other['/chosen']['bootargs'] = b'console=test gftk_cts_auxadc_voltage=not-a-sample\0'
        self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))

    def test_separate_fdt_reservations_remain_bound(self):
        self.assertNotEqual(self.runtime(self.nodes), self.runtime(self.nodes, self.dt(address=8192)))
        self.assertNotEqual(self.runtime(self.nodes), self.runtime(self.nodes, self.dt(size=8192)))
        for data in (b'', self.dt()[:-1], b'bad!' + self.dt()[4:]):
            with self.assertRaises(ValueError): self.runtime(self.nodes, data)
        broken = bytearray(self.dt()); struct.pack_into('>I', broken, 16, 8)
        with self.assertRaises(ValueError): self.runtime(self.nodes, bytes(broken))

    def test_display_mode_addresses_sizes_and_panel_remain_bound(self):
        for offset in (0, 8, 16, 20):
            other = copy.deepcopy(self.nodes)
            data = bytearray(other['/chosen']['atag,videolfb']); data[offset] ^= 1
            other['/chosen']['atag,videolfb'] = bytes(data)
            self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))
        for fps in (0, 6000, 9000, 11499, 12501, 14400):
            other = copy.deepcopy(self.nodes); data = bytearray(other['/chosen']['atag,videolfb'])
            struct.pack_into('<I', data, 12, fps); other['/chosen']['atag,videolfb'] = bytes(data)
            self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))
        other['/chosen']['atag,videolfb'] = self.nodes['/chosen']['atag,videolfb'] + b'x'
        self.assertNotEqual(self.runtime(self.nodes), self.runtime(other))


if __name__ == '__main__':
    unittest.main()
