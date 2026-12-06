"""Strict initialization-only GIC fixture. Does NOT simulate interrupt delivery.

Measured ID/control registers seed the fixture; unmeasured priority, pending,
and CPU-interface values are explicit synthetic sentinels. Unlisted accesses
fail instead of silently granting access to arbitrary peripheral registers.
"""
from unicorn import UC_HOOK_INSN
from unicorn.arm64_const import UC_ARM64_INS_MRS, UC_ARM64_INS_MSR, UC_ARM64_REG_PC

class InitGic:
    def __init__(self, uc, cfg, measured):
        self.events = []
        self.display_counter = 0 if 'PROBE_FB_BASE' in cfg else None
        self.regs = {
            ('d',0,4): measured['GICD_CTLR'], ('d',4,4): measured['TYPER'],
            ('d',8,4): measured['IIDR'], ('r',8,8): measured['GICR0_TYPER'],
            ('r',0x14,4): measured['WAKER'], ('r',0x10080,4): measured['GICR0_IGROUPR'],
            ('r',0x10d00,4): measured['IGRPMODR'], ('r',0x10100,4): measured['ISENABLER'],
            ('r',0x10200,4): 0x10000, ('r',0x1041b,1): 0x80,
        }
        # (op0, op1, CRn, CRm, op2), as encoded by the AArch64 assembler.
        self.sys = {(3,0,12,12,5):7, (3,0,4,6,0):0xf0, (3,0,12,12,3):3,
                    (3,0,12,12,7):1, (3,0,12,9,0):0}
        self.before = dict(self.regs); self.sys_before = dict(self.sys)
        for kind, prefix in [('d','PROBE_GICD'),('r','PROBE_GICR')]:
            uc.mmio_map(cfg[prefix],cfg[prefix+'_SIZE'],self.read,kind,self.write,kind)
        uc.hook_add(UC_HOOK_INSN,self.mrs,aux1=UC_ARM64_INS_MRS)
        uc.hook_add(UC_HOOK_INSN,self.msr,aux1=UC_ARM64_INS_MSR)

    def read(self, uc, offset, size, kind):
        key=(kind,offset,size)
        # Unicorn may split an architectural 64-bit MMIO read into two words.
        if kind=='r' and size==4 and offset in (8,12):
            return (self.regs[('r',8,8)] >> (32 if offset==12 else 0)) & 0xffffffff
        assert key in self.regs, ('unmodeled GIC read',key)
        return self.regs[key]

    def write(self, uc, offset, size, value, kind):
        key=(kind,offset,size)
        self.events.append({'block':kind,'offset':offset,'size':size,'value':value})
        if kind=='r' and size==4 and offset in (0x10100,0x10180,0x10280):
            assert value == 1<<27, ('write outside virtual timer PPI',key,value)
            target=('r',0x10200 if offset==0x10280 else 0x10100,4)
            if offset==0x10100: self.regs[target] |= value
            else: self.regs[target] &= ~value
        else:
            assert key in {('d',0,4),('r',0x14,4),('r',0x10080,4),('r',0x10d00,4),('r',0x1041b,1)}, ('unmodeled GIC write',key)
            self.regs[key]=value

    def mrs(self, uc, reg, cp, user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        if self.display_counter is not None and key==(3,3,14,0,1):
            # Only the diagnostic hold uses CNTPCT: advance a synthetic second
            # per read so the test executes its real delay loop without waiting.
            self.display_counter+=uc.cpr_read(3,3,14,0,0)
            uc.reg_write(reg,self.display_counter)
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
            return 1
        if key[:3]==(3,3,14) or key==(3,0,14,1,0):
            self.events.append({'timer_read':list(key),'value':uc.cpr_read(*key)})
        if key not in self.sys: return 0
        uc.reg_write(reg,self.sys[key])
        # Unicorn 2.1.4 with CPU TLB leaves PC at a skipped system instruction.
        uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
        return 1

    def msr(self, uc, reg, cp, user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        if key[:3]==(3,3,14) or key==(3,0,14,1,0):
            self.events.append({'timer_write':list(key),'value':uc.reg_read(reg)})
        if key==(3,3,14,3,2):
            # Unicorn 2.1.4 executes this MSR without updating CNTV_CVAL.
            # Reproduced with a standalone MSR/MRS pair, without any hooks.
            # Model the architectural register write via the register API.
            uc.cpr_write(*key,uc.reg_read(reg))
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
            return 1
        if key not in self.sys: return 0
        value=uc.reg_read(reg)
        self.events.append({'system_register':list(key),'value':value})
        self.sys[key]=value
        uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
        return 1

    def verify_restored(self):
        assert self.regs == self.before, ('GIC MMIO not restored',self.regs,self.before)
        assert self.sys == self.sys_before, ('GIC CPU interface not restored',self.sys,self.sys_before)
