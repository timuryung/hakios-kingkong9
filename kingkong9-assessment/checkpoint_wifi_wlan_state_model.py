"""WLAN ownership-only fixture: all DMA/ring writes remain forbidden."""
from checkpoint_wifi_init_model import WifiInitModel
class WifiWlanStateModel(WifiInitModel):
    def __init__(self,*args,wlan_scenario='success',**kwargs):
        super().__init__(*args,**kwargs)
        self.wlan_scenario=wlan_scenario;self.wlan_own=0 if wlan_scenario=='already-owned' else 1
        self.wlan_saved_own=self.wlan_own;self.wlan_reads=[];self.wlan_writes=[]
        self.wlan_controls={0x4208:5 if wlan_scenario=='dma-busy' else 0,
            0x4200:0,0x4204:0,0x4154:0,0x4100:0x30,0x4160:0,0x41f4:0,0x4260:0,0x4264:0,0x40a8:15}
    def radio(self,address,size):
        off=address-0x18000000
        if off==0x7000 or off in self.wlan_controls or 0x4300<=off<0x4440:
            assert size==4 and len(self.init_commands)==10 and self.init_acks==10
            assert not self.regs[0x10007018]&0x1000
            if off==0x7000:return 0xffffffff if self.wlan_scenario=='invalid' else self.wlan_own
            assert not self.wlan_own,'WLAN register access before driver ownership'
            self.wlan_reads.append(off)
            if off in self.wlan_controls:return self.wlan_controls[off]
            assert off%4==0
            return 8 if self.wlan_scenario=='foreign-ring' and off==0x4354 else 0
        return super().radio(address,size)
    def forbidden(self,uc,off,size,value,user):
        if off!=0x7000:return super().forbidden(uc,off,size,value,user)
        assert size==4 and value in (1,2) and len(self.init_commands)==self.init_acks==10
        self.wlan_writes.append(value)
        if not(self.wlan_scenario=='timeout' and value==2):self.wlan_own=int(value==1)
    def verify(self,entered):
        super().verify(entered)
        assert self.wlan_own==self.wlan_saved_own,'WLAN ownership not restored'
        if len(self.init_commands)==self.init_acks==10:
            if self.wlan_scenario=='invalid':assert not self.wlan_reads and not self.wlan_writes
            else:
                assert self.wlan_writes==[2,1 if self.wlan_saved_own else 2]
                assert len(self.wlan_reads)==(0 if self.wlan_scenario=='timeout' else 90)
        else:assert not self.wlan_reads and not self.wlan_writes
