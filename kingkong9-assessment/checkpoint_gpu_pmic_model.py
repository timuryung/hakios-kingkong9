"""Independent SWINF2 read-only rail model. No PMIC writes are permitted."""
class GpuPmicModel:
    def __init__(self,uc,scenario='success'):
        self.scenario=scenario;self.status=1<<15;self.commands=[];self.clears=0;self.reg=None
        self.values={0xa:0x6630,0x1508:1,0x151e:12,0x1520:1,0x1526:12,
                     0x1bc8:1,0x1be2:40<<8,0x1be4:1,0x1bf4:40}
        if scenario=='foreign-busy':self.status|=12
        if scenario=='uninitialized':self.status=0
        uc.mmio_map(0x10026000,4096,self.read,None,self.write,None)
        uc.mmio_map(0x10000000,4096,self.top,None,self.forbidden,None)
    def read(self,uc,off,size,user):
        assert size==4 and off in (0x8a8,0x894)
        if off==0x8a8:return self.status
        assert self.status&14==12 and self.reg is not None
        return 0xffff if self.scenario=='invalid' else self.values[self.reg]
    def write(self,uc,off,size,value,user):
        assert size==4
        if off==0x880:
            assert value in self.values and self.status==1<<15,'Only idle, whitelisted PMIC read commands allowed'
            self.commands.append(value);self.reg=value
            self.status=(1<<15)|(2 if self.scenario=='timeout' else 12)
        else:
            assert off==0x8a4 and value==1 and self.status&14==12 and self.reg is not None
            self.status=1<<15;self.reg=None;self.clears+=1
    def top(self,uc,off,size,user):
        assert off==0x50 and size==4
        return 0x00800000
    def forbidden(self,*args):raise AssertionError('Clock writes forbidden in rail snapshot')
    def verify(self,entered):
        if not entered:assert not self.commands and not self.clears
        elif self.scenario=='success':
            assert self.commands==list(self.values) and self.clears==9 and self.status==1<<15
        elif self.scenario in ('foreign-busy','uninitialized'):assert not self.commands and not self.clears
        elif self.scenario=='invalid':assert self.commands==[0xa] and self.clears==1
        elif self.scenario=='timeout':assert self.commands==[0xa] and not self.clears
