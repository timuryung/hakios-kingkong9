"""Two isolated emulator workers; certify only a fresh complete suite.
No device access. Per-case execution cannot create the runner certification.
"""
import argparse,concurrent.futures,json,subprocess,sys,uuid
from pathlib import Path
ap=argparse.ArgumentParser();ap.add_argument('--checkpoint',type=int,required=True)
ap.add_argument('--variant',choices=['plain','avb'],default='plain');ap.add_argument('--revision',required=True)
a=ap.parse_args();here=Path(__file__).resolve().parent
import re
assert re.fullmatch(r'[a-z0-9-]+',a.revision)
assert a.checkpoint==20,'Parallel mode currently limited to bounded loader/Wi-Fi tests'
out=here/'xnu-bringup'/f'checkpoint-{a.checkpoint}{"-avb" if a.variant=="avb" else ""}-{a.revision}'
build=json.loads((out/'build-verification.json').read_text())
cmd=[sys.executable,str(here/'test_xnu_checkpoint.py'),'--checkpoint',str(a.checkpoint),'--variant',a.variant,'--revision',a.revision]
cases=json.loads(subprocess.check_output(cmd+['--list-cases'],timeout=60))
assert cases and len(cases)==len(set(cases))
if build.get('wifi_wlan_rom'):
    # Surface new DMA faults first, while still certifying every fresh case.
    cases.sort(key=lambda name:0 if name=='real-xnu-el1-return' else 1 if name.startswith('wifi-listen-') else 2 if name.startswith('wifi-cap-') else 3 if name.startswith('wifi-wlan-download-') else 4 if name.startswith('wifi-wlan-rom-') else 5)
batch=uuid.uuid4().hex;directory=out/'emulator-cases'/batch;directory.mkdir(parents=True)
def run(name):
    result=subprocess.run(cmd+['--case',name,'--batch-id',batch,'--timeout-factor','2'],capture_output=True,timeout=240)
    (directory/(name+'.stdout.txt')).write_bytes(result.stdout+result.stderr)
    if result.returncode:
        print(result.stdout.decode(errors='replace')[-3000:]+result.stderr.decode(errors='replace')[-3000:],flush=True)
        raise RuntimeError(name+' failed')
    record=json.loads((directory/(name+'.json')).read_text())
    assert record['image_sha256']==build['image_sha256']
    assert len(record['tests'])==1 and record['tests'][0]['case']==name and record['tests'][0]['passed']
    print(name,'PASS',flush=True);return record['tests'][0]
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,cases))
assert [r['case'] for r in results]==cases
(out/'emulator-tests.json').write_text(json.dumps(dict(image_sha256=build['image_sha256'],
    tests=results,actual_hardware_proven=False,parallel_workers=2,fresh_batch_id=batch),indent=2)+'\n')
print('ALL',len(results),'cases passed; full-suite certification written.',flush=True)
