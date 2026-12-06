"""MT6789 domain fixture: enforce reset, rails, clock, protection and shutdown.
No radio writes, firmware or DMA are ever allowed. Uses the supply fixture for
the independently modeled SWINF2 transactions and regulator ordering.
"""
from checkpoint_wifi_supplies_model import WifiSuppliesModel
class WifiPowerModel(WifiSuppliesModel):
    def __init__(self,uc,scenario='success',power_scenario='success'):
        super().__init__(uc,scenario)
        self.power_scenario=power_scenario;self.values[0x788]=0x4e1d;self.original=dict(self.values)
        self.regs={0x10006000:0x10,0x10006304:0x12,0x10007018:0x40,
                   0x10005460:0x88888888,0x10005470:0x88,0x11ea0010:0xc0000007,
                   0x100010c8:0xf1234567,0x10001220:0,0x10001250:0}
        self.saved=dict(self.regs);self.mmio_writes=[];self.radio_reads=[];self.xo_writes=[]
        self.release_count=0;self.restoring=False;self.hook_seen=False
        for base,size in ((0x10006000,4096),(0x10001000,4096),(0x18000000,0x100000)):
            uc.mem_unmap(base,size)
        for base in (0x10006000,0x10001000,0x10007000,0x10005000,0x11ea0000):
            def read(uc,off,size,user,base=base):return self.reg_read(base+off,size)
            def write(uc,off,size,value,user,base=base):self.reg_write(base+off,size,value)
            uc.mmio_map(base,4096,read,None,write,None)
        def read_radio(uc,off,size,user):return self.radio(0x18000000+off,size)
        uc.mmio_map(0x18000000,0x100000,read_radio,None,self.forbidden,None)
    def write(self,uc,off,size,value,user):
        if off==0x880 and value==((1<<29)|0x788):
            assert size==4 and self.status==1<<15 and self.data is not None
            assert (self.data&~0x38)==(self.original[0x788]&~0x38)
            self.xo_writes.append(self.data)
            if not(self.power_scenario=='xo-drop' and len(self.xo_writes)==1):self.values[0x788]=self.data
            self.data=None;return
        return super().write(uc,off,size,value,user)
    def reg_read(self,address,size):
        assert size==4
        self.touched=True
        if address in (0x1000616c,0x10006170):
            on=self.regs[0x10006304]&12==12
            fail=self.power_scenario==('primary-timeout' if address==0x1000616c else 'secondary-timeout')
            return 0xf83a1bc1 | (2 if ((on and not fail) or self.scenario=='domain-on') else 0)
        if address in (0x10001228,0x10001258):
            en=self.regs[0x10001220 if address==0x10001228 else 0x10001250]
            off=self.regs[0x10006304]&12!=12
            result=en | ((0x40000 if address==0x10001228 else 0x400) if off else 0)
            if not self.restoring and self.power_scenario.startswith('release-'):
                n=int(self.power_scenario.split('-')[1]);bits=[0x400,0x4000,0x40000,0x2000]
                if self.release_count>=n+1 and address==(0x10001258 if n==0 else 0x10001228):result|=bits[n]
            return result
        assert address in self.regs,('Unexpected domain read',hex(address))
        if address==0x10006000:self.hook_seen=True
        return self.regs[address]
    def reg_write(self,address,size,value):
        assert size==4
        self.mmio_writes.append((address,value))
        if address in (0x100012a0,0x100012a4,0x100012a8,0x100012ac):
            bank=address>=0x100012a8;mask=0x400 if bank else 0x46000
            assert not(value&~mask)
            target=0x10001250 if bank else 0x10001220
            is_set=address in (0x100012a0,0x100012a8)
            if is_set:
                self.restoring=True;self.regs[target]|=value
            else:
                if not self.restoring:
                    assert self.regs[0x10006304]&0x1f==0xd and self.regs[0x10007018]&0x1000
                    self.release_count+=1
                self.regs[target]&=~value
            return
        if address in (0x100010c0,0x100010c4):
            assert value==1<<28
            if address==0x100010c0:self.regs[0x100010c8]|=value
            elif self.power_scenario!='clock-drop' or self.restoring:self.regs[0x100010c8]&=~value
            return
        if address==0x10006000:
            assert value>>16==0xb16;self.regs[address]=value&0xffff;return
        if address==0x10007018:
            assert value>>24==0x88 and (value&0xffefff)==(self.saved[address]&0xffefff)
            if self.power_scenario=='reset-drop' and not self.restoring:return
            self.regs[address]=value&0xffffff;return
        if address==0x10006304:
            assert (value&~31)==(self.saved[address]&~31)
            if value&12:
                assert self.values[0x1c58]&1 and self.values[0x1d1c]&1
                assert self.values[0x788]&0x38==0x20
                assert self.regs[0x10007018]&0x1000
            if self.release_count and (value&12)!=12:
                assert self.regs[0x10001220]&0x46000==0x46000 and self.regs[0x10001250]&0x400
            self.regs[address]=value;return
        masks={0x10005460:0x77777770,0x10005470:0x77,0x11ea0010:0x3ffffff8}
        assert address in masks and (value&~masks[address])==(self.saved[address]&~masks[address])
        if self.power_scenario=='pinmux-drop' and address==0x10005470 and not self.restoring:return
        self.regs[address]=value
    def radio(self,address,size):
        assert size==4 and address in (0x180b1010,0x180b101c,0x18002000,0x18002004)
        assert self.regs[0x10006304]&0x1f==0xd and self.regs[0x10007018]&0x1000
        assert not self.regs[0x100010c8]&(1<<28)
        assert self.release_count==4 and not self.restoring
        assert self.values[0x1e28]&0x300==0x100 and self.values[0x788]&0x38==0x20
        self.radio_reads.append(address)
        if address==0x180b1010:return 0x1234 if self.power_scenario=='wrong-id' else 0x100c0000
        return 1 if address==0x180b101c else 0x8a00
    def verify(self,entered):
        super().verify(entered)
        assert self.regs==self.saved,('Domain/clock/pins/reset/protection not restored',self.regs,self.saved)
        assert self.values==self.original
        if not entered or self.scenario!='success':
            assert not self.mmio_writes and not self.radio_reads and not self.xo_writes
        elif self.power_scenario in ('success','wrong-id'):
            assert len(self.radio_reads)==4 and len(self.xo_writes)==2
        else:assert not self.radio_reads
