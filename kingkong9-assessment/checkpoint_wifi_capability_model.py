"""Model the transition from ROM TX3 to firmware TX15, keeping the RX1 ring."""
import struct
from checkpoint_wifi_wlan_download_model import WifiWlanDownloadModel

class WifiCapabilityModel(WifiWlanDownloadModel):
    def __init__(self,*args,cap_scenario='success',**kwargs):
        super().__init__(*args,**kwargs)
        self.cap_scenario=cap_scenario
        self.cap_sent=False
        self.cap_paused=False
        self.cap_regs={0x43f0:self.ram+0x200,0x43f4:4,0x450c:0,0x601c:0x180001,
                       0x6010:0xfffc0000,0x60d0:0x11110000}
        self.cap_regs.update({0x6020+4*n:0xfff0003 if n<2 else 0 for n in range(15)})
        self.rom_regs.update({o:0 for o in self.cap_regs if o>=0x6000})

    def extra_tx_allowed(self,address,size):
        return (self.main_started and self.cap_paused and not self.cap_sent and
                self.rom_regs[0x43f4]==4 and self.rom_regs[0x4208]&0x205==5 and
                self.ram+0x9000<=address and address+size<=self.ram+0x9040)

    def radio(self,address,size):
        off=address-0x18000000
        if self.main_started:
            if off==0x453c and self.cap_scenario=='foreign':return 1
            if self.cap_paused and off==0x4418 and self.cap_scenario=='bad-ring':return 3
            if self.cap_paused and off==0x4208 and self.cap_scenario=='pause' and not self.rom_cleanup:
                return self.rom_regs[off]|10
        return super().radio(address,size)

    def forbidden(self,uc,off,size,value,user):
        if (self.main_started and self.download_scenario=='success' and
                (off in self.cap_regs or off in (0x4208,0x43f8))):
            assert self.regs[0x10006304]&31==13 and not self.wlan_own and size==4
            if off==0x4208 and not value&5 and not self.cap_paused and self.cap_scenario!='foreign':
                self.cap_paused=True
                self.rom_regs[off]=value
                return
            if off in self.cap_regs:
                assert self.cap_paused and not self.rom_regs[0x4208]&5
                assert value==self.cap_regs[off],(hex(off),hex(value))
                if off!=0x6010 or self.cap_scenario!='scheduler':
                    self.rom_regs[off]=value
                return
            if off==0x43f8:
                if not value:
                    assert not self.rom_regs[0x4208]&5
                    return
                assert value==1 and not self.cap_sent and self.cap_paused
                assert self.rom_regs[0x4208]&0x205==5 and self.rom_regs[0x4334]==0
                assert all(self.rom_regs[o]==v for o,v in self.cap_regs.items())
                assert self.rom_regs[0x4418]==1 and self.main_rx==2
                desc=struct.unpack('<4I',uc.mem_read(self.ram+0x200,16))
                assert desc==(self.ram+0x9000,0x40400000,0,0)
                expected=bytearray(64)
                for pos,val in {0:64,3:128,5:160,7:2,32:32,36:138,37:160,39:15,42:3}.items():
                    expected[pos]=val
                assert uc.mem_read(desc[0],64)==expected
                self.cap_sent=True
                self.rom_regs[off]=1
                if self.cap_scenario=='tx':return
                self.rom_regs[0x43fc]=1
                uc.mem_write(self.ram+0x204,struct.pack('<I',0xc0400000))
                if self.cap_scenario=='rx':return
                if self.cap_scenario=='async':self.emit(9)
                self.emit(14 if self.cap_scenario=='stale' else 15)
                return
        # DMA busy bits are read-only. A read-modify-write to stop DMA
        # cannot latch an injected transient busy state into the register.
        if off==0x4208 and self.cap_scenario=='pause':
            value &= ~10
        super().forbidden(uc,off,size,value,user)

    def emit(self,seq):
        buf=bytearray(116)
        struct.pack_into('<HH',buf,0,len(buf),0xe000)
        struct.pack_into('<HHBB',buf,20,len(buf)-20,0xe000,0xec,seq)
        struct.pack_into('<H',buf,32,3)
        struct.pack_into('<IIH',buf,36,5,20,0x6631)
        struct.pack_into('<IIH',buf,64,6,24,0x55)
        struct.pack_into('<IIBBB',buf,96,8,13 if self.cap_scenario=='bad-tlv' else 12,1,1,1)
        desc=self.ram+0x100+self.main_rx*16
        address,flags=struct.unpack('<II',self.uc.mem_read(desc,8))
        assert address==self.ram+0x5000+4096*self.main_rx and flags==3840<<16
        self.uc.mem_write(address,bytes(buf))
        self.uc.mem_write(desc+4,struct.pack('<I',0x80000000|len(buf)<<16))
        self.main_rx=(self.main_rx+1)%4
        self.rom_regs[0x441c]=self.main_rx

    def verify(self,entered):
        super().verify(entered)
        expected=self.main_started and self.download_scenario=='success' and self.cap_scenario not in (
            'foreign','pause','scheduler','bad-ring')
        assert self.cap_sent==expected
        if self.cap_sent:
            assert self.rom_cleanup and (self.rom_regs[0x4208]&5)==0
            assert self.rom_regs[0x4418]==(self.main_rx-1)%4
