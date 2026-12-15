"""Run one validated checkpoint on boot_a, then restore normal rooted Android.
Never writes boot_b, shared super, vendor_boot, vbmeta, GPT or user data.
Stops for manual recovery if no Android/fastboot transport returns.
"""
import os,argparse,hashlib,json,subprocess,time,re
from pathlib import Path
ap=argparse.ArgumentParser(); ap.add_argument('--checkpoint',type=int,required=True); ap.add_argument('--restore-only',action='store_true')
ap.add_argument('--verify-only',action='store_true',help='Verify a completed restoration without flashing or rebooting')
ap.add_argument('--variant',choices=('plain','avb'),default='plain'); ap.add_argument('--revision',default='')
ap.add_argument('--trial',help='Save a repeat of the exact checked image in a separate evidence directory')
ap.add_argument('--collect-return',action='store_true',help='Collect a previously flashed run after USB reconnect, then restore normal A')
args=ap.parse_args()
assert sum((args.restore_only,args.verify_only,args.collect_return))<=1
assert re.fullmatch(r'[a-z0-9-]*',args.revision)
ROOT=Path(__file__).resolve().parent.parent; HERE=ROOT/'kingkong9-assessment'
OUT=HERE/f'xnu-bringup/checkpoint-{args.checkpoint}{"-avb" if args.variant=="avb" else ""}{"-"+args.revision if args.revision else ""}'
ARTIFACTS=OUT
if args.trial:
    assert re.fullmatch(r'[a-z0-9-]+',args.trial)
    OUT=ARTIFACTS/'hardware-trials'/args.trial
    if not (args.restore_only or args.verify_only or args.collect_return):
        prior=json.loads((ARTIFACTS/'device-test-state.json').read_text())
        assert all(prior.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
        OUT.mkdir(parents=True,exist_ok=False)
        (OUT/'build-verification.json').write_bytes((ARTIFACTS/'build-verification.json').read_bytes())
    else:assert OUT.is_dir()
ADB=ROOT/'.tools/platform-tools/adb.exe'; FB=ROOT/'.tools/platform-tools/fastboot.exe'; SERIAL=os.environ['HAKIOS_SERIAL']
KNOWN_A='457d49733df628a5282e2b5c33d67f229972469fb2eb8c7b50b56f0dac6dea6d'
KNOWN_B='a0ec206b071258e35348ccd044de4a45dedb1c596aaf5807b5adfb2243ee2e2f'
stock=HERE/'root-preparation/kingkong9-v33-magisk-boot.img'
assert hashlib.sha256(stock.read_bytes()).hexdigest()==KNOWN_A
expected_super=(HERE/'dual-slot/super-prefix-proposed.bin').read_bytes()
initial_build=json.loads((ARTIFACTS/'build-verification.json').read_text())
if initial_build.get('ufs_system_root') or initial_build.get('gpu_power_register_snapshot_only') or initial_build.get('gpu_power_cycle') or initial_build.get('wifi_state_read_only_snapshot') or initial_build.get('wifi_supply_cycle'):
    install=HERE/'storage-loader/install-plan'
    journal=json.loads((install/'device-journal.json').read_text())
    slots=json.loads((install/'android-boot-tests.json').read_text())
    assert journal['phase']=='installed-android-verified' and journal['bundle_verified_on_device']
    assert slots['phase']=='verified' and slots['boot_b_verified'] and slots['normal_rooted_a']
    assert journal['plan_sha256']==hashlib.sha256((install/'plan.json').read_bytes()).hexdigest()==slots['plan_sha256']
    expected_super=(HERE/'storage-loader/metadata-proposal/super-prefix-proposed.bin').read_bytes()
    assert hashlib.sha256(expected_super).hexdigest()==initial_build['required_super_sha256']
def adb(*command,timeout=90):
    return subprocess.run([str(ADB),'-s',SERIAL,*command],capture_output=True,timeout=timeout)
def root(cmd): return adb('exec-out','su','-c',cmd).stdout
def fastboot(*command):
    r=subprocess.run([str(FB),'-s',SERIAL,*command],capture_output=True,timeout=90)
    output=r.stdout+r.stderr
    with (OUT/'flash-transcript.txt').open('ab') as f: f.write(('fastboot '+' '.join(command)+'\n').encode()+output+b'\n')
    if r.returncode and command==('reboot',) and any(message in output for message in (b'usb_read failed',b'Device sent unknown status code')):
        print('Reboot USB acknowledgement uncertain; Android return must still be verified over ADB.',flush=True)
    else:
        assert r.returncode==0,output.decode(errors='replace')
    return output
def wait_android(seconds):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if adb('get-state',timeout=10).stdout.strip()==b'device':
            props=adb('shell','getprop ro.boot.slot_suffix; getprop sys.boot_completed; getprop ro.boot.veritymode',timeout=15).stdout.decode().splitlines()
            if len(props)>=3 and props[1]=='1': return props
        time.sleep(5)
    return None
def bootloader():
    r=adb('get-state',timeout=10)
    if r.stdout.strip()==b'device': adb('reboot','bootloader')
    output=fastboot('getvar','product')
    assert b'k6789v1_64' in output,output
def verify_normal():
    props=wait_android(180); assert props and props[0]=='_a',props
    assert b'uid=0(root)' in root('id')
    assert root('sha256sum /dev/block/by-name/boot_a').decode().split()[0]==KNOWN_A
    assert root('sha256sum /dev/block/by-name/boot_b').decode().split()[0]==KNOWN_B
    assert root('dd if=/dev/block/by-name/super bs=4096 count=256 2>/dev/null')==expected_super
    return props
state={}
if not (args.restore_only or args.verify_only):
    build=json.loads((ARTIFACTS/'build-verification.json').read_text())
    assert build.get('full_partition_image_with_consistent_unsigned_avb'), 'Refusing short images with potentially stale partition-tail metadata'
    emulator=json.loads((ARTIFACTS/'emulator-tests.json').read_text())
    assert emulator['image_sha256']==build['image_sha256'] and all(t['passed'] for t in emulator['tests'])
    if build.get('wifi_supply_cycle'):
        assert args.checkpoint==20 and len(emulator['tests'])>=18
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_supplies.h').read_bytes()).hexdigest()==build['wifi_supply_source_sha256']
        assert all(t['wifi_supply_fixture'] and t['wifi_supply_restored'] and t['wifi_radio_domain_clock_access_permitted']==bool(build.get('wifi_power_cycle')) for t in emulator['tests'])
        required={'wifi-supply-'+s for s in ('foreign-busy','uninitialized','wrong-chip','domain-on','rails-on','read-timeout','rail-status-off',*('drop-'+str(i) for i in range(1,8)))}
        assert required <= {t['case'] for t in emulator['tests']}
    if build.get('wifi_power_cycle'):
        assert len(emulator['tests'])>=29
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_power.h').read_bytes()).hexdigest()==build['wifi_power_source_sha256']
        assert all(t['wifi_power_fixture'] and t['wifi_power_restored'] and t['wifi_radio_writes_permitted']==bool(build.get('wifi_mcu_start')) for t in emulator['tests'])
        required={'wifi-power-'+s for s in ('xo-drop','pinmux-drop','reset-drop','clock-drop','primary-timeout','secondary-timeout','wrong-id',*('release-'+str(i) for i in range(4)))}
        assert required <= {t['case'] for t in emulator['tests']}
    if build.get('wifi_firmware_copy'):
        assert len(emulator['tests'])>=31
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_firmware.h').read_bytes()).hexdigest()==build['wifi_firmware_source_sha256']
        assert hashlib.sha256((ARTIFACTS/'wifi-firmware-plan.json').read_bytes()).hexdigest()==build['wifi_firmware_plan_sha256']
        assert {'wifi-firmware-bad-source','wifi-firmware-bad-readback'} <= {t['case'] for t in emulator['tests']}
        assert all(t['wifi_firmware_fixture'] and t['wifi_emi_restored'] and t['wifi_mcu_reset_held_during_copy'] for t in emulator['tests'])
    if build.get('wifi_mcu_start'):
        assert len(emulator['tests'])>=36
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_mcu.h').read_bytes()).hexdigest()==build['wifi_mcu_source_sha256']
        assert all(t['wifi_mcu_fixture'] and t['wifi_mcu_reset_before_restore'] and t['wifi_pdma_writes_permitted']==bool(build.get('wifi_wlan_rom')) for t in emulator['tests'])
        assert {'wifi-mcu-'+s for s in ('vcn28-off','stale-ready','config-drop','release-drop','idle-timeout')} <= {t['case'] for t in emulator['tests']}
    if build.get('wifi_btif_query'):
        assert len(emulator['tests'])>=43
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_btif.h').read_bytes()).hexdigest()==build['wifi_btif_source_sha256']
        assert all(t.get('wifi_btif_fixture') and (t.get('wifi_wlan_download_fixture') if build.get('wifi_wlan_download') else t.get('wifi_wlan_rom_query_only') if build.get('wifi_wlan_rom') else t.get('wifi_wlan_ownership_only') if build.get('wifi_wlan_state') else t.get('wifi_wmt_init_only') if build.get('wifi_wmt_init') else t.get('wifi_stp_negotiation_only') if build.get('wifi_stp_full') else t.get('wifi_btif_query_only')) and t['wifi_pdma_writes_permitted']==bool(build.get('wifi_wlan_rom')) for t in emulator['tests'])
        assert {'wifi-btif-'+s for s in ('clock-drop','config-drop','tx-busy','no-rx','oversize','dma-on')} <= {t['case'] for t in emulator['tests']}
        if build.get('wifi_btif_idle_clock_supported'):
            assert len(emulator['tests'])>=45
            assert {'wifi-btif-clock-on-idle','wifi-btif-irq-owned'} <= {t['case'] for t in emulator['tests']}
        if build.get('wifi_stp_full'):
            assert len(emulator['tests'])>=51
            assert {'wifi-btif-full-'+s for s in ('set-timeout','query-timeout','bad-crc','bad-header','query-tx-busy','ack-tx-busy')} <= {t['case'] for t in emulator['tests']}
            assert set(build['wifi_stp_sources'])=={'kingkong9_wifi_stp.h','kingkong9_wifi_wmt.h','kingkong9_wifi_wmt_pio.h'}
            for name,digest in build['wifi_stp_sources'].items():
                assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
        if build.get('wifi_wmt_init'):
            assert len(emulator['tests'])>=55
            assert {'wifi-btif-init-'+s for s in ('first-reject','adie-reject','calibration-timeout','late-crc')} <= {t['case'] for t in emulator['tests']}
            assert set(build['wifi_wmt_init_sources'])=={'kingkong9_wifi_init.h','kingkong9_wifi_init_commands.h','wifi-wmt-init-plan.json'}
            for name,digest in build['wifi_wmt_init_sources'].items():
                assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
            assert all(t.get('wifi_radio_calibration_permitted') for t in emulator['tests'])
            if build.get('wifi_wmt_init_capture'):
                assert len(emulator['tests'])>=56 and 'wifi-btif-init-oversize' in {t['case'] for t in emulator['tests']}
            if build.get('wifi_wmt_extended'):
                assert len(emulator['tests'])>=60
                assert {'wifi-btif-init-calibration-'+s for s in ('length','reject','crc','overflow')} <= {t['case'] for t in emulator['tests']}
                assert all(t.get('wifi_calibration_extended_checked') for t in emulator['tests'])
        if build.get('wifi_wlan_state'):
            assert len(emulator['tests'])>=60
            assert {'wifi-wlan-'+s for s in ('invalid','timeout','dma-busy','foreign-ring','already-owned')} <= {t['case'] for t in emulator['tests']}
            assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_wlan_state.h').read_bytes()).hexdigest()==build['wifi_wlan_state_source_sha256']
            if build.get('wifi_wlan_rom'):
                assert len(emulator['tests'])>=78
                required={'wifi-wlan-rom-'+s for s in ('own-timeout','foreign-ring','protect-timeout','register-drop','tx-timeout','rx-timeout','reply-address','short-rx','wrong-version','cleanup-busy','cleanup-reset','backup-corrupt','high-address')}
                assert required<={t['case'] for t in emulator['tests']}
                assert all((t.get('wifi_wlan_download_fixture') if build.get('wifi_wlan_download') else t.get('wifi_wlan_rom_query_only')) and t.get('wifi_wlan_reserved_ram_restored') and t['wifi_pdma_writes_permitted'] and (t.get('wifi_wlan_ownership_restored') or t['case']=='wifi-wlan-rom-cleanup-busy') for t in emulator['tests'])
                assert set(build['wifi_wlan_rom_sources'])=={'kingkong9_wifi_wlan_rom.h','kingkong9_wifi_wlan_protocol.h'}
                for name,digest in build['wifi_wlan_rom_sources'].items():
                    assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
                if build.get('wifi_wlan_download'):
                    assert len(emulator['tests'])>=88
                    assert all(t.get('wifi_emi_poweroff_restore_checked') for t in emulator['tests'])
                    assert {'wifi-wlan-download-'+s for s in ('source-hash','config-reject','tx-timeout','rx-timeout','bad-seq','emi-readback','start-reject','ready-timeout','already-ready','short-rx')}<={t['case'] for t in emulator['tests']}
                    assert set(build['wifi_wlan_download_sources'])=={'kingkong9_wifi_download.h','kingkong9_wifi_download_stream.h','kingkong9_wifi_download_protocol.h','wifi-wlan-download-plan.json','wifi-wlan-download-payload.bin'}
                    for name,digest in build['wifi_wlan_download_sources'].items():
                        assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
                    if build.get('wifi_wlan_capability'):
                        from parse_wifi_wlan_download import parse as parse_ready
                        prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-download-v2'
                        evidence=json.loads((prior/'device-test-state.json').read_text())
                        assert all(evidence.get(k) for k in ('wifi_wlan_firmware_ready_verified','wifi_wlan_reserved_ram_restored',
                            'wifi_firmware_copy_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                        assert parse_ready((prior/'device-console-ramoops.txt').read_bytes())['complete']
                        assert set(build['wifi_capability_sources'])=={'kingkong9_wifi_capability.h','kingkong9_wifi_capability_protocol.h'}
                        for name,digest in build['wifi_capability_sources'].items():
                            assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
                        required={'wifi-cap-'+s for s in ('foreign','pause','scheduler','tx','rx','async','stale','bad-tlv','bad-ring')}
                        assert required<={t['case'] for t in emulator['tests']}
                        assert all(t.get('wifi_capability_fixture') for t in emulator['tests'])
                        if build.get('wifi_wlan_listen'):
                            from parse_wifi_wlan_capability import parse as parse_capability
                            prior=HERE/'xnu-bringup/checkpoint-20-avb-wifi-capability-v1'
                            evidence=json.loads((prior/'device-test-state.json').read_text())
                            assert all(evidence.get(k) for k in ('wifi_capability_verified','wifi_wlan_reserved_ram_restored',
                                'wifi_firmware_copy_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
                            assert parse_capability((prior/'device-console-ramoops.txt').read_bytes())['complete']
                            assert set(build['wifi_listen_sources'])=={'kingkong9_wifi_listen.h','mtk_wifi_scan.h','mtk_wifi_rx.h'}
                            for name,digest in build['wifi_listen_sources'].items():
                                assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==digest
                            required={'wifi-listen-'+s for s in ('foreign','irq','mask-drop','ring','basic','activate','request','oversize','deactivate','quiet','stale')}
                            assert required<={t['case'] for t in emulator['tests']} and len(emulator['tests'])>=108
                            assert all(t.get('wifi_listen_fixture') for t in emulator['tests'])
            else:
                assert all(t.get('wifi_wlan_ownership_only') and t.get('wifi_wlan_ownership_restored') and not t['wifi_pdma_writes_permitted'] for t in emulator['tests'])
    if build.get('wifi_state_read_only_snapshot'):
        assert args.checkpoint==20 and len(emulator['tests'])>=9
        assert hashlib.sha256((ARTIFACTS/'kingkong9_wifi_state.h').read_bytes()).hexdigest()==build['wifi_state_source_sha256']
        assert {'wifi-state-foreign-busy','wifi-state-uninitialized','wifi-state-invalid','wifi-state-wrong-chip','wifi-state-timeout'} <= {t['case'] for t in emulator['tests']}
        assert all(t['wifi_state_read_only_fixture'] and not t['wifi_power_or_pmic_writes_permitted'] for t in emulator['tests'])
    if build.get('gpu_power_register_snapshot_only'):
        assert args.checkpoint==20 and len(emulator['tests'])>=4
        assert all(t.get('gpu_power_read_only_fixture') for t in emulator['tests'])
        assert any(t['case']=='real-xnu-el1-return' and len(t['gpu_power_register_reads'])==16 for t in emulator['tests'])
    if build.get('gpu_pmic_read_only_snapshot'):
        assert hashlib.sha256((ARTIFACTS/'kingkong9_gpu_pmic.h').read_bytes()).hexdigest()==build['gpu_pmic_source_sha256']
        assert {'gpu-pmic-foreign-busy','gpu-pmic-uninitialized','gpu-pmic-invalid','gpu-pmic-timeout'} <= {t['case'] for t in emulator['tests']}
        assert all(not t['gpu_pmic_writes_permitted'] for t in emulator['tests'])
    if build.get('gpu_power_cycle'):
        for name,key in (('kingkong9_gpu_pmic.h','gpu_pmic_source_sha256'),('kingkong9_gpu_power.h','gpu_power_source_sha256')):
            assert hashlib.sha256((ARTIFACTS/name).read_bytes()).hexdigest()==build[key]
        assert len(emulator['tests'])>=(17 if args.checkpoint==20 else 9) and all(t['gpu_power_configuration_restored'] and not t['gpu_pmic_writes_permitted'] for t in emulator['tests'])
    if build.get('gpu_xnu'):
        assert hashlib.sha256((ARTIFACTS/'kingkong9_gpu_jobs.h').read_bytes()).hexdigest()==build['gpu_jobs_source_sha256']
        assert all(t['gpu_xnu_handoff_fixture'] and t['gpu_dma_stopped_before_android'] for t in emulator['tests'])
        if args.checkpoint==54:
            proof=HERE/'xnu-bringup/checkpoint-20-avb-gpu-handoff-v1'
            handoff=json.loads((proof/'device-test-state.json').read_text())
            assert all(handoff.get(k) for k in ('gpu_power_cycle_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
            assert handoff['image_sha256']==json.loads((proof/'build-verification.json').read_text())['image_sha256']
    if build.get('gpu_jobs'):
        assert hashlib.sha256((ARTIFACTS/'kingkong9_gpu_jobs.h').read_bytes()).hexdigest()==build['gpu_jobs_source_sha256']
        assert len(emulator['tests'])>=24 and all(t['gpu_fixed_jobs_fixture'] and t['gpu_dma_stopped_before_android'] for t in emulator['tests'])
    if build.get('native_ft_touch') and not args.collect_return:
        verified_ft=[]
        for evidence in (HERE/'xnu-bringup').glob('checkpoint-54-avb-*/touch-result.json'):
            touch=json.loads(evidence.read_text())
            if not all(touch.get(k) for k in ('native_id_read_passed','native_pin_state_restored',
                    'normal_rooted_a_restored','boot_b_hash_verified','shared_super_metadata_verified')):continue
            evidence_build=json.loads((evidence.parent/'build-verification.json').read_text())
            if (touch['image_sha256']==evidence_build['image_sha256'] and
                touch['log_sha256']==hashlib.sha256((evidence.parent/'device-console-ramoops.txt').read_bytes()).hexdigest()):
                verified_ft.append(evidence)
        assert verified_ft,'Native touch delivery requires a recovered hardware ID read with verified pin restoration'
    if build.get('ufs_single_gpt_read'):
        suites=[json.loads(p.read_text()) for p in (HERE/'storage-loader').glob('native-read-tests*/results.json')]
        source_hash=build.get('ufs_driver_source_sha256')
        if source_hash:assert hashlib.sha256((ARTIFACTS/'ufs_readonly.h').read_bytes()).hexdigest()==source_hash
        assert any(s['image_sha256']==build['image_sha256'] and len(s['tests'])>=(28 if source_hash else 21) and
                   (not source_hash or s.get('ufs_driver_source_sha256')==source_hash) and
                   all(t['passed'] and t['storage_write_commands']==0 for t in s['tests']) for s in suites)
    if build.get('ufs_cold_gpt_read'):
        source_hash=build['ufs_driver_source_sha256']
        assert hashlib.sha256((ARTIFACTS/'ufs_cold_readonly.h').read_bytes()).hexdigest()==source_hash
        suite=json.loads((HERE/'storage-loader'/('cold-read-tests-'+(str(args.checkpoint)+'-' if args.revision.startswith('ufs-system') else '')+args.revision)/'results.json').read_text())
        assert suite['image_sha256']==build['image_sha256'] and suite['ufs_driver_source_sha256']==source_hash
        required=38 if build['config'].get('PROBE_UFS_RESET_ATTENTION_RETRY') else 32 if build['config'].get('PROBE_UFS_INIT_HANDSHAKE') else 27 if 'PROBE_UFS_RESET_SMC' in build['config'] else 21
        if build.get('ufs_apfs_root'):required=43
        if build['config'].get('PROBE_UFS_HS_G1'):required=53
        if build.get('ufs_system_root'):
            required=58
            bounds=json.loads((ARTIFACTS/'full-system-boundary-tests.json').read_text())
            assert bounds['image_sha256']==build['image_sha256'] and bounds['actual_full_configuration'] and all(t['passed'] for t in bounds['tests'])
        assert len(suite['tests'])>=required and all(t['passed'] and t['storage_write_commands']==0 for t in suite['tests'])
    if build.get('ufs_apfs_root'):
        assert len(emulator['tests'])>=7
        assert root('dd if=/dev/block/sdc bs=4096 count=8 2>/dev/null')==(HERE/'storage-loader/android-sdc-gpt-prefix.bin').read_bytes()
        assert any(t['case']=='corrupt-apfs-load-declines-xnu' and not t['real_xnu_entered'] for t in emulator['tests'])
        if build['config'].get('PROBE_UFS_HS_G1'):
            assert any(t['case']=='failed-hs-change-declines-xnu' and not t['real_xnu_entered'] for t in emulator['tests'])
        if build.get('ufs_system_root'):
            assert len(emulator['tests'])>=9
            assert any(t['case']=='corrupt-system-load-declines-xnu' and not t['real_xnu_entered'] for t in emulator['tests'])
    image=ARTIFACTS/'boot-a-checkpoint.img'
    assert hashlib.sha256(image.read_bytes()).hexdigest()==build['image_sha256']
    if args.collect_return:
        state=json.loads((OUT/'device-test-state.json').read_text())
        assert state['candidate_flashed'] and state['image_sha256']==build['image_sha256']
        state['usb_reconnected_for_log_collection']=True
    else:
        state['before']=verify_normal()
        battery=root('dumpsys battery').decode()
        level=int(next(l.split(':')[1] for l in battery.splitlines() if l.strip().startswith('level:')))
        assert level>=50
        assert b'Update state: none' in root('snapshotctl dump')
        state.update(checkpoint=args.checkpoint,battery=level,image_sha256=build['image_sha256'])
        (OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
        bootloader()
        fastboot('flash','boot_a',str(image))
        state['candidate_flashed']=True
        (OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
        fastboot('set_active','a'); fastboot('reboot')
        print('Checkpoint image flashed to A; awaiting Android return.',flush=True)
    props=wait_android(max(300,build.get('timed_runtime_seconds',5)+240) if build.get('ufs_system_root') else 180)
    if props is None:
        state['manual_recovery_required']=True
        (OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
        raise SystemExit('No Android return within the test deadline. Enter physical Fastboot; run --restore-only.')
    state['after_probe']=props
    # These explicitly named system logs may be readable by shell on stock B.
    (OUT/'after-probe-pl-lk.txt').write_bytes(adb('shell','cat /proc/pl_lk').stdout)
    (OUT/'after-probe-pstore-shell.txt').write_bytes(adb('shell','cat /sys/fs/pstore/console-ramoops-0').stdout)
    if build.get('ufs_single_gpt_read') or build.get('ufs_cold_gpt_read'):
        from parse_ufs_evidence import parse
        state.update(parse((OUT/'after-probe-pstore-shell.txt').read_bytes(),build))
        state['fallback_b_booted']=props[0]=='_b' and props[1]=='1'
    if props[0]=='_a' and b'uid=0(root)' in root('id'):
        log=root('cat /sys/fs/pstore/console-ramoops-0')
        (OUT/'device-console-ramoops.txt').write_bytes(log)
        (OUT/'device-dmesg.txt').write_bytes(root('dmesg'))
        expected=f'XNU returned: reason=0x0000000000000002 code=0x{args.checkpoint:016x}'.encode()
        if args.checkpoint==54:expected=b'XNU returned: reason=0x0000000000000000 code=0x0000000000000000'
        state['requested_xnu_checkpoint_seen']=expected in log
        if args.checkpoint==54:
            state['timed_return_banner_seen']=b'--- loader_return_after expired ---' in log
            state['helper_init_started']=b'=== init: process 1, started as /hakios/sbin/init ===' in log
            state['userspace_successful_checks']=[v.decode(errors='replace') for v in re.findall(rb'\[ ok \] ([^\r\n]+)',log)]
            state['userspace_failed_checks']=[v.decode(errors='replace') for v in re.findall(rb'\[FAIL\] ([^\r\n]+)',log)]
        if build.get('xnu_framebuffer'):
            state['xnu_framebuffer_backup_seen']=b'Full framebuffer backed up for XNU' in log
            state['xnu_framebuffer_restored']=b'Full framebuffer restored and verified' in log
            state['xnu_framebuffer_pixels_changed']=b'XNU framebuffer pixels changed' in log
            state['xnu_framebuffer_service_started']=b'MiniIOMobileFramebuffer: display ' in log
        if (build.get('timed_runtime_seconds') or 5)>20:
            watchdog=re.findall(rb'KINGKONG9 watchdog: reloads=(\d+) mode=(0x[0-9a-f]+) length=(0x[0-9a-f]+) preserved=1',log)
            state['kernel_watchdog_samples']=[{'reloads':int(n),'mode':int(m,16),'length':int(t,16)} for n,m,t in watchdog]
            state['kernel_watchdog_periodic_reload_seen']=bool(watchdog and max(int(v[0]) for v in watchdog)>=2)
        if build.get('ufs_single_gpt_read'):
            native=re.search(rb'UFS native GPT read: status=(0x[0-9a-f]+) restored=(0x[0-9a-f]+) commands=(0x[0-9a-f]+) hash=(0x[0-9a-f]+)',log)
            values=[int(x,16) for x in native.groups()] if native else None
            state['ufs_native_read_result']=values
            state['ufs_gpt_read_verified']=bool(values and values[:3]==[0,1,1] and values[3]==build['config']['PROBE_UFS_GPT_HASH'])
            state['ufs_controller_restored']=bool(values and values[1]==1)
            startup=re.search(rb'UFS startup: initial_is=(0x[0-9a-f]+) reports_consumed=(0x[0-9a-f]+) status_cleared=(0x[0-9a-f]+)((?: 0x[0-9a-f]+){5})',log)
            if startup:
                state['ufs_startup']={'initial_is':int(startup[1],16),
                    'error_reports_consumed':bool(int(startup[2],16)),
                    'startup_status_cleared':bool(int(startup[3],16)),
                    'error_registers':[int(x,16) for x in startup[4].split()],
                    'restoration_scope':'queue bytes and controller configuration; consumed error history is not recreated'}
        if build.get('ufs_register_snapshot_only') or build.get('ufs_single_gpt_read') or build.get('ufs_cold_gpt_read'):
            ufs=[{'base':int(b,16),'offset':int(o,16),'value':int(v,16)} for b,o,v in
                 re.findall(rb'UFS base=(0x[0-9a-f]+) offset=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
            state['ufs_snapshot_complete']=len(ufs)==18 and b'UFS read-only register snapshot complete' in log
            (OUT/'ufs-snapshot.json').write_text(json.dumps({'image_sha256':build['image_sha256'],
                'registers':ufs,'register_snapshot_reads_only':True,
                'storage_commands_issued':bool(state.get('ufs_native_read_result',[0,0,0,0]) and state.get('ufs_native_read_result',[0,0,0,0])[2]),
                'complete':state['ufs_snapshot_complete']},indent=2)+'\n')
        if build.get('ufs_uic_error_diagnostic'):
            errors=[{'offset':int(o,16),'value':int(v,16)} for o,v in
                re.findall(rb'UFS UIC diagnostic: offset=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
            after=re.search(rb'UFS UIC diagnostic: status_after=(0x[0-9a-f]+)',log)
            state['ufs_uic_diagnostic_complete']=len(errors)==5 and bool(after)
            (OUT/'ufs-uic-errors.json').write_text(json.dumps({'image_sha256':build['image_sha256'],
                'registers':errors,'status_after':int(after[1],16) if after else None,
                'error_reports_consumed':True,'storage_commands_issued':False,
                'complete':state['ufs_uic_diagnostic_complete']},indent=2)+'\n')
        if args.checkpoint==50:
            state['early_boot_services_initialized']=b'Early boot services initialized' in log
        if args.checkpoint in (51,52,53,54):
            state['kernel_lockdown_reached']=b'Kernel lockdown and CPU restrictions completed' in log
            state['bootstrap_irq_guard_restored']=b'Bootstrap IRQ guard restored=1' in log
        if args.checkpoint in (52,53,54):
            state['ram_root_mounted']=b'BSD root filesystem mounted and root vnode installed' in log
        if args.checkpoint==53:
            state['darwin_pid1_getpid_reached']=b'Darwin userspace PID 1 reached getpid checkpoint' in log
            state['darwin_userspace_console_output_seen']=b'Hello from user space on Darwin!' in log
        if args.checkpoint==27:
            state['two_polled_timer_events_verified']=b'Timer poll checkpoint: events=2 enables_restored=1' in log
            state['cpu_irq_exception_delivery_proven']=False
        if args.checkpoint==28:
            state['cpu_irq_exception_delivery_proven']=b'Timer IRQ checkpoint: events=2 enables_restored=1' in log
            state['sustained_scheduling_proven']=False
        if args.checkpoint==29:
            state['clock_irq_dispatch_proven']=b'Timer clock IRQ checkpoint: events=2 enables_restored=1' in log
            state['cpu_irq_exception_delivery_proven']=state['clock_irq_dispatch_proven']
            state['sustained_scheduling_proven']=False
        if args.checkpoint>=21:
            state['timer_state_restore_verified']=b'Timer state restored and verified' in log
            state['gic_state_restore_verified']=b'GIC state restored and verified' in log
        if build.get('wifi_supply_cycle'):
            from parse_wifi_supplies import parse as parse_supplies
            supplies=parse_supplies(log)
            state['wifi_supplies_cycle_verified']=supplies['complete']
            (OUT/'wifi-supplies-result.json').write_text(json.dumps(dict(supplies,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_power_cycle'):
            from parse_wifi_power import parse as parse_power
            power=parse_power(log)
            state['wifi_domain_cycle_verified']=power['complete'] and state.get('wifi_supplies_cycle_verified',False)
            (OUT/'wifi-power-result.json').write_text(json.dumps(dict(power,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_firmware_copy'):
            from parse_wifi_firmware import parse as parse_fw
            firmware=parse_fw(log,build['config'])
            state['wifi_firmware_copy_verified']=firmware['complete'] and state.get('wifi_domain_cycle_verified',False)
            (OUT/'wifi-firmware-result.json').write_text(json.dumps(dict(firmware,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_mcu_start'):
            from parse_wifi_mcu import parse as parse_mcu
            mcu=parse_mcu(log)
            state['wifi_mcu_ready_verified']=mcu['complete'] and state.get('wifi_firmware_copy_verified',False)
            (OUT/'wifi-mcu-result.json').write_text(json.dumps(dict(mcu,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_btif_query'):
            from parse_wifi_btif import parse as parse_btif
            btif=parse_btif(log)
            state['wifi_wmt_query_verified']=btif['complete'] and state.get('wifi_mcu_ready_verified',False)
            (OUT/'wifi-btif-result.json').write_text(json.dumps(dict(btif,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_stp_full'):
            from parse_wifi_stp import parse as parse_stp
            stp=parse_stp(log)
            state['wifi_stp_full_verified']=stp['complete'] and state.get('wifi_wmt_query_verified',False)
            (OUT/'wifi-stp-result.json').write_text(json.dumps(dict(stp,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_wmt_init'):
            from parse_wifi_init import parse as parse_init
            init=parse_init(log,json.loads((ARTIFACTS/'wifi-wmt-init-plan.json').read_text()))
            state['wifi_wmt_initialized_verified']=init['verified'] and state.get('wifi_stp_full_verified',False)
            state['wifi_radio_calibration_sent']=init['radio_calibration_sent']
            (OUT/'wifi-init-result.json').write_text(json.dumps(dict(init,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_wlan_state'):
            from parse_wifi_wlan_state import parse as parse_wlan
            wlan=parse_wlan(log)
            state['wifi_wlan_state_verified']=wlan['complete'] and state.get('wifi_wmt_initialized_verified',False)
            state['wifi_wlan_idle_baseline']=wlan['ready_for_dma'] and state['wifi_wlan_state_verified']
            (OUT/'wifi-wlan-state-result.json').write_text(json.dumps(dict(wlan,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_wlan_rom'):
            from parse_wifi_wlan_rom import parse as parse_rom
            rom=parse_rom(log)
            state['wifi_wlan_rom_verified']=rom['complete'] and state.get('wifi_wlan_idle_baseline',False)
            state['wifi_wlan_reserved_ram_restored']=bool(rom['fields'] and (not rom['fields']['backed_up'] or rom['fields']['memory_restored']==1))
            (OUT/'wifi-wlan-rom-result.json').write_text(json.dumps(dict(rom,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_wlan_download'):
            from parse_wifi_wlan_download import parse as parse_download
            download=parse_download(log)
            state['wifi_wlan_firmware_ready_verified']=download['complete'] and state.get('wifi_wlan_rom_verified',False)
            state['wifi_network_connection_verified']=False
            (OUT/'wifi-wlan-download-result.json').write_text(json.dumps(dict(download,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
            if build.get('wifi_wlan_capability'):
                from parse_wifi_wlan_capability import parse as parse_cap
                cap=parse_cap(log)
                state['wifi_capability_verified']=cap['complete'] and state['wifi_wlan_firmware_ready_verified']
                if build.get('wifi_wlan_listen'):
                    from parse_wifi_listen import parse as parse_listen
                    received=parse_listen(log)
                    state['wifi_scan_complete']=received['scan_complete'] and state['wifi_capability_verified']
                    state['wifi_beacon_rx_verified']=received['beacon_rx_verified'] and state['wifi_scan_complete']
                    (OUT/'wifi-listen-result.json').write_text(json.dumps(dict(received,image_sha256=build['image_sha256'],
                        log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
                (OUT/'wifi-capability-result.json').write_text(json.dumps(dict(cap,image_sha256=build['image_sha256'],
                    log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('wifi_state_read_only_snapshot'):
            from parse_wifi_snapshot import parse as parse_wifi
            wifi=parse_wifi(log)
            state['wifi_state_snapshot_complete']=wifi['complete']
            (OUT/'wifi-state-snapshot.json').write_text(json.dumps(dict(wifi,image_sha256=build['image_sha256'],log_sha256=hashlib.sha256(log).hexdigest()),indent=2)+'\n')
        if build.get('display_register_snapshot_only'):
            display=[{'base':int(b,16),'offset':int(o,16),'value':int(v,16)} for b,o,v in
                     re.findall(rb'DISPLAY base=(0x[0-9a-f]+) offset=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
            state['display_snapshot_complete']=len(display)==26
            (OUT/'display-snapshot.json').write_text(json.dumps({'image_sha256':build['image_sha256'],
                'registers':display,'read_only':True,'complete':len(display)==26},indent=2)+'\n')
        if build.get('gpu_power_register_snapshot_only') or build.get('gpu_power_cycle'):
            gpu=[{'base':int(b,16),'offset':int(o,16),'value':int(v,16)} for b,o,v in
                 re.findall(rb'GPU power snapshot: base=(0x[0-9a-f]+) offset=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
            state['gpu_power_snapshot_complete']=len(gpu)==16 and b'GPU power read-only snapshot complete' in log
            (OUT/'gpu-power-snapshot.json').write_text(json.dumps({'image_sha256':build['image_sha256'],
                'registers':gpu,'read_only':True,'gpu_aperture_accessed':False,
                'power_or_clock_writes':bool(build.get('gpu_power_cycle')),'complete':state['gpu_power_snapshot_complete']},indent=2)+'\n')
        if build.get('gpu_power_cycle'):
            up=re.search(rb'GPU powered: ok=(0x[0-9a-f]+) stage=(0x[0-9a-f]+) id=(0x[0-9a-f]+) shaders=(0x[0-9a-f]+) mmu=(0x[0-9a-f]+) tiler=(0x[0-9a-f]+) l2=(0x[0-9a-f]+)',log)
            down=re.search(rb'GPU power cycle: powered=(0x[0-9a-f]+) restored=(0x[0-9a-f]+) remaining_domains=(0x[0-9a-f]+)',log)
            state['gpu_power_cycle_result']={'up':dict(zip(('ok','stage','id','shaders','mmu','tiler','l2'),(int(v,16) for v in up.groups()))) if up else None,
                'down':dict(zip(('powered','restored','remaining_domains'),(int(v,16) for v in down.groups()))) if down else None}
            state['gpu_power_cycle_verified']=bool(up and down and int(up[1],16)==1 and int(down[2],16)==1 and int(down[3],16)==0)
        if build.get('gpu_jobs'):
            jobs=re.search(rb'GPU jobs: completed=(0x[0-9a-f]+) stage=(0x[0-9a-f]+) raw=(0x[0-9a-f]+) status=(0x[0-9a-f]+) fault=(0x[0-9a-f]+) exception=(0x[0-9a-f]+) word=(0x[0-9a-f]+) guards=(0x[0-9a-f]+) reset=(0x[0-9a-f]+)',log)
            state['gpu_jobs_result']=dict(zip(('completed','stage','raw','status','fault','exception','word','guards','reset'),(int(v,16) for v in jobs.groups()))) if jobs else None
            j=state['gpu_jobs_result']
            state['gpu_jobs_verified']=bool(j and j['completed']==2 and j['fault']==0 and j['exception']==1 and j['word']==0xc0ffee02 and j['guards']==1 and j['reset']==1 and state['gpu_power_cycle_verified'])
        if build.get('gpu_pmic_read_only_snapshot') or build.get('gpu_power_cycle'):
            rails=[{'register':int(r,16),'status':int(s,16),'value':int(v,16)} for r,s,v in
                   re.findall(rb'GPU rail snapshot: reg=(0x[0-9a-f]+) status=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
            final=re.search(rb'GPU rails complete: count=(0x[0-9a-f]+) channel_idle=(0x[0-9a-f]+)',log)
            clock=re.search(rb'GPU clock selection=(0x[0-9a-f]+)',log)
            state['gpu_rail_snapshot_complete']=bool(final and int(final[1],16)==9 and int(final[2],16)==1 and len(rails)==9 and all(r['status']==0 for r in rails))
            (OUT/'gpu-rail-snapshot.json').write_text(json.dumps({'image_sha256':build['image_sha256'],'registers':rails,
                'channel_idle':bool(final and int(final[2],16)), 'clock_selection':int(clock[1],16) if clock else None,
                'pmic_writes':False,'complete':state['gpu_rail_snapshot_complete']},indent=2)+'\n')
        if build.get('temporary_framebuffer_console'):
            state['framebuffer_console_drawn']=b'Framebuffer console drawn; holding 5 seconds' in log
            state['framebuffer_pixels_restored']=b'Framebuffer pixels restored and verified' in log
            observation_path=OUT/'user-screen-observation.json'
            observation=json.loads(observation_path.read_text()) if observation_path.exists() else {}
            state['screen_visibility_confirmed_by_user']=observation.get('visible') is True and observation.get('image_sha256')==build['image_sha256']
        state['probe_marker_seen']=b'HAKIOS XNU early checkpoint probe' in log
        state['flashed_bytes_verified']=root(f'head -c {image.stat().st_size} /dev/block/by-name/boot_a | sha256sum').decode().split()[0]==build['image_sha256']
        if build.get('gic_read_only_snapshot'):
            fields=dict(re.findall(rb'(GICD_CTLR|TYPER|IIDR|GICR0_TYPER|WAKER|GICR0_IGROUPR|ISENABLER|IGRPMODR)=(0x[0-9a-f]+)',log))
            state['gic_snapshot_complete']=len(fields)==8
            (OUT/'gic-snapshot.json').write_text(json.dumps({'image_sha256':build['image_sha256'],
                'registers':{k.decode():int(v,16) for k,v in fields.items()},
                'read_only':True,'complete':len(fields)==8},indent=2)+'\n')
        # Full evidence is saved above; keep routine progress output compact.
        print(log.decode(errors='replace').split('Entering real XNU at ')[-1][-8000:],flush=True)
    (OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
else:
    state=json.loads((OUT/'device-test-state.json').read_text())
if not args.verify_only:
    bootloader()
    fastboot('flash','boot_a',str(stock)); fastboot('set_active','a'); fastboot('reboot')
print('Verifying normal Android A and fallback hashes.',flush=True)
state['after_restore']=verify_normal()
state.update(normal_rooted_a_restored=True,boot_b_stock_hash_verified=True,shared_super_unchanged=True,manual_recovery_required=False)
state['verified_super_sha256']=hashlib.sha256(expected_super).hexdigest()
(OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
print(json.dumps(state,indent=2))
