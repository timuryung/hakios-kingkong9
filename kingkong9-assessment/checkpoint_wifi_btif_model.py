"""AP BTIF FIFO/clock fixture. No DMA and only the exact read-only WMT query."""
from checkpoint_wifi_mcu_model import WifiMcuModel
class WifiBtifModel(WifiMcuModel):
    def __init__(self,uc,scenario='success',power_scenario='success',mcu_scenario='success',btif_scenario='success'):
        super().__init__(uc,scenario,power_scenario,mcu_scenario)
        self.btif_scenario=btif_scenario;self.tx=[];self.rx=[];self.btif_writes=[]
        self.regs[0x10001090]=0x01234567 if btif_scenario=='clock-on-idle' else 0x81234567;self.saved=dict(self.regs)
        self.btif_regs={0xc:7,4:0x10,0x48:3,0x4c:0x83 if btif_scenario=='dma-on' else 0x80,0x60:0x123400ff,0x6c:0x100}
        self.btif_saved=dict(self.btif_regs)
        if btif_scenario=='irq-owned':self.btif_regs[4]=self.btif_saved[4]=0x11
        uc.mmio_map(0x1100c000,4096,self.btif_read,None,self.btif_write,None)
    def reg_write(self,address,size,value):
        if address in (0x10001080,0x10001084):
            assert size==4 and value==0x80000000
            assert not self.regs[0x10007018]&0x1000 and self.radio_regs[0x1800701c]&0x80
            if address==0x10001080:self.regs[0x10001090]|=value
            elif self.btif_scenario!='clock-drop':self.regs[0x10001090]&=~value
            return
        if address==0x10007018 and value&0x1000:
            assert self.regs[0x10001090]==self.saved[0x10001090],'MCU reset before AP BTIF clock restoration'
        return super().reg_write(address,size,value)
    def btif_read(self,uc,off,size,user):
        assert size==4 and not self.regs[0x10001090]&0x80000000
        if off in self.btif_regs:return self.btif_regs[off]
        if off==0x14:return (0 if self.btif_scenario=='tx-busy' else 0x40)|(1 if self.rx else 0)
        assert off==0 and self.rx
        return self.rx.pop(0)
    def btif_write(self,uc,off,size,value,user):
        assert not self.regs[0x10001090]&0x80000000
        self.btif_writes.append((off,size,value))
        if off==0:
            assert size==1 and not self.btif_regs[0x4c]&3
            expected=[0x80,0x40,5,0,1,4,1,0,4,0,0]
            assert len(self.tx)<len(expected) and value==expected[len(self.tx)],'Non-query WMT command'
            self.tx.append(value)
            if len(self.tx)==len(expected) and self.btif_scenario!='no-rx':
                self.rx=[0x55,0x80,0,0,0,0x80,0x40,10,0,2,4,6,0,0,4,0x11,0,0,0,0,0]
                if self.btif_scenario=='oversize':self.rx[7]=65
            return
        assert size==4
        if off==8:
            assert value in (0,2,4)
            if value==2:self.rx=[]
            return
        if off==0x64:assert value in (0,1);return
        masks={0xc:0xffffffff,4:3,0x48:1,0x4c:7,0x60:255,0x6c:1}
        assert off in masks and (value&~masks[off])==(self.btif_saved[off]&~masks[off])
        if off==0x4c:assert not value&3,'AP BTIF DMA enabled'
        if self.btif_scenario=='config-drop' and off==0x60 and value&255==0x18:return
        self.btif_regs[off]=value
    def verify(self,entered):
        super().verify(entered)
        assert self.btif_regs==self.btif_saved,'AP BTIF control registers not restored'
        assert len(self.tx) in (0,11)
        assert not self.rx,'BTIF RX FIFO not cleared before returning'
        if self.btif_scenario in ('clock-drop','config-drop','tx-busy','dma-on','irq-owned'):assert not self.tx
