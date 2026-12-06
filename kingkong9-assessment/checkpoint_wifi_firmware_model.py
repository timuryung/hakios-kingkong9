"""Guard reserved EMI and backup memory, verify every original byte is restored."""
from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE,UC_MEM_WRITE
class WifiFirmwareModel:
    def __init__(self,uc,cfg,plan,power,scenario='success'):
        self.uc=uc;self.cfg=cfg;self.plan=plan;self.power=power;self.scenario=scenario
        self.full=bool(cfg.get('PROBE_WIFI_MCU'))
        self.writes=0;self.reads=0;self.corrupted=False;self.off_restore_writes=0
        self.initial=b'\xa5\x63\x19\xc7'*(0x500000//4)
        uc.mem_map(0x7e000000,0x500000);uc.mem_write(0x7e000000,self.initial)
        backup=cfg['PROBE_WIFI_FW_BACKUP'];size=cfg['PROBE_WIFI_FW_BACKUP_BYTES']
        uc.mem_map(backup,size);uc.mem_write(backup,b'\x3c'*size)
        def access(e,access,address,size,value,user):
            assert size==4 and address%4==0
            off=power.regs[0x10006304]&12==0
            if cfg.get('PROBE_WIFI_WLAN_DOWNLOAD') and not off and not power.regs[0x10007018]&0x1000:
                assert power.regs[0x10006304]&31==13 and not power.restoring
                power.main_emi_access(e,access,address,size,value)
                return
            assert self.full or any(r['physical_address']<=address and address+size<=r['physical_address']+r['payload_bytes'] for r in plan['images']),'Firmware EMI access outside declared windows'
            if cfg.get('PROBE_WIFI_WLAN_DOWNLOAD') and off:
                assert self.full and power.restoring,'EMI restore before complete power cycle'
                if access==UC_MEM_WRITE:self.off_restore_writes+=1
            else:
                assert power.regs[0x10006304]&31==13 and power.regs[0x10007018]&0x1000,'Firmware copy with MCU running or domain off'
                assert not power.restoring
            assert len(power.radio_reads)==4
            if access==UC_MEM_WRITE:
                self.writes+=1
            else:
                self.reads+=1
                if scenario=='bad-readback' and self.writes and not self.corrupted:
                    old=bytes(e.mem_read(address,4));e.mem_write(address,bytes([old[0]^1])+old[1:]);self.corrupted=True
        uc.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,access,begin=0x7e000000,end=0x7e4fffff)
        def guard(e,access,address,n,value,user):
            assert n==4 and backup<=address and address+n<=backup+(0x500000 if self.full else plan['blob_bytes']),'Backup buffer overflow'
        uc.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,guard,begin=backup,end=backup+size-1)
    def verify(self,ran):
        assert bytes(self.uc.mem_read(0x7e000000,0x500000))==self.initial,'Reserved EMI not restored byte for byte'
        if self.cfg.get('PROBE_WIFI_WLAN_DOWNLOAD'):
            assert self.off_restore_writes==(0x500000//4 if self.writes else 0),'All EMI restoration must follow domain poweroff'
        backup=self.cfg['PROBE_WIFI_FW_BACKUP'];total=self.plan['blob_bytes'];size=self.cfg['PROBE_WIFI_FW_BACKUP_BYTES']
        if not self.full:assert bytes(self.uc.mem_read(backup+total,size-total))==b'\x3c'*(size-total)
        if not ran or self.scenario=='bad-source':assert self.writes==0
        elif self.scenario=='success':assert self.writes==(0xc8000+total+0x500000)//4 if self.full else self.writes==2*total//4
        else:assert self.corrupted and self.writes==(self.plan['images'][0]['payload_bytes']+(0x5c8000 if self.full else total))//4
