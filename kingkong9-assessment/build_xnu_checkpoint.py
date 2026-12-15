"""Package the real XNU kernel for bounded early-checkpoint bring-up on slot A.
No device writes. The memory window is checked against captured DT and iomem.
"""
import argparse,gzip,hashlib,json,re,shutil,struct,subprocess,sys,tomllib
from pathlib import Path
ap=argparse.ArgumentParser(); ap.add_argument('--checkpoint',type=int,choices=(*range(1,6),10,11,12,14,16,17,19,20,21,22,23,24,25,26,27,28,29,50,51,52,53,54),required=True)
ap.add_argument('--avb-footer',action='store_true')
ap.add_argument('--revision',default='')
ap.add_argument('--gic-snapshot',action='store_true',help='Read measured GIC identification/state registers without writing them')
ap.add_argument('--display-snapshot',action='store_true',help='Read bootloader display overlay configuration; no display writes')
ap.add_argument('--gpu-power-snapshot',action='store_true',help='Read always-on MT6789 GPU power/PLL/bus status only; no GPU aperture or register writes')
ap.add_argument('--gpu-pmic-snapshot',action='store_true',help='Bounded read-only GPU rail transactions and GPU clock mux snapshot')
ap.add_argument('--wifi-state-snapshot',action='store_true',help='Read MT6789 always-on connectivity state and MT6366 supply registers; no radio MMIO or PMIC writes')
ap.add_argument('--wifi-supply-cycle',action='store_true',help='Brief MT6366 VCN18/VCN33 test and restoration; no radio/domain/clock access')
ap.add_argument('--wifi-power-cycle',action='store_true',help='Hold supplies while testing MT6789 clocks, reset, power domain and ID, then restore')
ap.add_argument('--wifi-firmware-copy',action='store_true',help='Copy verified soc2_2 firmware into reserved RAM, read back and restore; MCU stays reset')
ap.add_argument('--wifi-mcu-start',action='store_true',help='Start loaded MT6631 MCU briefly, poll ready signature, reset and restore all 5 MiB EMI')
ap.add_argument('--wifi-btif-query',action='store_true',help='After verified MCU readiness, send one read-only WMT query through polled BTIF; no radio function enable')
ap.add_argument('--wifi-stp-full',action='store_true',help='After verified basic WMT transport, negotiate full STP mode and verify its reply; no RF enable')
ap.add_argument('--wifi-wmt-init',action='store_true',help='Apply measured MT6789 WMT settings and bounded RF calibration, then reset/restore; no WLAN PDMA')
ap.add_argument('--wifi-wmt-extended',action='store_true',help='Accept bounded variable-length MT6631 calibration replies, based on native558-byte capture')
ap.add_argument('--wifi-wlan-state',action='store_true',help='After WMT initialization, take driver ownership and read the WLAN DMA baseline; no DMA enable')
ap.add_argument('--wifi-wlan-rom',action='store_true',help='After native idle-baseline proof, bounded WLAN ROM version queries over TX3/RX1, then power off and restore reserved RAM')
ap.add_argument('--wifi-wlan-download',action='store_true',help='After native ROM transport proof, load exact soc2_2 main WLAN firmware, verify ready, then restore')
ap.add_argument('--wifi-wlan-capability',action='store_true',help='After verified startup, request NIC capabilities on TX15 before shutdown')
ap.add_argument('--wifi-wlan-listen',action='store_true',help='Run one passive beacon receive test after the capability reply')
ap.add_argument('--gpu-power-cycle',action='store_true',help='MT6789 bounded GPU power/ID/shutdown test; no PMIC or voltage writes')
ap.add_argument('--gpu-jobs',action='store_true',help='Fixed G57 write jobs in private loader RAM, reset and power down afterward')
ap.add_argument('--gpu-xnu',action='store_true',help='Hold verified G57 power for XNU; reset and restore domains on loader return')
ap.add_argument('--gpu-render',action='store_true',help='Enable CoreAnimation GL only after recovered native G57 pixel-readback proof')
ap.add_argument('--framebuffer-console',action='store_true',help='Show the returned XNU log in the captured bootloader framebuffer, then restore pixels')
ap.add_argument('--xnu-framebuffer',action='store_true',help='Give XNU the measured boot framebuffer, with full pixel backup and restoration')
ap.add_argument('--run-seconds',type=int,choices=(5,15,20,90,300,600,3600),default=5,help='Bounded checkpoint 54 runtime')
ap.add_argument('--kernel-sha256',help='Select a hash-verified archived kernel without replacing the current GPU development kernel')
ap.add_argument('--ufs-snapshot',action='store_true',help='Read standard UFS host state without writing registers or issuing commands')
ap.add_argument('--ufs-gpt-read',action='store_true',help='Bounded single READ(10) of GPT header with controller restoration')
ap.add_argument('--ufs-cold-read',action='store_true',help='Reinitialize host/link, NOP and one GPT read, then disable controller for Android initialization')
ap.add_argument('--ufs-apfs-root',action='store_true',help='Read the checked 4 MiB helper APFS from an AVB-covered carrier inside boot_a')
ap.add_argument('--ufs-hs-g1',action='store_true',help='Test bounded HS-G1 negotiation before the helper APFS read')
ap.add_argument('--ufs-system-root',action='store_true',help='Load installed full system as md0 and helper as md1')
ap.add_argument('--helper-image',type=Path,help='Checked 4 MiB diagnostic helper carried inside boot A; installed bundle remains unchanged')
ap.add_argument('--identity-file',type=Path,help='Captured Android Wi-Fi address for read-only boot metadata')
ap.add_argument('--native-keys',type=int,choices=(0,1,2),default=0,help='KINGKONG9 buttons: 1 diagnostics, 2 deliver input events')
ap.add_argument('--native-ft-id-probe',action='store_true',help='One bounded FT8725 ID read with pin restoration; no touch events')
ap.add_argument('--native-ft-touch',action='store_true',help='After identifying FT8725, poll validated reports and deliver touch events')
ap.add_argument('--native-ft-calibration',action='store_true',help='Retain bounded touch samples and input queue latency statistics')
ap.add_argument('--software-display-budget',action='store_true',help='Single-core UI: one renderer, nearest scaling, 30 Hz software display timing')
ap.add_argument('--ufs-uic-diagnostic',action='store_true',help='Consume and log UIC error registers; no storage commands or MMIO writes')
args=ap.parse_args()
assert not args.wifi_state_snapshot or (args.checkpoint==20 and args.avb_footer and args.gic_snapshot and not args.gpu_power_snapshot and not args.ufs_snapshot)
assert not args.wifi_supply_cycle or (args.checkpoint==20 and args.avb_footer and args.gic_snapshot and not args.gpu_power_snapshot and not args.ufs_snapshot and not args.wifi_state_snapshot)
assert not args.wifi_power_cycle or args.wifi_supply_cycle
assert not args.wifi_firmware_copy or args.wifi_power_cycle
assert not args.wifi_mcu_start or args.wifi_firmware_copy
assert not args.wifi_btif_query or args.wifi_mcu_start
assert not args.wifi_stp_full or args.wifi_btif_query
assert not args.wifi_wmt_init or args.wifi_stp_full
assert not args.wifi_wlan_state or args.wifi_wmt_init
assert not args.wifi_wmt_extended or args.wifi_wmt_init
assert not args.wifi_wlan_rom or (args.wifi_wlan_state and args.wifi_wmt_extended)
assert not args.wifi_wlan_download or args.wifi_wlan_rom
assert not args.wifi_wlan_capability or args.wifi_wlan_download
assert not args.wifi_wlan_listen or args.wifi_wlan_capability
assert not args.gpu_power_snapshot or (args.gic_snapshot and (args.checkpoint==20 or args.gpu_xnu) and args.avb_footer)
assert not args.gpu_pmic_snapshot or args.gpu_power_snapshot
assert not args.gpu_power_cycle or args.gpu_pmic_snapshot
assert not args.gpu_jobs or args.gpu_power_cycle
assert not args.gpu_xnu or (args.gpu_power_cycle and not args.gpu_jobs and (args.checkpoint==20 or (args.ufs_system_root and args.checkpoint==54)))
assert not args.gpu_render or (args.gpu_xnu and args.checkpoint==54)
assert not args.helper_image or (args.ufs_system_root and args.avb_footer and args.checkpoint==54)
assert not args.identity_file or (args.ufs_system_root and args.checkpoint==54)
assert not args.native_keys or (args.ufs_system_root and args.checkpoint==54 and args.run_seconds in (90,300,600,3600))
assert not (args.native_ft_id_probe and args.native_ft_touch)
ft_mode=2 if args.native_ft_touch else 1 if args.native_ft_id_probe else 0
assert not args.native_ft_calibration or ft_mode==2
assert not args.software_display_budget or (args.xnu_framebuffer and args.checkpoint==54 and args.run_seconds in (90,300,600,3600))
assert not ft_mode or (args.ufs_system_root and args.checkpoint==54 and (args.run_seconds in (90,300,600,3600) or (ft_mode==1 and args.run_seconds==20)))
assert not args.xnu_framebuffer or (args.framebuffer_console and args.ufs_system_root and args.checkpoint==54)
assert not args.ufs_apfs_root or (args.ufs_cold_read and args.avb_footer and args.checkpoint==52)
assert not args.ufs_hs_g1 or args.ufs_apfs_root or args.ufs_system_root
assert not args.ufs_system_root or (not args.ufs_apfs_root and args.ufs_cold_read and args.ufs_hs_g1 and args.avb_footer and args.checkpoint in (52,53,54))
assert args.checkpoint!=54 or args.ufs_system_root
assert args.checkpoint < 21 or args.gic_snapshot, 'Interrupt checkpoints require measured GIC state preservation'
assert re.fullmatch(r'[a-z0-9-]*',args.revision)
ROOT=Path(__file__).resolve().parent.parent; HERE=ROOT/'kingkong9-assessment'
OUT=HERE/f'xnu-bringup/checkpoint-{args.checkpoint}{"-avb" if args.avb_footer else ""}{"-"+args.revision if args.revision else ""}'
assert not (OUT/'device-test-state.json').exists(), 'Preserve device-tested artifacts; use --revision for a new build'
OUT.mkdir(parents=True,exist_ok=True)
wifi_mac=None
if args.identity_file:
    identity=json.loads(args.identity_file.read_text())
    assert identity['device_serial']=='DEVICE_PRIVATE_VALUE'
    assert identity['source']=='Android /sys/class/net/wlan0/address'
    wifi_mac=bytes.fromhex(identity['wifi_mac'].replace(':',''))
    assert len(wifi_mac)==6 and not wifi_mac[0]&1 and wifi_mac not in (bytes(6),b'\xff'*6)
    (OUT/'identity-provenance.json').write_text(json.dumps(identity,indent=2)+'\n')
REPO=ROOT/'xnu-kernel-mtk-helio'
# Reject duplicate diagnostic IDs before an image can claim an ambiguous stop.
checkpoint_sites={}
for patch in (REPO/'kernel/patches').glob('*.patch'):
    for line in patch.read_text().splitlines():
        match=re.match(r'^\+\s*(?:loader_checkpoint\((\d+)\);|LOADER_CHECKPOINT\s+(\d+))',line)
        if match:
            number=int(match[1] or match[2])
            assert number not in checkpoint_sites, ('Duplicate checkpoint ID',number,checkpoint_sites.get(number),patch.name)
            checkpoint_sites[number]=patch.name
sys.path[:0]=[str(REPO/'loader'),str(REPO/'tools')]
from bootimg_v4 import parse as bootparse
from devicetree import parse as fdtparse
capture=HERE/'runtime-captures/20261204T223502.580730Z'
facts=json.loads((capture/'hardware-facts.json').read_text())
board=tomllib.loads((HERE/'port-draft/devices/kingkong9/board.toml').read_text())
# This interval is free System RAM in the phone's live map, not a reference-phone value.
base=0x200000000; memory_size=0x100000000; virt=0xfffffff004000000
loader_base=int(next(x['base'] for x in facts['iomem_regions'] if x['label']=='Kernel code'),16)
def disjoint(a,n,b,m): return a+n<=b or b+m<=a
dtb=(capture/'live.dtb').read_bytes(); nodes=dict(fdtparse(dtb))
ram_base,ram_size=struct.unpack('>QQ',nodes['/memory']['reg'])
assert ram_base<=base and base+memory_size<=ram_base+ram_size
reservations=[]
for node in facts['reserved_memory']:
    reservations.extend((int(r['base'],16),r['bytes'],node['node']) for r in node['ranges'])
off,=struct.unpack_from('>I',dtb,16)
while True:
    address,size=struct.unpack_from('>QQ',dtb,off); off+=16
    if address==size==0: break
    reservations.append((address,size,'FDT reservation table'))
system_ram=[]
for line in (capture/'iomem.txt').read_text().splitlines():
    match=re.fullmatch(r'(\s*)([0-9a-f]+)-([0-9a-f]+) : (.+)',line)
    if not match: continue
    a,b=int(match[2],16),int(match[3],16)+1
    if match[4]=='System RAM': system_ram.append((a,b))
    if match[4]=='reserved': reservations.append((a,b-a,'iomem reserved'))
assert any(a<=base and base+memory_size<=b for a,b in system_ram)
for a,n,label in reservations: assert disjoint(base,memory_size,a,n),label
initrd_a=int.from_bytes(nodes['/chosen']['linux,initrd-start'],'big')
initrd_b=int.from_bytes(nodes['/chosen']['linux,initrd-end'],'big')
assert disjoint(base,memory_size,initrd_a,initrd_b-initrd_a)

kernel_path=HERE/'components/xnu-arm64.experimental.macho'; k=kernel_path.read_bytes()
manifest=json.loads((HERE/'components/manifest.json').read_text())
assert hashlib.sha256(k).hexdigest()==manifest['files'][kernel_path.name]['sha256']
if args.kernel_sha256:
    assert re.fullmatch(r'[0-9a-f]{64}',args.kernel_sha256)
    kernel_path=HERE/'components/kernel-history'/(args.kernel_sha256+'.macho')
    k=kernel_path.read_bytes()
    assert hashlib.sha256(k).hexdigest()==args.kernel_sha256
magic,cpu,subtype,filetype,ncmds,command_bytes,flags,reserved=struct.unpack_from('<8I',k)
assert magic==0xfeedfacf and cpu==0x100000c and 32+command_bytes<=len(k)
p=32; segments=[]; symtab=None; entry=None
for i in range(ncmds):
    cmd,size=struct.unpack_from('<II',k,p)
    assert size>=8 and p+size<=32+command_bytes
    if cmd==0x19:
        name,va,vm_size,fo,fs,maxprot,initprot,nsects,flags=struct.unpack_from('<16sQQQQIIII',k,p+8)
        assert fs<=vm_size and fo+fs<=len(k)
        if vm_size: segments.append((name.rstrip(b'\0').decode(),va,vm_size,fo,fs,initprot))
    if cmd==2: symtab=struct.unpack_from('<IIII',k,p+8)
    if cmd==5: entry=struct.unpack_from('<Q',k,p+16+32*8)[0]
    p+=size
assert p==32+command_bytes and entry and symtab
segments.sort(key=lambda s:s[1])
assert all(a[1]+a[2]<=b[1] for a,b in zip(segments,segments[1:]))
assert any(s[1]<=entry<s[1]+s[4] and s[5]&4 for s in segments)
lo=min(s[1] for s in segments); hi=max(s[1]+s[2] for s in segments)
assert virt<=lo<hi<=virt+memory_size
align=lambda n:(n+0x3fff)&~0x3fff
flat_end=align(hi); dt_va=flat_end; dt=b''; dt_offsets={}
test_root=b''; ramdisk=None;ramdisk1=None;full_plan=None
carrier=None
if args.ufs_system_root:
    from prepare_system_load_plan import layout
    bundle=json.loads((HERE/'storage-loader/system-bundle/verification.json').read_text())['manifest']
    checksums=json.loads((HERE/'storage-loader/full-image-plan/checksums.json').read_text())
    for name,checksum in checksums.items():assert checksum['sha256']==manifest['files'][name]['sha256']
    start=(base+flat_end-virt+0x1fffff)&~0x1fffff
    full_plan,full_top=layout(bundle,base,memory_size,start)
    if args.helper_image:
        carrier=Path(args.helper_image).resolve().read_bytes()
        assert (len(carrier)==4<<20 or (args.gpu_xnu and 4<<20<len(carrier)<=15<<20)) and carrier[32:36]==b'NXSB'
        if len(carrier)!=4<<20:
            helper_proof=json.loads((Path(args.helper_image).resolve().parent/'build-verification.json').read_text())
            assert helper_proof['apfs_image_checked'] and helper_proof['helper_sha256']==hashlib.sha256(carrier).hexdigest()
        assert struct.unpack_from('<IQ',carrier,36)==(4096,len(carrier)//4096)
        gpt=json.loads((HERE/'storage-loader/gpt-reference.json').read_text())
        partition=next(p for p in gpt['partitions'] if p['name']=='boot_a')
        assert (partition['last_lba']-partition['first_lba']+1)*4096==64<<20
        digest=hashlib.sha256(carrier).hexdigest();fnv=0xcbf29ce484222325
        for byte in carrier:fnv=((fnv^byte)*0x100000001b3)&0xffffffffffffffff
        full_plan[1].update(bytes=len(carrier),read_commands=(len(carrier)+65535)//65536,last_read_bytes=len(carrier)%65536 or 65536,
            offset=48<<20,first_lba=partition['first_lba']+(48<<20)//4096,
            sha256=digest,source_partition='boot_a',source_path=str(Path(args.helper_image).resolve()))
        full_top=align(full_plan[1]['physical_address']+len(carrier))
        assert base+memory_size-full_top>=1<<30
        checksums['root.apfs']={'sha256':digest,'fnv1a64':fnv}
    ramdisk,ramdisk1=[(r['physical_address'],r['bytes']) for r in full_plan]
    assert ramdisk[0]>=base+flat_end-virt+0x8000
    (OUT/'full-system-layout.json').write_text(json.dumps(full_plan,indent=2)+'\n')
    if carrier:(OUT/'carrier-root.apfs').write_bytes(carrier)
    else:shutil.copyfile(HERE/'components/root.apfs',OUT/'carrier-root.apfs')
elif args.ufs_apfs_root:
    carrier=(HERE/'components/root.apfs').read_bytes()
    assert len(carrier)==4<<20 and hashlib.sha256(carrier).hexdigest()==manifest['files']['root.apfs']['sha256']
    assert carrier[32:36]==b'NXSB' and struct.unpack_from('<IQ',carrier,36)==(4096,len(carrier)//4096)
    root_va=flat_end+0x20000
    ramdisk=(base+root_va-virt,len(carrier))
    assert ramdisk[0]+ramdisk[1]<=base+memory_size
    (OUT/'carrier-root.apfs').write_bytes(carrier)
elif args.checkpoint in (52,53):
    test_root=Path(r'\\wsl.localhost\Ubuntu\home\port-builder\hakios-kingkong9\userland\hello').read_bytes()
    assert struct.unpack_from('<II',test_root)==(0xfeedfacf,0x100000c) and len(test_root)<0x10000
    root_va=flat_end+0x8000
    ramdisk=(base+root_va-virt,align(len(test_root)))
    (OUT/'darwin-hello-test.macho').write_bytes(test_root)
if args.checkpoint>=11:
    from checkpoint_device_tree import build as build_dt
    dt,dt_offsets,dt_report=build_dt(nodes,base,memory_size,ramdisk=ramdisk,ramdisk1=ramdisk1,display=args.xnu_framebuffer,watchdog=args.run_seconds>20,wifi_mac=wifi_mac,keys=bool(args.native_keys),ft_probe=bool(ft_mode),gpu=args.gpu_xnu)
    (OUT/'apple-device-tree.bin').write_bytes(dt)
    (OUT/'apple-device-tree.json').write_text(json.dumps(dt_report,indent=2)+'\n')
ba_va=flat_end+(0x4000 if dt else 0); end_va=ba_va+0x4000
if ramdisk and not carrier and not full_plan:
    assert root_va==end_va
    end_va+=ramdisk[1]
flat=bytearray(end_va-lo)
for name,va,n,fo,fs,prot in segments: flat[va-lo:va-lo+fs]=k[fo:fo+fs]
if dt: flat[dt_va-lo:dt_va-lo+len(dt)]=dt
if ramdisk and not carrier and not full_plan: flat[root_va-lo:root_va-lo+len(test_root)]=test_root
symoff,nsyms,stroff,strsize=symtab
assert symoff+nsyms*16<=len(k) and stroff+strsize<=len(k)
symbols={}
for i in range(nsyms):
    idx,typ,sect,desc,value=struct.unpack_from('<IBBHQ',k,symoff+16*i)
    assert idx<strsize
    end=k.index(0,stroff+idx,stroff+strsize)
    name=k[stroff+idx:end].decode('ascii',errors='replace')
    if name in ('_loader_stub_slot','_start_first_cpu','_loader_log','_loader_log_len','_gic_checkpoint_wait_irq','_sleh_irq','_rtclock_intr'):
        symbols[name]=value
slot=symbols['_loader_stub_slot']
assert lo<=slot and slot+32<=hi and flat[slot-lo:slot-lo+8]==b'XNULDRST'
pa=lambda va:base+va-virt
ba=ba_va-lo
struct.pack_into('<HH',flat,ba,2,2)
struct.pack_into('<QQQQ',flat,ba+8,virt,base,memory_size,full_top if full_plan else ramdisk[0]+ramdisk[1] if carrier else pa(end_va))
struct.pack_into('<Q',flat,ba+728,memory_size)
if dt: struct.pack_into('<QI',flat,ba+96,dt_va,len(dt))
assert args.run_seconds==5 or args.xnu_framebuffer
cmdline=b'cpus=1 debug=0x8 -enable_kprintf_spam serial=0 rd=md0'+(f' loader_return_after={args.run_seconds}'.encode() if args.checkpoint==54 else b'')+(b' kk9_wdt_pet=1' if args.run_seconds>20 else b'')+(f' kk9_keys={args.native_keys}'.encode() if args.native_keys else b'')+(f' kk9_ft_probe={ft_mode}'.encode() if ft_mode else b'')+(b' kk9_ft_trace=1' if args.native_ft_calibration else b'')+(b' fb_hz=30 fb_threads=1 fb_filter=0' if args.software_display_budget else b'')+b'\0'
if args.gpu_xnu:cmdline=cmdline[:-1]+(b' kk9_mali=1 gl=1\0' if args.gpu_render else b' kk9_mali=1 gl=0\0')
assert len(cmdline)<=608
flat[ba+108:ba+108+len(cmdline)]=cmdline
wifi_firmware_plan=None;wifi_firmware_source=None;wifi_firmware_backup=0x208000000
if args.wifi_firmware_copy:
    prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-power-v1'
    recovered=json.loads((prior/'device-test-state.json').read_text())
    proof=json.loads((prior/'wifi-power-result.json').read_text())
    assert proof['complete'] and proof['image_sha256']==recovered['image_sha256']
    assert all(recovered[k] for k in ('wifi_domain_cycle_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
    wifi_firmware_plan=json.loads((HERE/'wifi-bringup/rom-firmware-plan.json').read_text())
    blob=(HERE/'wifi-bringup/rom-firmware-payload.bin').read_bytes()
    assert hashlib.sha256(blob).hexdigest()==wifi_firmware_plan['blob_sha256'] and len(blob)==wifi_firmware_plan['blob_bytes']
    assert wifi_firmware_plan['adie']==0x6631 and wifi_firmware_plan['flavor']=='d'
    assert struct.unpack('>QQ',nodes['/reserved-memory/mblock-32-consys_emi_reserved']['reg'])==(0x7e000000,0x500000)
    assert [r['physical_address'] for r in wifi_firmware_plan['images']]==[0x7e000000,0x7e170000,0x7e2a0000]
    for r in wifi_firmware_plan['images']:
        payload=blob[r['blob_offset']:r['blob_offset']+r['payload_bytes']]
        assert len(payload)==r['payload_bytes'] and hashlib.sha256(payload).hexdigest()==r['payload_sha256']
        assert 0<r['payload_bytes']<0x100000 and r['payload_bytes']%4==0
    wifi_firmware_source=pa(end_va)
    flat.extend(blob);flat.extend(bytes(align(len(flat))-len(flat)))
    assert wifi_firmware_source+len(blob)<wifi_firmware_backup
    assert base<=wifi_firmware_backup and wifi_firmware_backup+align(len(blob))<=base+memory_size
    if args.wifi_mcu_start:
        prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-firmware-v1'
        state=json.loads((prior/'device-test-state.json').read_text())
        assert all(state[k] for k in ('wifi_firmware_copy_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
        assert wifi_firmware_backup+0x500000<=base+memory_size
        if args.wifi_btif_query:
            prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-mcu-v3'
            state=json.loads((prior/'device-test-state.json').read_text())
            assert all(state.get(k) for k in ('wifi_mcu_ready_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
            if args.wifi_stp_full:
                state=json.loads((HERE/'xnu-bringup/checkpoint-20-avb-wifi-btif-v2/device-test-state.json').read_text())
                assert all(state.get(k) for k in ('wifi_wmt_query_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                if args.wifi_wmt_init:
                    state=json.loads((HERE/'xnu-bringup/checkpoint-20-avb-wifi-stp-v1/device-test-state.json').read_text())
                    assert all(state.get(k) for k in ('wifi_stp_full_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                    if args.wifi_wmt_extended:
                        evidence=HERE/'xnu-bringup/checkpoint-20-avb-wifi-init-v3'
                        state=json.loads((evidence/'device-test-state.json').read_text())
                        capture=json.loads((evidence/'wifi-init-capture-decoded.json').read_text())
                        assert all(state.get(k) for k in ('wifi_stp_full_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                        assert capture['image_sha256']==state['image_sha256']
                        assert capture['log_sha256']==hashlib.sha256((evidence/'device-console-ramoops.txt').read_bytes()).hexdigest()
                        assert any(f.get('task')==4 and f.get('declared_length')==558 and f.get('header_checksum_ok') and
                            f.get('payload_hex','').startswith('02142a020001') for f in capture['frames'])
                    if args.wifi_wlan_state and not args.wifi_wmt_extended:
                        state=json.loads((HERE/'xnu-bringup/checkpoint-20-avb-wifi-init-v1/device-test-state.json').read_text())
                        assert all(state.get(k) for k in ('wifi_wmt_initialized_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                    # Extended candidate may pair the read-only WLAN baseline
                    # with initialization: the native callback is gated on all
                    # ten complete, CRC/status/sequence-verified WMT replies.
                    if args.wifi_wlan_rom:
                        evidence=HERE/'xnu-bringup/checkpoint-20-avb-wifi-init-v4'
                        state=json.loads((evidence/'device-test-state.json').read_text())
                        baseline=json.loads((evidence/'wifi-wlan-state-result.json').read_text())
                        assert all(state.get(k) for k in ('wifi_wmt_initialized_verified','wifi_wlan_idle_baseline','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                        assert baseline['ready_for_dma'] and baseline['image_sha256']==state['image_sha256']
                        assert baseline['log_sha256']==hashlib.sha256((evidence/'device-console-ramoops.txt').read_bytes()).hexdigest()
                        assert wifi_firmware_backup+0x500000<=0x208600000 and 0x208610000<=base+memory_size
                        host=json.loads((HERE/'wifi-bringup/wlan-rom-host-tests.json').read_text())
                        assert host['passed'] and len(host['cases'])==14
                        for name,digest in host['sources'].items():
                            path=(HERE/'wifi-bringup'/name) if name.endswith('.c') else REPO/'loader'/name
                            assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    if args.wifi_wlan_download:
        evidence=HERE/'xnu-bringup/checkpoint-20-avb-wifi-rom-v2'
        state=json.loads((evidence/'device-test-state.json').read_text())
        proof=json.loads((evidence/'wifi-wlan-rom-result.json').read_text())
        assert proof['complete'] and proof['image_sha256']==state['image_sha256']
        assert proof['log_sha256']==hashlib.sha256((evidence/'device-console-ramoops.txt').read_bytes()).hexdigest()
        assert all(state.get(k) for k in ('wifi_wlan_rom_verified','wifi_wlan_reserved_ram_restored','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
        download_plan=json.loads((HERE/'wifi-bringup/wlan-download-plan.json').read_text())
        download_blob=(HERE/'wifi-bringup/wlan-download-payload.bin').read_bytes()
        assert len(download_blob)==download_plan['payload_bytes']==697680
        assert hashlib.sha256(download_blob).hexdigest()==download_plan['payload_sha256']=='4378df1759bc10aa92b2987c25339c8312e757585f959ee8680e7d3b344baa03'
        assert download_plan['payload_fnv64']==0x6c4b2e1d59415bf5 and download_plan['entry']==0x77000
        host=json.loads((HERE/'wifi-bringup/wlan-download-host-tests.json').read_text())
        assert host['passed'] and [t['groups'] for t in host['tests']]==[4,14] and all(t['passed'] for t in host['tests'])
        for name,digest in host['sources'].items():
            path=REPO/'loader'/name if name.endswith('.h') else HERE/'wifi-bringup'/name
            assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
        wifi_download_source=pa(lo)+len(flat)
        assert wifi_download_source+len(download_blob)<wifi_firmware_backup
        flat.extend(download_blob);flat.extend(bytes(align(len(flat))-len(flat)))
        (OUT/'wifi-wlan-download-plan.json').write_text(json.dumps(download_plan,indent=2)+'\n')
        (OUT/'wifi-wlan-download-payload.bin').write_bytes(download_blob)
    struct.pack_into('<Q',flat,ba+32,pa(lo)+len(flat))
    (OUT/'wifi-firmware-plan.json').write_text(json.dumps(wifi_firmware_plan,indent=2)+'\n')
(OUT/'xnu-flat.bin').write_bytes(flat)

definitions={'PROBE_CONSOLE':board['ramoops']['console'],'PROBE_CONSOLE_SIZE':board['ramoops']['console_size'],
             'PROBE_CHECKPOINT':args.checkpoint,'XNU_PHYS_BASE':base,'XNU_MEMORY_SIZE':memory_size,
             'XNU_VIRT_BASE':virt,'XNU_FLAT_DEST':pa(lo),'XNU_FLAT_SIZE':len(flat),
             'XNU_ENTRY':pa(entry),'XNU_STUB_SLOT':pa(slot),'XNU_BOOT_ARGS':pa(ba_va),
             'XNU_PAYLOAD_OFFSET':64}
if dt:
    definitions.update(XNU_DEVICE_TREE=pa(dt_va),XNU_DEVICE_TREE_SIZE=len(dt),
        XNU_DT_TIMEBASE=pa(dt_va)+dt_offsets['/device-tree/cpus/cpu0/timebase-frequency'],
        XNU_DT_FIXED_FREQ=pa(dt_va)+dt_offsets['/device-tree/cpus/cpu0/fixed-frequency'])
if args.gic_snapshot:
    assert dt, 'The GIC snapshot requires measured device-tree ranges'
    dist,dist_size,redist,redist_size=dt_report['gic']
    assert dist_size>=0x1000 and redist_size>=0x20000
    definitions.update(PROBE_GICD=dist,PROBE_GICD_SIZE=dist_size,PROBE_GICR=redist,PROBE_GICR_SIZE=redist_size)
if args.display_snapshot:
    assert args.gic_snapshot, 'Use the established exception-protected snapshot path'
    for key,path in [('PROBE_OVL0','/soc/disp_ovl0@14005000'),('PROBE_OVL1','/soc/disp_ovl0_2l@14006000')]:
        props=nodes[path]
        assert props.get('status',b'okay\0')==b'okay\0'
        address,size=struct.unpack('>QQ',props['reg'])
        assert size==0x1000
        definitions[key]=address
if args.gpu_power_snapshot:
    for key,path,expected in (
        ('PROBE_GPU_SPM','/power-controller@10006000',0x10006000),
        ('PROBE_GPU_INFRA','/syscon@10001000',0x10001000),
        ('PROBE_GPU_PLL','/syscon@1000C000',0x1000c000)):
        props=nodes[path]
        assert any(b'mt6789' in c for c in props['compatible'].split(b'\0'))
        address,size=struct.unpack('>QQ',props['reg'])
        assert (address,size)==(expected,0x1000)
        definitions[key]=address
if args.gpu_pmic_snapshot:
    assert nodes['/soc/pwrap@10026000/mt6366']['compatible']==b'mediatek,mt6366\0'
    props=nodes['/syscon@10000000']
    assert struct.unpack('>QQ',props['reg'])==(0x10000000,0x1000)
    assert struct.unpack('>QQ',nodes['/soc/pwrap@10026000']['reg'][:16])==(0x10026000,0x1000)
    definitions.update(PROBE_GPU_PMIC=1,PROBE_GPU_TOP=0x10000000)
if args.wifi_state_snapshot or args.wifi_supply_cycle:
    assert nodes['/soc/consys@18002000']['compatible']==b'mediatek,mt6789-consys\0'
    assert nodes['/soc/pwrap@10026000/mt6366']['compatible']==b'mediatek,mt6366\0'
    for path,address in (('/power-controller@10006000',0x10006000),('/syscon@10001000',0x10001000),('/soc/pwrap@10026000',0x10026000)):
        assert struct.unpack('>QQ',nodes[path]['reg'][:16])==(address,0x1000)
    definitions['PROBE_WIFI_SUPPLIES' if args.wifi_supply_cycle else 'PROBE_WIFI_STATE']=1
    if args.wifi_power_cycle:
        prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-supplies-v1'
        proof=json.loads((prior/'wifi-supplies-result.json').read_text())
        state=json.loads((prior/'device-test-state.json').read_text())
        assert proof['complete'] and proof['image_sha256']==state['image_sha256']
        assert all(state[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
        definitions['PROBE_WIFI_POWER']=1
    if args.wifi_firmware_copy:
        definitions.update(PROBE_WIFI_FIRMWARE=1,PROBE_WIFI_FW_SOURCE=wifi_firmware_source,
            PROBE_WIFI_FW_BYTES=wifi_firmware_plan['blob_bytes'],PROBE_WIFI_FW_BACKUP=wifi_firmware_backup,
            PROBE_WIFI_FW_BACKUP_BYTES=0x500000 if args.wifi_mcu_start else align(wifi_firmware_plan['blob_bytes']))
        if args.wifi_mcu_start:definitions['PROBE_WIFI_MCU']=1
        if args.wifi_btif_query:definitions['PROBE_WIFI_BTIF']=1
        if args.wifi_stp_full:definitions['PROBE_WIFI_STP']=1
        if args.wifi_wmt_init:definitions['PROBE_WIFI_INIT']=1
        if args.wifi_wmt_extended:definitions['PROBE_WIFI_INIT_EXTENDED']=1
        if args.wifi_wlan_state:definitions['PROBE_WIFI_WLAN_STATE']=1
        if args.wifi_wlan_rom:definitions['PROBE_WIFI_WLAN_ROM']=1
        if args.wifi_wlan_download:definitions.update(PROBE_WIFI_WLAN_DOWNLOAD=1,PROBE_WIFI_DL_SOURCE=wifi_download_source)
        if args.wifi_wlan_capability:definitions['PROBE_WIFI_WLAN_CAPABILITY']=1
        if args.wifi_wlan_listen:definitions['PROBE_WIFI_WLAN_LISTEN']=1
        for n,r in enumerate(wifi_firmware_plan['images']):
            definitions.update({f'PROBE_WIFI_FW{n}_OFFSET':r['blob_offset'],f'PROBE_WIFI_FW{n}_BYTES':r['payload_bytes'],f'PROBE_WIFI_FW{n}_HASH':r['fnv1a64']})
    if args.wifi_supply_cycle:
        prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-state-v1'
        proof=json.loads((prior/'wifi-state-snapshot.json').read_text())
        state=json.loads((prior/'device-test-state.json').read_text())
        assert proof['complete'] and proof['connectivity_domain_off_at_entry']
        assert proof['image_sha256']==state['image_sha256']
        assert all(state[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
if args.gpu_power_cycle:
    prior=HERE/'xnu-bringup/checkpoint-20-avb-gpu-rails-v1'
    proof=json.loads((prior/'gpu-rail-snapshot.json').read_text())
    recovered=json.loads((prior/'device-test-state.json').read_text())
    assert proof['complete'] and proof['image_sha256']==recovered['image_sha256']
    assert all(recovered[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
    vals={r['register']:r['value'] for r in proof['registers']}
    assert vals[0x1508]&vals[0x1bc8]&vals[0x1520]&vals[0x1be4]&1
    assert struct.unpack('>QQ',nodes['/syscon@13fbf000']['reg'])==(0x13fbf000,0x1000)
    assert nodes['/soc/mali@13000000']['compatible']==b'mediatek,mali\0arm,mali-valhall\0'
    assert struct.unpack('>QQ',nodes['/soc/mali@13000000']['reg'])==(0x13000000,0x4000)
    definitions['PROBE_GPU_POWER_CYCLE']=1
if args.gpu_xnu:
    prior=HERE/'xnu-bringup/checkpoint-20-avb-gpu-jobs-v1'
    state=json.loads((prior/'device-test-state.json').read_text())
    proof=json.loads((prior/'build-verification.json').read_text())
    assert all(state.get(k) for k in ('gpu_jobs_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
    assert state['image_sha256']==proof['image_sha256']
    assert hashlib.sha256((REPO/'loader/kingkong9_gpu_power.h').read_bytes()).hexdigest()==proof['gpu_power_source_sha256']
    definitions['PROBE_GPU_XNU']=1
    if args.gpu_render:
        matches=[]
        for path in (HERE/'xnu-bringup').glob('checkpoint-54-avb-ufs-system-gpu-*/gpu-render-result.json'):
            rendering=json.loads(path.read_text())
            if rendering.get('gpu_gl_rendering_verified') and rendering['kernel_sha256']==hashlib.sha256(k).hexdigest():matches.append(path)
        assert matches,'No recovered native GL readback proof for this kernel'
        folder=matches[-1].parent
        rendering=json.loads((folder/'gpu-render-result.json').read_text())
        assert all(rendering.get(k) for k in ('gpu_gl_rendering_verified','normal_rooted_a_restored','boot_b_hash_verified','super_metadata_prefix_verified'))
        prior_build=json.loads((folder/'build-verification.json').read_text())
        assert rendering['image_sha256']==prior_build['image_sha256']
        assert rendering['kernel_sha256']==hashlib.sha256(k).hexdigest()
        assert rendering['log_sha256']==hashlib.sha256((folder/'device-console-ramoops.txt').read_bytes()).hexdigest()
        assert prior_build['carrier_sha256']==hashlib.sha256(carrier).hexdigest()
if args.gpu_jobs:
    prior=HERE/'xnu-bringup/checkpoint-20-avb-gpu-power-v1'
    state=json.loads((prior/'device-test-state.json').read_text())
    assert all(state.get(k) for k in ('gpu_power_cycle_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
    assert state['image_sha256']==json.loads((prior/'build-verification.json').read_text())['image_sha256']
    assert state['gpu_power_cycle_result']['up']['mmu']==0x2830
    definitions['PROBE_GPU_JOBS']=1
if args.ufs_snapshot:
    assert args.gic_snapshot, 'Use the established exception-protected snapshot path'
    props=nodes['/soc/ufshci@11270000']
    assert props['compatible']==b'mediatek,mt8183-ufshci\0'
    assert props.get('status',b'okay\0')==b'okay\0'
    address,size=struct.unpack('>QQ',props['reg'])
    assert (address,size)==(0x11270000,0x2300)
    definitions.update(PROBE_UFS_BASE=address,PROBE_UFS_SIZE=size)
if args.ufs_uic_diagnostic:
    assert args.ufs_snapshot and not (args.ufs_gpt_read or args.ufs_cold_read)
    definitions['PROBE_UFS_UIC_DIAGNOSTIC']=1
if args.ufs_gpt_read or args.ufs_cold_read:
    assert args.ufs_snapshot
    assert not (args.ufs_gpt_read and args.ufs_cold_read)
    evidence=HERE/'xnu-bringup/checkpoint-53-avb-ufs-snapshot'
    state=json.loads((evidence/'device-test-state.json').read_text())
    snap=json.loads((evidence/'ufs-snapshot.json').read_text())
    assert state['normal_rooted_a_restored'] and state['boot_b_stock_hash_verified'] and snap['complete']
    assert snap['image_sha256']==state['image_sha256']
    regs={r['offset']:r['value'] for r in snap['registers']}
    old_start,old_end=0x50f00000,0x66f00000
    assert any(a<=old_start and old_end<=b for a,b in system_ram)
    for a,n,label in reservations: assert disjoint(old_start,old_end-old_start,a,n),label
    assert disjoint(old_start,old_end-old_start,loader_base,64<<20)
    assert disjoint(old_start,old_end-old_start,initrd_a,initrd_b-initrd_a)
    assert base+12288<=pa(lo)
    header=(HERE/'storage-loader/android-sdc-gpt-prefix.bin').read_bytes()[4096:8192]
    assert header[:8]==b'EFI PART' and len(header)==4096
    checksum=0xcbf29ce484222325
    for b in header:checksum=((checksum^b)*0x100000001b3)&0xffffffffffffffff
    definitions.update(PROBE_UFS_READ=1,PROBE_UFS_AREA=base,PROBE_UFS_CAP=regs[0],
        PROBE_UFS_OLD_LIST=regs[0x50]|regs[0x54]<<32,
        PROBE_UFS_OLD_RAM_START=old_start,PROBE_UFS_OLD_RAM_END=old_end,
        PROBE_UFS_GPT_HASH=checksum)
    if args.ufs_cold_read:
        del definitions['PROBE_UFS_READ']
        definitions.update(PROBE_UFS_COLD_READ=1,PROBE_UFS_AREA=loader_base+(0x28000 if args.gpu_xnu else 0x20000))
        stock_ufs=HERE/'storage-loader/stock-ufs-mediatek.ko'
        assert hashlib.sha256(stock_ufs.read_bytes()).hexdigest()=='7742cb69a4e2259898e2856c726fa0aabc9446dac0b3a43e2cb8cbc4acf98090'
        definitions['PROBE_UFS_RESET_SMC']=0xc2000276
        definitions['PROBE_UFS_INIT_HANDSHAKE']=1
        definitions['PROBE_UFS_RESET_ATTENTION_RETRY']=1
        # Resolve ONLY the three UFS host resets from this phone's captured DT.
        # ti,syscon-reset tuples: assert offset/bit, release offset/bit,
        # status offset/bit, flags. 28 = SET, SET, no status register.
        resets=struct.unpack('>6I',nodes['/soc/ufshci@11270000']['resets'])
        assert nodes['/soc/ufshci@11270000']['reset-names']==b'hci_rst\0unipro_rst\0crypto_rst\0'
        provider=nodes['/syscon@10001000/reset-controller']
        assert provider['compatible']==b'ti,syscon-reset\0'
        phandle=int.from_bytes(provider['phandle'],'big')
        assert resets==(phandle,1,phandle,2,phandle,3)
        reset_base,reset_size=struct.unpack('>QQ',nodes['/syscon@10001000']['reg'])
        assert (reset_base,reset_size)==(0x10001000,0x1000)
        cells=struct.unpack('>28I',provider['ti,reset-bits'])
        for label,index,expected in [('HCI',1,(0x130,15,0x134,15,0,0,28)),
                                     ('UNIPRO',2,(0x140,7,0x144,7,0,0,28)),
                                     ('CRYPTO',3,(0x150,21,0x154,21,0,0,28))]:
            row=cells[index*7:(index+1)*7]
            assert row==expected and row[2]+4<=reset_size
            definitions['PROBE_UFS_RESET_'+label+'_ASSERT']=reset_base+row[0]
            definitions['PROBE_UFS_RESET_'+label+'_RELEASE']=reset_base+row[2]
            definitions['PROBE_UFS_RESET_'+label+'_MASK']=1<<row[1]
        assert definitions['PROBE_UFS_AREA']+0x4000<=loader_base+0x40000
        if carrier:
            gpt=json.loads((HERE/'storage-loader/gpt-reference.json').read_text())
            partition=next(p for p in gpt['partitions'] if p['name']=='boot_a')
            assert (partition['last_lba']-partition['first_lba']+1)*4096==64<<20
            bulk_hash=0xcbf29ce484222325
            for b in carrier:bulk_hash=((bulk_hash^b)*0x100000001b3)&0xffffffffffffffff
            definitions.update(PROBE_UFS_BULK_DEST=ramdisk[0],PROBE_UFS_BULK_BYTES=len(carrier),
                PROBE_UFS_BULK_LBA=partition['first_lba']+(48<<20)//4096,PROBE_UFS_BULK_HASH=bulk_hash)
            if args.ufs_hs_g1:definitions['PROBE_UFS_HS_G1']=1
        if full_plan:
            wdt=nodes['/soc/watchdog@10007000']
            assert b'mediatek,mt6589-wdt\0' in wdt['compatible']
            assert struct.unpack('>QQ',wdt['reg'])==(0x10007000,0x100)
            definitions['PROBE_WATCHDOG_BASE']=0x10007000
            system,helper=full_plan
            definitions.update(PROBE_UFS_HS_G1=1,
                PROBE_UFS_BULK_DEST=helper['physical_address'],PROBE_UFS_BULK_BYTES=helper['bytes'],
                PROBE_UFS_BULK_LBA=helper['first_lba'],PROBE_UFS_BULK_HASH=checksums['root.apfs']['fnv1a64'],
                PROBE_UFS_SYSTEM_DEST=system['physical_address'],PROBE_UFS_SYSTEM_BYTES=system['bytes'],
                PROBE_UFS_SYSTEM_LBA=system['first_lba'],PROBE_UFS_SYSTEM_HASH=checksums['system.apfs']['fnv1a64'])
if args.framebuffer_console:
    assert args.display_snapshot and args.checkpoint>=21
    evidence=HERE/'xnu-bringup/checkpoint-21-avb-display-read'
    snapshot=json.loads((evidence/'display-snapshot.json').read_text())
    state=json.loads((evidence/'device-test-state.json').read_text())
    assert snapshot['complete'] and snapshot['read_only'] and state['normal_rooted_a_restored']
    assert snapshot['image_sha256']==state['image_sha256']
    regs={(r['base'],r['offset']):r['value'] for r in snapshot['registers']}
    ovl=definitions['PROBE_OVL0']; addr=regs[ovl,0xf60]; pitch=regs[ovl,0x64]
    size=regs[ovl,0x58]; width=size&65535; height=size>>16
    assert (width,height)==(1080,2408) and pitch==width*4
    assert regs[ovl,0x50]==0x21ff and regs[ovl,0x2c]==2 and regs[ovl,0x5c]==0
    assert regs[ovl,0x20]==size and regs[ovl,0xc]&1
    fb_reserved=next(p for p in nodes.values() if p.get('compatible')==b'mediatek,framebuffer\0')
    fb_base,fb_size=struct.unpack('>QQ',fb_reserved['reg'])
    assert fb_base<=addr and addr+pitch*height<=fb_base+fb_size
    rows=1152; backup=base
    assert backup+pitch*rows<=pa(lo), 'Backup must not overlap the XNU segments or returned log'
    definitions.update(PROBE_FB_BASE=addr,PROBE_FB_PITCH=pitch,PROBE_FB_WIDTH=width,
        PROBE_FB_ROWS=rows,PROBE_FB_BACKUP=backup,PROBE_FB_OVL=ovl,
        PROBE_FB_ENABLE=regs[ovl,0xc],PROBE_FB_LAYERS=regs[ovl,0x2c],
        PROBE_FB_SIZE_REG=size,PROBE_FB_FORMAT=regs[ovl,0x50])
    from checkpoint_font import build as build_font
    build_font(OUT)
    if args.xnu_framebuffer:
        fb_bytes=pitch*height
        backup_start=align(full_top)+0x4000 # Keep a guard gap after the helper image.
        full_top=align(backup_start+fb_bytes)
        assert ramdisk1[0]+ramdisk1[1]<=backup_start<full_top<=base+memory_size
        definitions.update(PROBE_XNU_FB=1,PROBE_XNU_FB_HEIGHT=height,
            PROBE_XNU_FB_BYTES=fb_bytes,PROBE_XNU_FB_BACKUP=backup_start)
        # Boot_Video is six uint64_t fields at offset 40 in ARM64 boot_args.
        # Bit zero requests a physical mapping even if VM is already initialized.
        struct.pack_into('<6Q',flat,ba+40,addr|1,1,pitch,width,height,32)
        struct.pack_into('<Q',flat,ba+32,full_top)
        (OUT/'xnu-flat.bin').write_bytes(flat)
(OUT/'checkpoint_config.h').write_text('\n'.join(f'#define {key} {value:#x}ULL' for key,value in definitions.items())+'\n')
def linux(path): return '/mnt/c/'+str(path.relative_to('C:/')).replace('\\','/')
source=linux(REPO/'loader'); out=linux(OUT)
wifi_state_source=(REPO/'loader/kingkong9_wifi_state.h').read_bytes() if args.wifi_state_snapshot else None
if wifi_state_source:(OUT/'kingkong9_wifi_state.h').write_bytes(wifi_state_source)
wifi_supply_source=(REPO/'loader/kingkong9_wifi_supplies.h').read_bytes() if args.wifi_supply_cycle else None
if wifi_supply_source:(OUT/'kingkong9_wifi_supplies.h').write_bytes(wifi_supply_source)
wifi_power_source=(REPO/'loader/kingkong9_wifi_power.h').read_bytes() if args.wifi_power_cycle else None
if wifi_power_source:(OUT/'kingkong9_wifi_power.h').write_bytes(wifi_power_source)
wifi_firmware_header=(REPO/'loader/kingkong9_wifi_firmware.h').read_bytes() if args.wifi_firmware_copy else None
if wifi_firmware_header:(OUT/'kingkong9_wifi_firmware.h').write_bytes(wifi_firmware_header)
wifi_mcu_header=(REPO/'loader/kingkong9_wifi_mcu.h').read_bytes() if args.wifi_mcu_start else None
if wifi_mcu_header:(OUT/'kingkong9_wifi_mcu.h').write_bytes(wifi_mcu_header)
wifi_btif_header=(REPO/'loader/kingkong9_wifi_btif.h').read_bytes() if args.wifi_btif_query else None
if wifi_btif_header:(OUT/'kingkong9_wifi_btif.h').write_bytes(wifi_btif_header)
wifi_stp_sources={}
if args.wifi_stp_full:
    for name in ('kingkong9_wifi_stp.h','kingkong9_wifi_wmt.h','kingkong9_wifi_wmt_pio.h'):
        data=(REPO/'loader'/name).read_bytes();(OUT/name).write_bytes(data)
        wifi_stp_sources[name]=hashlib.sha256(data).hexdigest()
wifi_init_sources={}
if args.wifi_wmt_init:
    for name in ('kingkong9_wifi_init.h','kingkong9_wifi_init_commands.h'):
        data=(REPO/'loader'/name).read_bytes();(OUT/name).write_bytes(data)
        wifi_init_sources[name]=hashlib.sha256(data).hexdigest()
    plan_data=(HERE/'wifi-bringup/wmt-init-plan.json').read_bytes()
    init_plan=json.loads(plan_data);assert len(init_plan['steps'])==10
    meta=json.loads((HERE/'wifi-bringup/wmt-init-header.json').read_text())
    assert meta['plan_sha256']==hashlib.sha256(plan_data).hexdigest()
    assert meta['header_sha256']==wifi_init_sources['kingkong9_wifi_init_commands.h']
    (OUT/'wifi-wmt-init-plan.json').write_bytes(plan_data)
    wifi_init_sources['wifi-wmt-init-plan.json']=hashlib.sha256(plan_data).hexdigest()
wifi_wlan_state_header=(REPO/'loader/kingkong9_wifi_wlan_state.h').read_bytes() if args.wifi_wlan_state else None
if wifi_wlan_state_header:(OUT/'kingkong9_wifi_wlan_state.h').write_bytes(wifi_wlan_state_header)
wifi_wlan_rom_sources={}
if args.wifi_wlan_rom:
    for name in ('kingkong9_wifi_wlan_rom.h','kingkong9_wifi_wlan_protocol.h'):
        data=(REPO/'loader'/name).read_bytes();(OUT/name).write_bytes(data)
        wifi_wlan_rom_sources[name]=hashlib.sha256(data).hexdigest()
wifi_wlan_download_sources={}
wifi_capability_sources={}
wifi_listen_sources={}
if args.wifi_wlan_listen:
    for path in (REPO/'loader/kingkong9_wifi_listen.h',REPO/'kernel/overlay/bsd/dev/mtk_wifi_scan.h',REPO/'kernel/overlay/bsd/dev/mtk_wifi_rx.h'):
        data=path.read_bytes()
        (OUT/path.name).write_bytes(data)
        wifi_listen_sources[path.name]=hashlib.sha256(data).hexdigest()
if args.wifi_wlan_capability:
    for name in ('kingkong9_wifi_capability.h','kingkong9_wifi_capability_protocol.h'):
        data=(REPO/'loader'/name).read_bytes()
        (OUT/name).write_bytes(data)
        wifi_capability_sources[name]=hashlib.sha256(data).hexdigest()
if args.wifi_wlan_download:
    for name in ('kingkong9_wifi_download.h','kingkong9_wifi_download_stream.h','kingkong9_wifi_download_protocol.h'):
        data=(REPO/'loader'/name).read_bytes();(OUT/name).write_bytes(data)
        wifi_wlan_download_sources[name]=hashlib.sha256(data).hexdigest()
    for name in ('wifi-wlan-download-plan.json','wifi-wlan-download-payload.bin'):
        wifi_wlan_download_sources[name]=hashlib.sha256((OUT/name).read_bytes()).hexdigest()
gpu_pmic_source=(REPO/'loader/kingkong9_gpu_pmic.h').read_bytes() if args.gpu_pmic_snapshot else None
if gpu_pmic_source:(OUT/'kingkong9_gpu_pmic.h').write_bytes(gpu_pmic_source)
gpu_power_source=(REPO/'loader/kingkong9_gpu_power.h').read_bytes() if args.gpu_power_cycle else None
if gpu_power_source:(OUT/'kingkong9_gpu_power.h').write_bytes(gpu_power_source)
gpu_jobs_source=(REPO/'loader/kingkong9_gpu_jobs.h').read_bytes() if args.gpu_jobs or args.gpu_xnu else None
if gpu_jobs_source:(OUT/'kingkong9_gpu_jobs.h').write_bytes(gpu_jobs_source)
ufs_header='ufs_cold_readonly.h' if args.ufs_cold_read else 'ufs_readonly.h'
ufs_source=(REPO/'loader'/ufs_header).read_bytes() if (args.ufs_gpt_read or args.ufs_cold_read) else None
if ufs_source is not None:(OUT/ufs_header).write_bytes(ufs_source)
script=f'''#!/bin/bash
set -euo pipefail
clang --target=aarch64-linux-gnu -c '{source}/xnu_probe_start.S' -o '{out}/start.o'
clang --target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -fno-stack-protector -mgeneral-regs-only -mstrict-align -Os -Wall -Wextra -Werror -I'{out}' -c '{source}/xnu_probe.c' -o '{out}/probe.o'
ld.lld --defsym=KERNEL_LOAD={loader_base:#x} --defsym=TEXT_OFFSET=0 -T '{source}/link.ld' '{out}/start.o' '{out}/probe.o' -o '{out}/probe.elf'
ld.lld --defsym=KERNEL_LOAD={loader_base:#x} --defsym=TEXT_OFFSET=0 -T '{source}/link.ld' --oformat=binary '{out}/start.o' '{out}/probe.o' -o '{out}/probe.bin'
clang --target=aarch64-linux-gnu -c '{source}/entry_probe_chain.S' -o '{out}/chain.o'
ld.lld --image-base=0 -Ttext=0 --oformat=binary -e _start '{out}/chain.o' -o '{out}/chain.bin'
nm -n '{out}/probe.elf' > '{out}/loader-symbols.txt'
'''
(OUT/'compile.sh').write_text(script,newline='\n')
subprocess.run(['wsl.exe','-d','Ubuntu','--','bash',linux(OUT/'compile.sh')],check=True,timeout=180)
if ufs_source is not None:assert (REPO/'loader'/ufs_header).read_bytes()==ufs_source
if args.ufs_cold_read:
    syms={line.split()[-1]:int(line.split()[0],16) for line in (OUT/'loader-symbols.txt').read_text().splitlines() if len(line.split())==3}
    assert syms['__loader_end']<=definitions['PROBE_UFS_AREA']-4096,'Cold DMA overlaps loader/stack or guard'
chain=(OUT/'chain.bin').read_bytes(); assert len(chain)<=64
payload=chain+bytes(64-len(chain))+flat
(OUT/'payload.bin').write_bytes(payload)
stock=HERE/'root-preparation/kingkong9-v33-magisk-boot.img'
subprocess.run([sys.executable,str(REPO/'loader/chainboot.py'),str(stock),str(OUT/'probe.bin'),
               str(OUT/'boot-a-checkpoint.img'),str(OUT/'payload.bin'),'--partition-size',str(64<<20),'--allow-unsigned'],check=True)
if carrier:
    path=OUT/'boot-a-checkpoint.img';packed=path.read_bytes()
    assert len(packed)<48<<20
    path.write_bytes(packed+bytes((48<<20)-len(packed))+carrier)
if args.avb_footer:
    avb=HERE/'root-preparation/avbtool.py'
    subprocess.run([sys.executable,str(avb),'add_hash_footer','--image',str(OUT/'boot-a-checkpoint.img'),
                    '--partition_size',str(64<<20),'--partition_name','boot','--algorithm','NONE',
                    '--hash_algorithm','sha256','--salt','00'*32,
                    '--prop','com.android.build.boot.os_version:12',
                    '--prop','com.android.build.boot.security_patch:2024-04-05'],check=True)
    # avbtool resolves a descriptor named "boot" to the sibling boot.img.
    shutil.copyfile(OUT/'boot-a-checkpoint.img',OUT/'boot.img')
    verified=subprocess.run([sys.executable,str(avb),'verify_image','--image',str(OUT/'boot.img')],capture_output=True,check=True)
    (OUT/'avb-verification.txt').write_bytes(verified.stdout+verified.stderr)
image=(OUT/'boot-a-checkpoint.img').read_bytes(); new=bootparse(image); old=bootparse(stock.read_bytes())
if carrier:assert image[48<<20:(48<<20)+len(carrier)]==carrier
if args.avb_footer:
    assert len(image)==64<<20 and image[-64:-60]==b'AVBf'
    original_size,metadata_offset,metadata_size=struct.unpack_from('>QQQ',image,len(image)-64+12)
    assert image[metadata_offset:metadata_offset+4]==b'AVB0' and original_size<=metadata_offset
assert new['ramdisk']==old['ramdisk']
blob=gzip.decompress(new['kernel']); android=gzip.decompress(old['kernel'])
span=struct.unpack_from('<Q',blob,16)[0]; original_len,payload_offset=struct.unpack_from('<QQ',blob,40)
assert original_len==len(android) and blob[0x40000:0x40000+original_len]==android
assert blob[payload_offset:]==payload and len(blob)<=span
assert any(a<=loader_base and loader_base+span<=b for a,b in system_ram)
for a,n,label in reservations:
    # Linux reports its own in-image rodata reservation separately from code/data.
    # It is already occupied by the verified stock Image being chain-loaded.
    if label=='iomem reserved' and loader_base<=a and a+n<=loader_base+len(android):
        continue
    assert disjoint(loader_base,span,a,n),(label,hex(a),hex(n))
assert disjoint(loader_base,span,base,memory_size)
assert disjoint(loader_base,span,initrd_a,initrd_b-initrd_a)
(OUT/'uncompressed.bin').write_bytes(blob)
report={'checkpoint':args.checkpoint,'image_sha256':hashlib.sha256(image).hexdigest(),'image_bytes':len(image),
        'xnu_sha256':hashlib.sha256(k).hexdigest(),'kernel_symbols':symbols,'config':definitions,
        'loader_base':loader_base,'loaded_reservation_bytes':span,'payload_offset':payload_offset,
        'flat_segments':segments,'ramdisk_preserved':True,'android_kernel_preserved':True,
        'memory_ranges_checked':True,'xnu_memory_source':'Live DT reservations and /proc/iomem System RAM',
        'ufs_apfs_root':bool(carrier or full_plan),'ufs_system_root':bool(full_plan),
        'full_system_layout':full_plan,'required_super_sha256':bundle['required_metadata_sha256'] if full_plan else
            'c66d579bbaa8b0545bb8dc75a80983c042063603fa0bb32c1b3491adda50ad0e' if args.gpu_power_snapshot or args.wifi_state_snapshot or args.wifi_supply_cycle else None,
        'carrier_offset':48<<20 if carrier else None,
        'carrier_sha256':hashlib.sha256(carrier).hexdigest() if carrier else checksums['root.apfs']['sha256'] if full_plan else None,
        'ios_userspace_included':False,'ios_userspace_on_external_storage':bool(full_plan),'darwin_test_ramdisk':({'physical_address':ramdisk[0],'reserved_bytes':ramdisk[1],
            'program_bytes':len(test_root),'sha256':hashlib.sha256(test_root).hexdigest()} if test_root else None),
        'device_boot_tested':False,'gic_read_only_snapshot':args.gic_snapshot,
        'gic_initialization_and_restore_test':args.checkpoint>=21,
        'display_register_snapshot_only':args.display_snapshot,
        'gpu_power_register_snapshot_only':args.gpu_power_snapshot and not args.gpu_power_cycle,
        'gpu_pmic_read_only_snapshot':args.gpu_pmic_snapshot and not args.gpu_power_cycle,
        'wifi_state_read_only_snapshot':args.wifi_state_snapshot,
        'wifi_supply_cycle':args.wifi_supply_cycle,
        'wifi_power_cycle':args.wifi_power_cycle,
        'wifi_firmware_copy':args.wifi_firmware_copy,
        'wifi_mcu_start':args.wifi_mcu_start,
        'wifi_btif_query':args.wifi_btif_query,
        'wifi_stp_full':args.wifi_stp_full,
        'wifi_wmt_init':args.wifi_wmt_init,
        'wifi_wmt_init_capture':args.wifi_wmt_init,
        'wifi_wmt_extended':args.wifi_wmt_extended,
        'wifi_wlan_state':args.wifi_wlan_state,
        'wifi_wlan_rom':args.wifi_wlan_rom,
        'wifi_wlan_rom_sources':wifi_wlan_rom_sources,
        'wifi_wlan_download':args.wifi_wlan_download,
        'wifi_wlan_download_sources':wifi_wlan_download_sources,
        'wifi_wlan_capability':args.wifi_wlan_capability,
        'wifi_wlan_listen':args.wifi_wlan_listen,
        'wifi_listen_sources':wifi_listen_sources,
        'wifi_capability_sources':wifi_capability_sources,
        'wifi_wlan_state_source_sha256':hashlib.sha256(wifi_wlan_state_header).hexdigest() if wifi_wlan_state_header else None,
        'wifi_wmt_init_sources':wifi_init_sources,
        'wifi_stp_sources':wifi_stp_sources,
        'wifi_btif_idle_clock_supported':args.wifi_btif_query,
        'wifi_btif_source_sha256':hashlib.sha256(wifi_btif_header).hexdigest() if wifi_btif_header else None,
        'wifi_mcu_source_sha256':hashlib.sha256(wifi_mcu_header).hexdigest() if wifi_mcu_header else None,
        'wifi_firmware_plan_sha256':hashlib.sha256((OUT/'wifi-firmware-plan.json').read_bytes()).hexdigest() if wifi_firmware_plan else None,
        'wifi_firmware_source_sha256':hashlib.sha256(wifi_firmware_header).hexdigest() if wifi_firmware_header else None,
        'wifi_power_source_sha256':hashlib.sha256(wifi_power_source).hexdigest() if wifi_power_source else None,
        'wifi_supply_source_sha256':hashlib.sha256(wifi_supply_source).hexdigest() if wifi_supply_source else None,
        'wifi_state_source_sha256':hashlib.sha256(wifi_state_source).hexdigest() if wifi_state_source else None,
        'gpu_power_cycle':args.gpu_power_cycle,
        'gpu_jobs':args.gpu_jobs,
        'gpu_xnu':args.gpu_xnu,
        'gpu_render_requested':args.gpu_render,
        'gpu_jobs_source_sha256':hashlib.sha256(gpu_jobs_source).hexdigest() if gpu_jobs_source else None,
        'gpu_power_source_sha256':hashlib.sha256(gpu_power_source).hexdigest() if gpu_power_source else None,
        'gpu_pmic_source_sha256':hashlib.sha256(gpu_pmic_source).hexdigest() if gpu_pmic_source else None,
        'ufs_register_snapshot_only':args.ufs_snapshot and not (args.ufs_gpt_read or args.ufs_cold_read),
        'ufs_single_gpt_read':args.ufs_gpt_read,
        'ufs_cold_gpt_read':args.ufs_cold_read,
        'ufs_driver_header':ufs_header if ufs_source is not None else None,
        'ufs_driver_source_sha256':hashlib.sha256(ufs_source).hexdigest() if ufs_source is not None else None,
        'ufs_uic_error_diagnostic':args.ufs_uic_diagnostic,
        'temporary_framebuffer_console':args.framebuffer_console,'xnu_framebuffer':args.xnu_framebuffer,
        'timed_runtime_seconds':args.run_seconds if args.checkpoint==54 else None,
        'native_buttons_mode':args.native_keys,
        'native_ft_id_probe':bool(ft_mode),'native_ft_touch':args.native_ft_touch,
        'native_ft_reset_release':bool(ft_mode),
        'native_ft_calibration':args.native_ft_calibration,
        'software_display_budget':{'target_hz':30,'threads':1,'bilinear_filter':False,'panel_register_changes':False} if args.software_display_budget else None,
        'full_partition_image_with_consistent_unsigned_avb':args.avb_footer}
(OUT/'build-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({key:value for key,value in report.items() if key not in ('flat_segments','kernel_symbols','config')},indent=2))
