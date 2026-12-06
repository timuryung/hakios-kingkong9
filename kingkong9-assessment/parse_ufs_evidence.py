"""Decode probe observations without turning incomplete logs into successful reads."""
import re

def parse(log,build):
    result={}
    if build.get('ufs_cold_gpt_read'):
        cold=re.search(rb'UFS cold read: status=(0x[0-9a-f]+) handoff_safe=(0x[0-9a-f]+) reads=(0x[0-9a-f]+) nops=(0x[0-9a-f]+) hash=(0x[0-9a-f]+)',log)
        values=[int(x,16) for x in cold.groups()] if cold else None
        result['ufs_cold_result']=values
        result['ufs_native_read_result']=[values[i] for i in (0,1,2,4)] if values else None
        result['ufs_gpt_read_verified']=bool(values and values[:4]==[0,1,1,1] and values[4]==build['config']['PROBE_UFS_GPT_HASH'])
        result['ufs_controller_restored']=False
        result['ufs_handoff_safe']=bool(values and values[1]==1)
        result['ufs_handoff_policy']='HCE and interrupts disabled; Android initializes the controller; not exact state restoration'
        detail=re.search(rb'UFS cold detail: stage=(0x[0-9a-f]+) opcode=(0x[0-9a-f]+) result=(0x[0-9a-f]+) ocs=(0x[0-9a-f]+) is=(0x[0-9a-f]+)',log)
        if detail:result['ufs_cold_detail']=dict(zip(('stage','opcode','uic_result','ocs','interrupt_status'),[int(x,16) for x in detail.groups()]))
        errors=re.search(rb'UFS cold errors:((?: 0x[0-9a-f]+){5})',log)
        if errors:result['ufs_cold_errors']=[int(x,16) for x in errors[1].split()]
        attempts=re.search(rb'UFS cold link attempts=(0x[0-9a-f]+)',log)
        if attempts:result['ufs_cold_link_attempts']=int(attempts[1],16)
        reset=re.search(rb'UFS cold device reset: assert=(0x[0-9a-f]+) release=(0x[0-9a-f]+)',log)
        if reset:result['ufs_cold_device_reset_results']=[int(x,16) for x in reset.groups()]
        init=re.search(rb'UFS cold init: queries=(0x[0-9a-f]+) flag=(0x[0-9a-f]+)',log)
        if init:result['ufs_cold_init']=[int(x,16) for x in init.groups()]
        response=re.search(rb'UFS cold response:((?: 0x[0-9a-f]+){16})',log)
        if response:result['ufs_cold_response']=[int(x,16) for x in response[1].split()]
        retry=re.search(rb'UFS cold reset-attention retries=(0x[0-9a-f]+)',log)
        if retry:result['ufs_cold_reset_attention_retries']=int(retry[1],16)
        first=re.search(rb'UFS cold reset-attention response:((?: 0x[0-9a-f]+){16})',log)
        if first:result['ufs_cold_reset_attention_response']=[int(x,16) for x in first[1].split()]
        if values and values[:4]==[0,1,2,1]:
            result['ufs_gpt_read_verified']=bool(values[4]==build['config']['PROBE_UFS_GPT_HASH'] and
                result.get('ufs_cold_reset_attention_retries')==1 and
                result.get('ufs_cold_reset_attention_response')==[0x21000200,0x102,0x14,0,0,0,0,0,0x00127000,0x06000000,0x000a0000,0x2902,0,0,0,0])
        if build['config'].get('PROBE_UFS_INIT_HANDSHAKE'):
            init_values=result.get('ufs_cold_init',[]);detail_values=result.get('ufs_cold_detail',{})
            result['ufs_gpt_read_verified'] &= bool(len(init_values)==2 and init_values[0]>=2 and init_values[1]==0 and
                result.get('ufs_cold_response',[])[:4]==[0x21000200,0,0,0] and
                detail_values.get('stage') in ((8,11,12,13,14,15) if build.get('ufs_apfs_root') else (8,)) and detail_values.get('ocs')==0 and
                result.get('ufs_cold_device_reset_results')==[0,0])
        if build.get('ufs_apfs_root'):
            bulk=re.search(rb'UFS bulk APFS: status=(0x[0-9a-f]+) commands=(0x[0-9a-f]+) bytes=(0x[0-9a-f]+) hash=(0x[0-9a-f]+) ticks=(0x[0-9a-f]+)',log)
            v=[int(x,16) for x in bulk.groups()] if bulk else None
            result['ufs_bulk_result']=v
            result['ufs_bulk_verified']=bool(v and v[:4]==[0,(build['config']['PROBE_UFS_BULK_BYTES']+65535)//65536,
                build['config']['PROBE_UFS_BULK_BYTES'],build['config']['PROBE_UFS_BULK_HASH']] and result['ufs_gpt_read_verified'])
            result['ufs_apfs_root_mounted']=bool(result['ufs_bulk_verified'] and b'apfs: volume ' in log and
                b'BSD root filesystem mounted and root vnode installed' in log)
            timing=re.search(rb'UFS bulk timing: prepare=(0x[0-9a-f]+) wait=(0x[0-9a-f]+) hash=(0x[0-9a-f]+) frequency=(0x[0-9a-f]+)',log)
            if timing:
                t=[int(x,16) for x in timing.groups()]
                result['ufs_bulk_timing']=dict(zip(('prepare_ticks','wait_ticks','hash_ticks','frequency'),t))
                if t[3]:result['ufs_bulk_seconds']={key:value/t[3] for key,value in zip(('prepare','wait','hash'),t[:3])}
            hs=re.search(rb'UFS HS-G1: status=(0x[0-9a-f]+) mode=(0x[0-9a-f]+) upmcrs=(0x[0-9a-f]+) attribute=(0x[0-9a-f]+)',log)
            if hs:
                h=[int(x,16) for x in hs.groups()]
                result['ufs_hs_result']=dict(zip(('status','mode','upmcrs','attribute'),h))
                result['ufs_hs_g1_verified']=h[:3]==[0,0x11,1] and result['ufs_bulk_verified']
            if build.get('ufs_system_root'):
                system=re.search(rb'UFS system APFS: status=(0x[0-9a-f]+) commands=(0x[0-9a-f]+) bytes=(0x[0-9a-f]+) hash=(0x[0-9a-f]+) ticks=(0x[0-9a-f]+) hash_ticks=(0x[0-9a-f]+)',log)
                s=[int(x,16) for x in system.groups()] if system else None
                result['ufs_system_result']=s;cfg=build['config']
                result['ufs_system_verified']=bool(s and s[:4]==[0,(cfg['PROBE_UFS_SYSTEM_BYTES']+65535)//65536,cfg['PROBE_UFS_SYSTEM_BYTES'],cfg['PROBE_UFS_SYSTEM_HASH']] and result['ufs_bulk_verified'])
                result['ufs_full_system_apfs_root_mounted']=result['ufs_system_verified'] and result['ufs_apfs_root_mounted']
            watchdog=re.search(rb'Loader watchdog: mode=(0x[0-9a-f]+) length=(0x[0-9a-f]+) status=(0x[0-9a-f]+) pets=(0x[0-9a-f]+) configuration_preserved=(0x[0-9a-f]+)',log)
            if watchdog:result['loader_watchdog']=dict(zip(('mode','length','status','reloads','configuration_preserved'),[int(x,16) for x in watchdog.groups()]))
        return result
    native=re.search(rb'UFS native GPT read: status=(0x[0-9a-f]+) restored=(0x[0-9a-f]+) commands=(0x[0-9a-f]+) hash=(0x[0-9a-f]+)',log)
    values=[int(x,16) for x in native.groups()] if native else None
    result['ufs_native_read_result']=values
    result['ufs_gpt_read_verified']=bool(values and values[:3]==[0,1,1] and values[3]==build['config']['PROBE_UFS_GPT_HASH'])
    result['ufs_controller_restored']=bool(values and values[1]==1)
    vendor=re.search(rb'UFS vendor: ip refclk selector probe((?: 0x[0-9a-f]+){4})',log)
    if vendor:
        v=[int(x,16) for x in vendor[1].split()]
        result['ufs_vendor']=dict(zip(('ip','refclk','selector','probe'),v))
        result['ufs_vendor'].update(link_state=v[3]>>28,host_state=v[3]&31)
    failure=re.search(rb'UFS failure: stage=(0x[0-9a-f]+) is hcs hce db run lo hi ie((?: 0x[0-9a-f]+){8})',log)
    if failure:
        result['ufs_failure_stage']=int(failure[1],16)
        result['ufs_failure_registers']=dict(zip(('is','hcs','hce','db','run','list_low','list_high','ie'),[int(x,16) for x in failure[2].split()]))
    errors=re.search(rb'UFS failure UIC:((?: 0x[0-9a-f]+){5})',log)
    if errors:result['ufs_failure_uic']=[int(x,16) for x in errors[1].split()]
    ocs=re.search(rb'UFS response: ocs=(0x[0-9a-f]+)',log)
    if ocs:result['ufs_ocs']=int(ocs[1],16)
    return result
