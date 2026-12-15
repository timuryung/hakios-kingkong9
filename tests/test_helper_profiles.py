"""Variant changes must preserve the bounded loader and Android return memory."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import helper_profiles as hp


class HelperProfilesTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((hp.CATALOG.parent / 'profile.json').read_text())['config']
        self.cfg['PROBE_UFS_BULK_LBA'] = 1000
        self.gl = hp.qualified('08fb3ef15f2fd8e5afc96620e89e2e925e32b50d0e5fd670de0a15a6e59d9ad0')
        self.metal = hp.qualified('c8954408883a5d92ecf63d8046982bbdd88fd5bad44b231a60424e053c5484c9')

    def test_unknown_image_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unqualified'): hp.qualified('0' * 64)

    def test_original_helper_leaves_memory_layout_unchanged(self):
        before = copy.deepcopy(self.cfg)
        hp.configure(self.cfg, self.gl)
        self.assertEqual(self.cfg, before)
        hp.verify(self.cfg, self.gl, [b'gl=1', b'fb_hz=30'])

    def test_larger_helper_moves_framebuffer_backup_out_of_its_data(self):
        old_backup = self.cfg['PROBE_XNU_FB_BACKUP']
        hp.configure(self.cfg, self.metal)
        self.assertGreater(self.cfg['PROBE_XNU_FB_BACKUP'], old_backup)
        hp.verify(self.cfg, self.metal, [b'gl=1', b'metal=1', b'fb_hz=30'])
        self.cfg['PROBE_XNU_FB_BACKUP'] = old_backup
        with self.assertRaisesRegex(ValueError, 'overlaps'): hp.verify(self.cfg, self.metal, [b'metal=1'])

    def test_mismatched_loader_hash_or_mode_and_unqualified_compositor_rejected(self):
        hp.configure(self.cfg, self.metal)
        for words in ([], [b'metal=0'], [b'metal=1', b'metal=1'], [b'metal=1', b'camtl=1']):
            with self.subTest(words=words):
                with self.assertRaises(ValueError): hp.verify(self.cfg, self.metal, words)
        self.cfg['PROBE_UFS_BULK_HASH'] ^= 1
        with self.assertRaisesRegex(ValueError, 'contents'): hp.verify(self.cfg, self.metal, [b'metal=1'])

    def test_memory_and_read10_overflow_rejected(self):
        self.cfg['XNU_MEMORY_SIZE'] = 1
        with self.assertRaisesRegex(ValueError, 'bounds'): hp.configure(self.cfg, self.metal)
        self.cfg['XNU_MEMORY_SIZE'] = 1 << 32
        self.cfg['PROBE_UFS_BULK_LBA'] = (1 << 32) - 1
        with self.assertRaisesRegex(ValueError, 'bounds'): hp.configure(self.cfg, self.metal)

    def test_compositor_requires_both_flags_and_rejects_duplicates(self):
        record = dict(self.metal, mode='metal-compositor')
        hp.configure(self.cfg, record)
        hp.verify(self.cfg, record, [b'metal=1', b'camtl=1', b'fb_hz=30'])
        for words in ([b'camtl=1'], [b'metal=1'], [b'metal=1', b'camtl=0'],
                      [b'metal=1', b'camtl=1', b'camtl=1']):
            with self.subTest(words=words), self.assertRaises(ValueError):
                hp.verify(self.cfg, record, words)

    def test_redraw_flag_is_bound_to_compositor_and_report(self):
        record = dict(self.metal, mode='metal-compositor')
        hp.configure(self.cfg, record)
        words = [b'fb_hz=30', b'metal=1', b'camtl=1', b'ca_dirty=0']
        hp.verify(self.cfg, record, words, redraw='full-frame')
        for bad, mode in ((words, 'partial'), (words, 'unknown'), (words[:-1], 'full-frame'),
                          (words + [b'ca_dirty=0'], 'full-frame')):
            with self.subTest(words=bad, mode=mode), self.assertRaises(ValueError):
                hp.verify(self.cfg, record, bad, redraw=mode)
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            hp.verify(self.cfg, self.metal, [b'metal=1', b'ca_dirty=0'], redraw='full-frame')

    def test_refresh_rate_must_match_single_boot_argument(self):
        record = dict(self.metal, mode='metal-compositor')
        hp.configure(self.cfg, record)
        base = [b'metal=1', b'camtl=1']
        for hz in (30, 60):
            hp.verify(self.cfg, record, base + [f'fb_hz={hz}'.encode()], refresh_hz=hz)
        for hz, args in ((60, []), (60, [b'fb_hz=30']), (30, [b'fb_hz=60']),
                         (60, [b'fb_hz=60', b'fb_hz=60']), (120, [b'fb_hz=120']),
                         (60.0, [b'fb_hz=60']), (True, [b'fb_hz=1'])):
            with self.subTest(hz=hz, args=args), self.assertRaises(ValueError):
                hp.verify(self.cfg, record, base + args, refresh_hz=hz)
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            hp.verify(self.cfg, self.metal, [b'metal=1', b'fb_hz=60'], refresh_hz=60)


if __name__ == '__main__': unittest.main()
