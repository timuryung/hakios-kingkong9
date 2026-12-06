"""Independent read-only connectivity snapshot fixture; all other MMIO forbidden."""
from checkpoint_gpu_pmic_model import GpuPmicModel

class WifiStateModel(GpuPmicModel):
    def __init__(self,uc,scenario='success'):
        self.scenario=scenario;self.status=1<<15;self.commands=[];self.clears=0;self.reg=None
        self.values={0xa:0x6630,0x1c58:0,0x1c66:0,0x1d1c:0,0x1d2a:0,
                     0x1d2c:0,0x1d88:0,0x1d96:0,0x1e28:0x100,0x1e8c:0}
        if scenario=='foreign-busy':self.status|=12
        if scenario=='uninitialized':self.status=0
        if scenario=='wrong-chip':self.values[0xa]=0x6358
        self.always={0x1000616c:0xf83a1bc1,0x10006170:0xf83a1bc1,0x10006304:0x1112,
            0x10001220:0,0x10001228:0xe60c1806,0x10001250:0,0x10001258:0x11df0400,
            0x10001380:0x7e00,0x10001388:0,0x10001398:0,0x1000139c:0,0x10001f00:0}
        self.always_reads=[]
        uc.mmio_map(0x10026000,4096,self.read,None,self.write,None)
        uc.mmio_map(0x18000000,0x100000,self.forbidden,None,self.forbidden,None)
        for base in (0x10006000,0x10001000):
            def read(uc,off,size,user,base=base):
                address=base+off
                assert size==4 and address in self.always,('Unexpected connectivity read',hex(address),size)
                self.always_reads.append(address)
                return self.always[address]
            uc.mmio_map(base,4096,read,None,self.forbidden,None)
    def forbidden(self,*args):
        raise AssertionError('Connectivity power writes or radio-aperture accesses are forbidden')
    def verify(self,entered):
        assert self.always_reads==(list(self.always) if entered else [])
        if not entered:assert not self.commands and not self.clears
        elif self.scenario=='success':assert self.commands==list(self.values) and self.clears==10 and self.status==1<<15
        elif self.scenario in ('foreign-busy','uninitialized'):assert not self.commands and not self.clears
        elif self.scenario in ('invalid','wrong-chip'):assert self.commands==[0xa] and self.clears==1
        elif self.scenario=='timeout':assert self.commands==[0xa] and not self.clears
        else:raise AssertionError(self.scenario)
