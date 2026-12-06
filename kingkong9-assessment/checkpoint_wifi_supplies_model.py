"""Independent PMIC supply model: radio, clocks, DMA and SPM writes forbidden."""
class WifiSuppliesModel:
    def __init__(self,uc,scenario='success'):
        self.scenario=scenario;self.status=1<<15;self.reg=None;self.data=None
        self.values={0xa:0x6610,0x1d2a:0,0x1c58:0,0x1c5a:0x80,0x1c60:0x40,
                     0x1d1c:0,0x1d1e:0x100,0x1d24:0x200,0x1e28:0x30f}
        if scenario=='wrong-chip':self.values[0xa]=0x6630
        if scenario=='rails-on':self.values[0x1c58]=1
        if scenario=='foreign-busy':self.status|=12
        if scenario=='uninitialized':self.status=0
        self.original=dict(self.values);self.reads=[];self.writes=[];self.touched=False
        uc.mmio_map(0x10026000,4096,self.read,None,self.write,None)
        uc.mmio_map(0x10006000,4096,self.power,None,self.forbidden,None)
        uc.mmio_map(0x10001000,4096,self.forbidden,None,self.forbidden,None)
        uc.mmio_map(0x18000000,0x100000,self.forbidden,None,self.forbidden,None)
    def power(self,uc,off,size,user):
        assert size==4 and off in (0x16c,0x170)
        self.touched=True
        return 0xf83a1bc1 | (2 if self.scenario=='domain-on' else 0)
    def read(self,uc,off,size,user):
        assert size==4 and off in (0x894,0x8a8)
        if off==0x8a8:return self.status
        assert self.status&14==12 and self.reg is not None
        if self.reg in (0x1c66,0x1d2c):
            enable=0x1c58 if self.reg==0x1c66 else 0x1d1c
            return 0x8000 if self.values[enable]&1 and self.scenario!='rail-status-off' else 0
        return self.values[self.reg]
    def write(self,uc,off,size,value,user):
        assert size==4
        if off==0x884:
            assert self.status==1<<15 and value<=0xffff and self.data is None
            self.data=value;return
        if off==0x8a4:
            assert value==1 and self.status&14==12 and self.reg is not None
            self.status=1<<15;self.reg=None;return
        assert off==0x880 and self.status==1<<15
        if value&(1<<29):
            reg=value^(1<<29)
            masks={0x1c58:3,0x1c5a:3,0x1c60:3,0x1d1c:3,0x1d1e:3,0x1d24:3,0x1e28:0x300}
            assert reg in masks and self.data is not None
            assert (self.data&~masks[reg])==(self.original[reg]&~masks[reg]),'Unrelated PMIC bits changed'
            if reg==0x1d1c and self.data&1:
                assert self.values[0x1e28]&0x300==0x100,'VCN33 enabled without 3.3 V selector'
                assert self.values[0x1c58]&1,'VCN33 enabled before VCN18'
            if reg==0x1e28:assert not self.values[0x1d1c]&1,'Changing voltage on enabled rail'
            if reg==0x1c58 and not self.data&1:assert not self.values[0x1d1c]&1
            self.writes.append((reg,self.data))
            drop=self.scenario.startswith('drop-') and len(self.writes)==int(self.scenario[5:])
            if not drop:self.values[reg]=self.data
            self.data=None
        else:
            assert value in (*self.values,0x1c66,0x1d2c) and self.data is None
            self.reg=value;self.reads.append(value)
            self.status=(1<<15)|(2 if self.scenario=='read-timeout' else 12)
    def forbidden(self,*args):raise AssertionError('Radio/clock/DMA/SPM access forbidden during supply-only test')
    def verify(self,entered):
        assert self.values==self.original,'Supply configuration not restored'
        if not entered:assert not self.touched and not self.writes and not self.reads
        elif self.scenario in ('success','rail-status-off'):
            assert len(self.writes)==14 and self.status==1<<15
        elif self.scenario.startswith('drop-'):
            assert len(self.writes)==int(self.scenario[5:])+7 and self.status==1<<15
        else:assert not self.writes
