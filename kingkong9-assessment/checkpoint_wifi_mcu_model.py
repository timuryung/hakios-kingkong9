"""Model MCU startup controls and reset-before-restore, not firmware execution."""
from checkpoint_wifi_power_model import WifiPowerModel
class WifiMcuModel(WifiPowerModel):
    def __init__(self,uc,scenario='success',power_scenario='success',mcu_scenario='success'):
        super().__init__(uc,scenario,power_scenario)
        self.uc=uc;self.mcu_scenario=mcu_scenario;self.ever_started=False;self.mcu_memory_written=False;self.com_reads=0
        self.values.update({0x1d88:0 if mcu_scenario=='vcn28-off' else 1,0x1d96:0xc000});self.original=dict(self.values)
        self.regs.update({0x10001380:0xabc18000,0x10001388:0xdef21000,0x10001c14:3});self.saved=dict(self.regs)
        self.radio_regs={0x180c1168:0,0x18002504:0xf0170000,0x18002508:0xf02a0000,
            0x180c1240:0x180,0x180c1204:0x101,0x180c1200:0x400,0x180c1130:0,
            0x18002440:0,0x180c0284:0,0x1800701c:0}
        self.radio_saved=dict(self.radio_regs);self.mcu_writes=[]
        self.masks={0x10001380:0xfffff,0x10001388:0xfffff,0x10001c14:0xffffffff,
            0x180c1168:1,0x18002504:0xffffffff,0x18002508:0xffffffff,0x180c1240:0x80,
            0x180c1204:0xff01,0x180c1200:0xffff,0x180c1130:0x100,0x18002440:0xffffffff,
            0x180c0284:0xf0000,0x1800701c:0x80}
    def reg_write(self,address,size,value):
        if address in (0x10001380,0x10001388,0x10001c14):
            assert size==4 and (value&~self.masks[address])==(self.saved[address]&~self.masks[address])
            assert self.regs[0x10007018]&0x1000,'EMI remap changed with live MCU'
            self.regs[address]=value;self.mcu_writes.append((address,value));return
        if address==0x10007018 and not value&0x1000 and self.regs[0x10006304]&31==13:
            # Decode hardware address units independently, rather than mirroring
            # a magic register value. Old >>20 encoding points to wrong RAM.
            assert (self.regs[0x10001380]&0xfffff)<<16==0x7e000000,'MCU firmware maps to wrong physical RAM'
            assert (self.regs[0x10001388]&0xfffff)<<16==0x10000000,'Peripheral remap must use 64 KiB units'
            assert self.radio_regs[0x18002504]==0xf0170000 and self.radio_regs[0x18002508]==0xf02a0000
            if self.mcu_scenario=='release-drop':return
        return super().reg_write(address,size,value)
    def radio(self,address,size):
        if address in self.radio_regs or address in (0x18002600,0x18007104):
            assert size==4 and self.regs[0x10006304]&31==13
            running=not(self.regs[0x10007018]&0x1000) and bool(self.radio_regs[0x1800701c]&0x80)
            if address==0x18002600:
                if self.mcu_scenario=='stale-ready':return 0x1d1e
                if running:
                    self.com_reads+=1
                    self.ever_started=True
                    if not self.mcu_memory_written:
                        self.uc.mem_write(0x7e400000,b'MCU!');self.mcu_memory_written=True
                    return 0x1234 if self.mcu_scenario=='idle-timeout' or (self.mcu_scenario=='late-ready' and self.com_reads<60) else 0x1d1e
                return 0
            if address==0x18007104:return 0xf0001234 if running else 0
            return self.radio_regs[address]
        return super().radio(address,size)
    def forbidden(self,uc,off,size,value,user):
        address=0x18000000+off
        assert size==4 and address in self.radio_regs and self.regs[0x10006304]&31==13,'Unexpected radio write'
        mask=self.masks[address]
        assert (value&~mask)==(self.radio_saved[address]&~mask)
        assert self.regs[0x10007018]&0x1000 or address==0x1800701c,'Changing startup registers while MCU is running'
        self.mcu_writes.append((address,value))
        if self.mcu_scenario=='config-drop' and address==0x180c1200 and value&0xffff==0x708:return
        self.radio_regs[address]=value
    def verify(self,entered):
        super().verify(entered)
        assert self.radio_regs==self.radio_saved,'MCU startup registers not restored'
        assert self.regs[0x10007018]==self.saved[0x10007018]
