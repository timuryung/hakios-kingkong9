"""WLAN TX3/RX1 DMA fixture, with independent descriptor and RAM guards.
Does not execute radio firmware; only native ROM replies can prove that.
"""
import struct
from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE,UC_MEM_WRITE
from checkpoint_wifi_wlan_state_model import WifiWlanStateModel
from checkpoint_wifi_init_model import WifiInitModel

class WifiWlanRomModel(WifiWlanStateModel):
    def __init__(self,*args,rom_scenario='success',**kwargs):
        super().__init__(*args,**kwargs)
        self.rom_scenario=rom_scenario;self.rom_started=False
        self.rom_regs={o:0 for o in range(0x4000,0x4600,4)}
        self.rom_regs.update(self.wlan_controls)
        self.rom_regs.update({0x4208:0x10001870,0x4154:0x20000,0x4260:5,0x7008:0})
        if self.wlan_scenario=='dma-busy':self.rom_regs[0x4208]|=5
        if self.wlan_scenario=='foreign-ring':self.rom_regs[0x4354]=8
        self.rom_writes=[];self.rom_queries=[];self.rom_resets=0;self.rom_cleanup=False;self.rom_dma=False
        self.ram=0xbf000000;self.backup=0x208600000;self.size=0x10000
        self.initial=bytes((i*17+0x63)&255 for i in range(self.size))
        self.uc.mem_map(self.ram,self.size);self.uc.mem_write(self.ram,self.initial)
        self.uc.mem_map(self.backup,self.size);self.uc.mem_write(self.backup,b'\x3c'*self.size)
        self.backup_writes=0;self.ram_writes=0;self.ram_restore_writes=0;self.backup_corrupted=False
        def access(uc,kind,address,size,value,user):
            assert size==4 and address%4==0
            on=self.regs[0x10006304]&12==12
            if self.backup<=address<self.backup+self.size:
                if kind==UC_MEM_WRITE:
                    assert on and self.rom_started and not self.ram_writes
                    self.backup_writes+=1
                elif self.rom_scenario=='backup-corrupt' and not self.backup_corrupted:
                    uc.mem_write(address,b'FAIL');self.backup_corrupted=True
                return
            assert self.ram<=address and address+size<=self.ram+self.size
            if kind==UC_MEM_WRITE:
                assert self.backup_writes==self.size//4
                if on:
                    if address+size>self.ram+0x9000:
                        assert self.extra_tx_allowed(address,size)
                    self.ram_writes+=1
                else:
                    # Outer rollback restores the original reset register too;
                    # the verified powered-off domain is the isolation boundary.
                    assert self.regs[0x10006304]&12==0
                    self.ram_restore_writes+=1
        for start in (self.ram,self.backup):
            self.uc.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,access,begin=start,end=start+self.size-1)

    def extra_tx_allowed(self,address,size):
        return False

    def radio(self,address,size):
        off=address-0x18000000
        if off==0x7000 or off in self.rom_regs:
            assert size==4 and len(self.init_commands)==self.init_acks==10
            assert self.regs[0x10006304]&31==13 and not self.regs[0x10007018]&0x1000
            if off==0x7000:return 0xffffffff if self.wlan_scenario=='invalid' else self.wlan_own
            assert not self.wlan_own
            self.wlan_reads.append(off)
            if self.rom_started:
                if off==0x450c and self.rom_scenario=='high-address':return 1
                if off==0x4334 and self.rom_scenario=='foreign-ring':return 8
                if off==0x4208 and self.rom_cleanup and (self.rom_scenario=='cleanup-busy' or
                    (self.rom_scenario=='cleanup-reset' and self.rom_resets<2)):
                    return self.rom_regs[off]|10
            return self.rom_regs[off]
        return super().radio(address,size)

    def forbidden(self,uc,off,size,value,user):
        if off==0x7000:
            assert size==4 and value in (1,2) and len(self.init_commands)==self.init_acks==10
            if len(self.wlan_writes)==2:self.rom_started=True
            self.wlan_writes.append(value)
            fault=self.wlan_scenario=='timeout' or (self.rom_started and self.rom_scenario=='own-timeout')
            if not(fault and value==2):self.wlan_own=int(value==1)
            return
        if off not in self.rom_regs:return super().forbidden(uc,off,size,value,user)
        assert self.rom_started and size==4 and not self.wlan_own
        assert self.regs[0x10006304]&31==13 and not self.regs[0x10007018]&0x1000
        allowed={0x4204,0x4154,0x4100,0x420c,0x4330,0x4338,0x4334,0x4510,
                 0x4410,0x4418,0x4414,0x4584,0x7008,0x4224,0x41f4,0x4260,0x4264,0x40a8,0x4160,0x4208}
        assert off in allowed,('Unexpected WLAN write',hex(off))
        self.rom_writes.append((off,value))
        if off==0x4154:
            self.rom_regs[off]=0x20000|((1 if self.rom_scenario=='protect-timeout' else 0x10001) if value&1 else 0)
            return
        if off==0x4100 and value==0x30:self.rom_resets+=1
        if off==0x420c:
            assert value==0xffffffff;self.rom_regs[0x433c]=self.rom_regs[0x441c]=0;return
        if off==0x4330 and self.rom_scenario=='register-drop':return
        if off==0x4208:
            if value&5:self.rom_dma=True
            elif self.rom_dma:self.rom_cleanup=True
        self.rom_regs[off]=value
        if off==0x4338 and self.rom_regs[0x4208]&5==5:self.dma(value)

    def dma(self,next_index):
        slot=next_index-1;assert slot in (0,1) and len(self.rom_queries)==slot
        r=self.rom_regs
        assert r[0x4208]&0x44001a75==0x44001a75 and not r[0x4204]
        assert (r[0x4330],r[0x4334],r[0x450c],r[0x4510])==(self.ram,4,0,0)
        assert (r[0x4410],r[0x4414],r[0x4584])==(self.ram+0x100,4,0)
        assert all(r[0x4304+i*16]==0 for i in range(16) if i!=3)
        assert all(r[0x4404+i*16]==0 for i in range(4) if i!=1)
        desc=struct.unpack('<4I',self.uc.mem_read(self.ram+slot*16,16))
        tx=self.ram+0x1000+slot*0x1000
        assert desc==(tx,0x404c0000,0,0)
        packet=bytes(self.uc.mem_read(tx,76));address=0x80021000+slot*4
        expected=bytearray(76)
        for offset,value in {0:76,3:0x80,5:0xa0,7:2,32:44,36:3,37:0xa0,39:next_index}.items():expected[offset]=value
        struct.pack_into('<I',expected,68,address)
        assert packet==expected
        self.rom_queries.append(packet.hex())
        if self.rom_scenario=='tx-timeout':return
        r[0x433c]=next_index
        self.uc.mem_write(self.ram+slot*16+4,struct.pack('<I',0xc04c0000))
        if self.rom_scenario=='rx-timeout':return
        rx=self.ram+0x5000+slot*0x1000;rxdesc=self.ram+0x100+slot*16
        assert struct.unpack('<4I',self.uc.mem_read(rxdesc,16))==(rx,3840<<16,0,0)
        event=bytearray(36);struct.pack_into('<HH',event,0,36,0xe000)
        struct.pack_into('<HHBB',event,20,16,0xe000,2,next_index)
        struct.pack_into('<II',event,28,address^(4 if self.rom_scenario=='reply-address' else 0),
                         0x8900 if self.rom_scenario=='wrong-version' else 0x8a00)
        self.uc.mem_write(rx,bytes(event))
        length=31 if self.rom_scenario=='short-rx' else 36
        self.uc.mem_write(rxdesc+4,struct.pack('<I',0x80000000|(length<<16)))
        r[0x441c]=next_index

    def verify(self,entered):
        WifiInitModel.verify(self,entered)
        assert bytes(self.uc.mem_read(self.ram,self.size))==self.initial,'WLAN reserved RAM not restored'
        assert self.wlan_own==self.wlan_saved_own or self.rom_scenario=='cleanup-busy'
        if self.rom_started:
            assert len(self.init_commands)==self.init_acks==10
            if self.rom_scenario in ('own-timeout','foreign-ring','backup-corrupt','high-address'):
                assert not self.ram_writes and not self.ram_restore_writes and not self.rom_queries
            else:
                assert self.backup_writes==self.ram_restore_writes==self.size//4
                assert self.ram_writes>=0x9000//4
        else:assert not self.rom_writes and not self.ram_writes and not self.backup_writes
