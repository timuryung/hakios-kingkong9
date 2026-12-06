"""Extend the staged Darwin Mesa build to Valhall v9, preserving Bifrost v7.

This changes build coverage and dispatch only. It does not implement MT6789
power control, install a library, or claim that GPU jobs work on the phone.
"""
import difflib, sys
from pathlib import Path

root = Path(sys.argv[1])
changes = {
    'src/panfrost/lib/meson.build': [("? ['7'] :", "? ['7', '9'] :")],
    'src/gallium/drivers/panfrost/meson.build': [("? ['7'] :", "? ['7', '9'] :")],
    'src/gallium/drivers/panfrost/pan_screen.c': [
        ('/* Darwin builds Bifrost v7 alone, the first phone\'s Mali-G52 */',
         '/* Darwin: Mali-G52 (v7) and Mali-G57 (v9). Hardware support is separate. */'),
        ('      panfrost_cmdstream_screen_init_v7(screen);\n   else {',
         '      panfrost_cmdstream_screen_init_v7(screen);\n   else if (dev->arch == 9)\n      panfrost_cmdstream_screen_init_v9(screen);\n   else {'),
    ],
}
diff = []
for name, replacements in changes.items():
    path = root / name
    original = data = path.read_text()
    for old, new in replacements:
        assert data.count(old) == 1, (name, old, data.count(old))
        data = data.replace(old, new)
    path.write_text(data)
    diff.extend(difflib.unified_diff(original.splitlines(True), data.splitlines(True),
                                   fromfile='a/' + name, tofile='b/' + name))
(root.parent / 'g57-architecture.patch').write_text(''.join(diff))
print('Enabled v7/v9 library, command stream and architecture dispatch in staged Mesa')
