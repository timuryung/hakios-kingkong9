"""MT6789 power handshake model. All registers outside its whitelist fault.

Initial SPM/PLL/clock/PMIC values come from the recovered native snapshots.
GPU register values/handshakes are synthetic, never hardware proof.
"""
import json
from pathlib import Path
from builder_context import fixture
from checkpoint_gpu_pmic_model import GpuPmicModel
P=Path(__file__).resolve().parent/'xnu-bringup'
class GpuPowerModel:
    def __init__(self,uc,scenario='success',jobs=None,keys=None):
        self.jobs=jobs
        self.ufs=None
        self.scenario=scenario;self.writes=[];self.reads=[];self.gpu_reads=[]
        power=json.loads(fixture('gpu-power.json',P/'checkpoint-20-avb-gpu-state-v1/gpu-power-snapshot.json').read_text())
        rails=json.loads(fixture('gpu-rails.json',P/'checkpoint-20-avb-gpu-rails-v1/gpu-rail-snapshot.json').read_text())
        self.regs={r['base']+r['offset']:r['value'] for r in power['registers']}
        self.regs[0x10000050]=rails['clock_selection']
        self.before=dict(self.regs)
        self.mfg={0:1,0x20:0x10,0x24:2,0xb0:0x710,0xb4:0,0xf60:0x20}
        self.mfg_before=dict(self.mfg)
        self.pmic=GpuPmicModel.__new__(GpuPmicModel)
        self.pmic.scenario='success';self.pmic.status=1<<15;self.pmic.commands=[];self.pmic.clears=0;self.pmic.reg=None;self.pmic.reads=0
        self.pmic.values={r['register']:r['value'] for r in rails['registers']}
        if scenario=='rail-off':self.pmic.values[0x1508]=0
        if scenario=='low-voltage':self.pmic.values[0x1526]=0
        if scenario=='pll-wrong':self.regs[0x1000c26c]=0
        if scenario=='already-powered':self.regs[0x1000616c]|=4
        self.initial=dict(self.regs)
        self.pmic_owner=self.pmic;self.keys=keys
        uc.mmio_map(0x10026000,4096,self.pmic_read,None,self.pmic_write,None)
        for base in (0x10000000,0x10001000,0x10006000,0x1000c000,0x13fbf000,0x13000000):
            uc.mmio_map(base,0x4000 if base==0x13000000 else 4096,self.read,base,self.write,base)
    def pmic_read(self,uc,off,size,user):return self.pmic_owner.read(uc,off,size,user)
    def pmic_write(self,uc,off,size,value,user):
        if off==0x880:
            assert self.pmic_owner.status&14==0,'GPU/button PMIC transactions overlap'
            self.pmic_owner=self.keys if value==0x28 and self.keys else self.pmic
        self.pmic_owner.write(uc,off,size,value,user)
    def read(self,uc,off,size,base):
        a=base+off;assert size==4
        self.reads.append(a)
        if base==0x13fbf000:
            assert self.regs[0x1000616c]&0x3c==0x3c and off in self.mfg,'Unpowered/unknown MFG read'
            return self.mfg[off]
        if base==0x13000000:
            assert self.regs[0x1000616c]&0x3c==0x3c and self.regs[0x10006170]&0x3c==0x3c
            assert self.regs[0x10000050]&0x870000==0x40000 and not self.mfg[0]&1,'GPU read before clocks'
            self.gpu_reads.append(off)
            values={0:0x90930010,0x100:5,0x14:0x2830,0x110:1,0x120:1}
            if self.jobs and off not in values:return self.jobs.read(off)
            assert off in values,'Unexpected GPU register read'
            return 0 if self.scenario=='wrong-gpu' and off==0 else values[off]
        assert a in self.regs,('Unknown register read',hex(a))
        return self.regs[a]
    def write(self,uc,off,size,value,base):
        assert size==4;self.writes.append((base+off,value))
        if base==0x13000000 and self.jobs:
            assert self.regs[0x1000616c]&0x3c==0x3c and not self.mfg[0]&1
            return self.jobs.write(off,value)
        if base==0x10006000:
            assert off in (0x308,0x30c,0x310,0x314),'Only GPU domains may be written'
            a=base+off;old=self.regs[a];d=(off-0x308)//4;bit=1<<(d+2)
            assert not (old^value)&~0x11f,'Unrelated SPM fields changed'
            v=(value&~4096)|(4096 if value&256 else 0)
            if self.scenario=='sram-on-'+str(d) and not value&256:v|=4096
            self.regs[a]=v
            on=value&12==12
            if self.scenario=='power-on-'+str(d) and on:on=False
            for status in (0x1000616c,0x10006170):
                self.regs[status]=(self.regs[status]&~bit)|(bit if on else 0)
            return
        if base==0x10001000:
            if self.ufs and any(base+off==a for a,v in self.ufs.reset_sequence):
                return self.ufs.reset_write(uc,off,size,value,None)
            banks={0x2a0:(0x220,0x228,3<<21,True),0x2a4:(0x220,0x228,3<<21,False),
                   0x2a8:(0x250,0x258,1<<21,True),0x2ac:(0x250,0x258,1<<21,False),
                   0x714:(0x710,0x724,0xe0,True),0x718:(0x710,0x724,0xe0,False)}
            assert off in banks
            req,ack,mask,setting=banks[off];assert not value&~mask,'Other domain bus bits changed'
            for r in (req,ack):
                if setting:self.regs[base+r]|=value
                else:self.regs[base+r]&=~value
            return
        if base==0x10000000:
            if off==4:assert value==1<<18;return
            assert off in (0x54,0x58) and not value&~0x870000,'Other clock fields changed'
            if off==0x54:self.regs[base+0x50]|=value
            else:self.regs[base+0x50]&=~value
            return
        if base==0x13fbf000:
            assert self.regs[0x1000616c]&0x3c==0x3c,'Unpowered MFG write'
            if off in (4,8):
                assert value==1
                if off==4:self.mfg[0]|=1
                else:self.mfg[0]&=~1
            else:
                assert off in self.mfg and off!=0
                masks={0x20:0xf<<22,0x24:1,0xb0:0x80700,0xb4:16,0xf60:1}
                assert not (self.mfg[off]^value)&~masks[off],'Unrelated MFG fields changed'
                self.mfg[off]=value
            return
        raise AssertionError(('Forbidden MMIO write',hex(base+off),hex(value)))
    def verify(self,ran):
        if not ran:assert not self.writes and not self.pmic.commands;return
        assert self.pmic.status==1<<15 and len(self.pmic.commands)==self.pmic.clears
        # Bus ACK bits are derived hardware status, not writable configuration.
        for a,v in self.initial.items():
            if a not in (0x10001228,0x10001258,0x10001724):assert self.regs[a]==v,(hex(a),hex(self.regs[a]),hex(v))
        assert self.mfg==self.mfg_before
        if self.scenario in ('rail-off','low-voltage','pll-wrong','already-powered'):assert not self.writes and not self.gpu_reads
        if self.scenario=='success':assert self.gpu_reads[:5]==[0,0x100,0x14,0x110,0x120]
        if self.jobs:self.jobs.verify(self.scenario=='success')
