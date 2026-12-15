"""Independent command bytes, ring ownership and simulated beacon delivery."""
import struct
from checkpoint_wifi_capability_model import WifiCapabilityModel

class WifiListenModel(WifiCapabilityModel):
    def __init__(self,*args,listen_scenario='success',**kwargs):
        super().__init__(*args,**kwargs)
        self.listen_scenario=listen_scenario
        self.pausing=self.listening=False
        self.commands=0

    def emit(self,seq):
        super().emit(seq)
        if seq==15 and self.cap_scenario in ('success','async'):
            self.rom_regs[0x4204]={'irq':0x20000001,'quiet':0}.get(self.listen_scenario,0x20000000)

    def extra_tx_allowed(self,address,size):
        if not self.listening:return super().extra_tx_allowed(address,size)
        base=self.ram+0x9000+4096*((1+self.commands)%4)
        return self.commands<4 and base<=address and address+size<=base+(1252 if self.commands==2 else 76)

    def radio(self,address,size):
        if self.cap_sent and address==0x18004404 and self.listen_scenario=='foreign':return 8
        return super().radio(address,size)

    def forbidden(self,uc,off,size,value,user):
        regs=self.rom_regs
        if self.cap_sent and self.cap_scenario in ('success','async') and not self.rom_cleanup:
            assert self.regs[0x10006304]&31==13 and not self.wlan_own and size==4
            if off==0x4208 and not self.pausing and self.listen_scenario not in ('foreign','irq'):
                assert value&5==0
                self.pausing=True
                regs[off]=value
                return
            if off==0x4204 and self.pausing and not self.listening and regs[off] and not getattr(self,'masked',False):
                assert value==0 and regs[off]==0x20000000 and regs[0x4208]&15==0
                self.masked=True
                if self.listen_scenario!='mask-drop':regs[off]=0
                return
            setup={0x4400:self.ram+0x300,0x4404:4,0x4408:3}
            if not self.listening and off in setup:
                assert self.pausing and not regs[0x4208]&15 and value==setup[off]
                if off!=0x4404 or self.listen_scenario!='ring':regs[off]=value
                return
            if off==0x4208 and value&5:
                assert self.pausing and not self.listening and value&0x205==5
                assert all(regs[k]==v for k,v in setup.items())
                assert regs[0x4304]==regs[0x4334]==regs[0x4580]==regs[0x4204]==0
                for n in range(4):
                    assert struct.unpack('<4I',uc.mem_read(self.ram+0x300+n*16,16))==(self.ram+0x1000+n*4096,3840<<16,0,0)
                self.listening=True
                regs[off]=value
                return
            if self.listening and off==0x4408:
                assert value==0 and self.commands==3
                assert struct.unpack('<I',uc.mem_read(self.ram+0x304,4))[0]==3840<<16
                regs[off]=value
                return
            if self.listening and off==0x43f8:
                i=self.commands
                slot=(i+1)%4
                assert i<4 and value==(slot+1)%4 and regs[0x43f8]==regs[0x43fc]==slot
                n=1252 if i==2 else 76
                d=self.ram+0x200+slot*16
                b=self.ram+0x9000+slot*4096
                assert struct.unpack('<4I',uc.mem_read(d,16))==(b,(n<<16)|0x40000000,0,0)
                packet=bytearray(n)
                struct.pack_into('<H',packet,0,n)
                struct.pack_into('<H',packet,32,n-32)
                for j,v in {3:128,5:160,7:2,36:(2,17,3,17)[i],37:160,38:1,39:16+i,42:3}.items():packet[j]=v
                if i in (1,3):
                    packet[65]=int(i==1)
                    packet[68]=2
                    packet[73]=packet[74]=1
                if i==2:packet[64:72]=bytes((1,0,0,1,0,0,2,1))
                assert uc.mem_read(b,n)==packet
                self.commands+=1
                regs[off]=value
                if self.listen_scenario==('basic','activate','request','deactivate')[i]:return
                regs[0x43fc]=value
                uc.mem_write(d+4,struct.pack('<I',(n<<16)|0xc0000000))
                if i==2:self.announce()
                return
        super().forbidden(uc,off,size,value,user)

    def announce(self):
        case=self.listen_scenario
        if case!='quiet':
            frame=bytearray(60)
            struct.pack_into('<HH',frame,0,60,0xe001)
            frame[20]=0x80
            self.uc.mem_write(self.ram+0x1000,bytes(frame))
            self.uc.mem_write(self.ram+0x304,struct.pack('<I',0x80000000|((3900 if case=='oversize' else 60)<<16)))
            self.rom_regs[0x440c]=1
        for seq in ([2,1] if case=='stale' else [1]):
            b=bytearray(44)
            struct.pack_into('<HH',b,0,len(b),0xe000)
            struct.pack_into('<HHBB',b,20,24,0xe000,13,0)
            b[32]=seq
            b[36]=11
            b[40]=int(case!='quiet')
            d=self.ram+0x100+self.main_rx*16
            addr,flags=struct.unpack('<II',self.uc.mem_read(d,8))
            assert flags==3840<<16 and addr==self.ram+0x5000+4096*self.main_rx
            self.uc.mem_write(addr,bytes(b))
            self.uc.mem_write(d+4,struct.pack('<I',0x802c0000))
            self.main_rx=(self.main_rx+1)%4
            self.rom_regs[0x441c]=self.main_rx

    def verify(self,entered):
        if self.listen_scenario=='oversize' and self.cap_sent:
            # Data descriptor failed before the queued event was consumed.
            assert self.rom_regs[0x4418]==(self.main_rx-2)%4 and self.rom_cleanup
            assert self.rom_regs[0x4208]&5==0
            from checkpoint_wifi_wlan_download_model import WifiWlanDownloadModel
            WifiWlanDownloadModel.verify(self,entered)
        else:super().verify(entered)
        should=self.cap_sent and self.cap_scenario in ('success','async')
        expected=dict(foreign=0,irq=0,**{'mask-drop':0},ring=0,basic=1,activate=2,request=3,oversize=3)
        assert self.commands==(expected.get(self.listen_scenario,4) if should else 0)
