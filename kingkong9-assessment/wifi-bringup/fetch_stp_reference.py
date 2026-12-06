"""Capture the vendor STP framing source for the MT6789 transport port."""
from pathlib import Path
import hashlib, json, urllib.request

root = Path(__file__).resolve().parent / 'reference-mt6789'
repo = 'xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_common'
tree = json.loads(urllib.request.urlopen('https://api.github.com/repos/' + repo + '/git/trees/vic?recursive=1', timeout=30).read())
base = 'https://raw.githubusercontent.com/' + repo + '/' + tree['sha'] + '/'
osal_paths = [r['path'] for r in tree['tree'] if r['path'].endswith('/osal.c')]
assert len(osal_paths) == 1, osal_paths
records = []
for remote, local, marker in (
    ('common_main/core/stp_core.c', 'stp_core.c', b'stp_send_ack'),
    (osal_paths[0], 'stp-osal.c', b'osal_crc16'),
):
    url = base + remote
    data = urllib.request.urlopen(url, timeout=30).read()
    assert marker in data
    (root / local).write_bytes(data)
    records.append(dict(url=url, file=local, bytes=len(data), sha256=hashlib.sha256(data).hexdigest()))
    print(local, len(data))
(root / 'stp-sources.json').write_text(json.dumps(records, indent=2) + '\n')
