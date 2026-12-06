"""Two-event GIC/virtual-timer fixture, optionally entering XNU's IRQ vector.

All SPI enable bits are synthetic sentinels. Exercise both architectural EOI
modes and refusal/timeouts. Exception entry is an explicit model; XNU handles
and returns from it as guest code. Hardware results are required separately.
"""
from checkpoint_gic_model import InitGic
from unicorn.arm64_const import UC_ARM64_REG_PC,UC_ARM64_REG_PSTATE,UC_ARM64_REG_SP,UC_ARM64_REG_SP_EL0,UC_ARM64_REG_SP_EL1

class PollTimerGic(InitGic):
    CTLR=(3,0,12,12,4)
    IAR=(3,0,12,12,0)
    HPPIR=(3,0,12,12,2)
    EOIR=(3,0,12,12,1)
    DIR=(3,0,12,11,1)
    VCT=(3,3,14,0,2)
    VCTL=(3,3,14,3,1)
    VCVAL=(3,3,14,3,2)
    VTVAL=(3,3,14,3,0)
    BIT=1<<27

    def __init__(self,uc,cfg,measured,split=True,missing=False,irq=False):
        super().__init__(uc,cfg,measured)
        self.counter=0; self.acks=0; self.eois=0; self.deactivations=0
        self.counter_step=1000
        self.missing=missing; self.priority_active=False
        self.irq=irq; self.injections=0; self.queued_irq=None
        self.expected_events=None if cfg['PROBE_CHECKPOINT'] in (51,52,53,54) else 2 if cfg['PROBE_CHECKPOINT'] in (27,28,29) and not missing else 0
        self.regs[('r',0,4)]=0
        self.regs[('r',0x10300,4)]=0
        self.banks=(measured['TYPER']&31)+1
        for i in range(1,self.banks):
            self.regs[('d',0x100+4*i,4)]=0xa5000100|i
        self.sys[self.CTLR]=0x460|(2 if split else 0)
        self.before=dict(self.regs); self.sys_before=dict(self.sys)

    def pending(self,uc):
        return (not self.missing and uc.cpr_read(*self.VCTL)&3==1 and
                self.counter>=uc.cpr_read(*self.VCVAL) and
                self.regs[('r',0x10100,4)]&self.BIT and
                self.regs[('r',0x10080,4)]&self.BIT and
                self.sys[(3,0,12,12,7)]&1 and
                self.regs[('d',0,4)]&2 and
                self.sys[(3,0,4,6,0)]>self.regs[('r',0x1041b,1)] and
                not self.regs[('r',0x10300,4)]&self.BIT)

    def write(self,uc,offset,size,value,kind):
        if kind=='r' and size==4 and offset==0x10380:
            assert value==self.BIT
            self.events.append({'block':kind,'offset':offset,'size':size,'value':value})
            self.regs[('r',0x10300,4)]&=~value
            return
        if kind=='r' and size==4 and offset in (0x10100,0x10180):
            self.events.append({'block':kind,'offset':offset,'size':size,'value':value})
            if offset==0x10100: self.regs[('r',0x10100,4)]|=value
            else: self.regs[('r',0x10100,4)]&=~value
            return
        if kind=='d' and size==4 and (0x104<=offset<0x100+self.banks*4 or 0x184<=offset<0x180+self.banks*4):
            self.events.append({'block':kind,'offset':offset,'size':size,'value':value})
            key=('d',offset if offset<0x180 else offset-0x80,4)
            assert key in self.regs
            if offset<0x180: self.regs[key]|=value
            else: self.regs[key]&=~value
            return
        return super().write(uc,offset,size,value,kind)

    def mrs(self,uc,reg,cp,user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        if key==self.VCT:
            self.counter+=self.counter_step
            value=self.counter
        elif key in (self.IAR,self.HPPIR):
            value=27 if self.pending(uc) else 1023
            if key==self.IAR and value==27:
                assert not self.priority_active
                self.priority_active=True; self.acks+=1
                self.regs[('r',0x10300,4)]|=self.BIT
            self.events.append({'read':list(key),'value':value})
        elif key==self.VCTL:
            value=uc.cpr_read(*key)&3
            if value&1 and self.counter>=uc.cpr_read(*self.VCVAL): value|=4
        elif key==self.VTVAL:
            value=(uc.cpr_read(*self.VCVAL)-self.counter)&0xffffffff
        else: return super().mrs(uc,reg,cp,user)
        uc.reg_write(reg,value)
        uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
        if self.irq and key==self.VCT and self.pending(uc):
            state=uc.reg_read(UC_ARM64_REG_PSTATE)
            if not state&0x80:
                # Explicit architectural exception-entry fixture. XNU's vector,
                # saved-state handling, sleh_irq and ERET execute as guest code.
                assert state&0xf==4, ('IRQ test requires kernel SP0',hex(state))
                resume=uc.reg_read(UC_ARM64_REG_PC)
                vector=uc.cpr_read(3,0,12,0,0)+0x80
                self.queued_irq=(state,resume,vector)
                # End the translated block before changing exception state.
                uc.emu_stop()
        return 1

    def deliver_queued_irq(self,uc):
        if self.queued_irq is None: return False
        state,resume,vector=self.queued_irq; self.queued_irq=None
        uc.cpr_write(3,0,4,0,0,state) # SPSR_EL1
        uc.cpr_write(3,0,4,0,1,resume) # ELR_EL1
        handler_state=(state&~(0x1f|(1<<21)))|0x3c5
        if not uc.cpr_read(3,0,1,0,0)&(1<<23): handler_state|=1<<22 # PAN
        # PSTATE register API does not bank SP. Model the hardware transition
        # explicitly; native SPSel/ERET instructions perform subsequent changes.
        thread_sp=uc.reg_read(UC_ARM64_REG_SP)
        exception_sp=uc.reg_read(UC_ARM64_REG_SP_EL1)
        assert exception_sp and not exception_sp&15
        uc.reg_write(UC_ARM64_REG_SP_EL0,thread_sp)
        uc.reg_write(UC_ARM64_REG_PSTATE,handler_state)
        uc.reg_write(UC_ARM64_REG_SP,exception_sp)
        uc.reg_write(UC_ARM64_REG_PC,vector)
        self.injections+=1
        self.events.append({'irq_exception_fixture':{'resume':resume,'spsr':state,'vector':vector,'thread_sp':thread_sp,'exception_sp':exception_sp}})
        return True

    def msr(self,uc,reg,cp,user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        if key==self.VTVAL:
            value=uc.reg_read(reg)&0xffffffff
            signed=value if value<0x80000000 else value-0x100000000
            uc.cpr_write(*self.VCVAL,(self.counter+signed)&0xffffffffffffffff)
            self.events.append({'timer_write':list(key),'value':value,'modeled':True})
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
            return 1
        if key==self.VCTL:
            # Native MSR leaves CNTV_CTL unchanged too; standalone reproduction
            # is in reproduce_unicorn_timer_controls.py. Keep real readback.
            value=uc.reg_read(reg)&3
            self.events.append({'timer_write':list(key),'value':value,'modeled':True})
            uc.cpr_write(*key,value)
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
            return 1
        if key in (self.EOIR,self.DIR):
            value=uc.reg_read(reg)
            assert value==27 and self.regs[('r',0x10300,4)]&self.BIT
            if key==self.EOIR:
                assert self.priority_active
                self.priority_active=False; self.eois+=1
                if not self.sys[self.CTLR]&2:
                    self.regs[('r',0x10300,4)]&=~self.BIT
                    self.deactivations+=1
            else:
                assert not self.priority_active and self.sys[self.CTLR]&2
                self.regs[('r',0x10300,4)]&=~self.BIT
                self.deactivations+=1
            self.events.append({'system_register':list(key),'value':value})
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_PC)+4)
            return 1
        return super().msr(uc,reg,cp,user)

    def verify_restored(self):
        super().verify_restored()
        assert not self.priority_active
        assert self.acks==self.eois==self.deactivations, (self.acks,self.eois,self.deactivations)
        if self.expected_events is not None: assert self.acks==self.expected_events
        if self.irq: assert self.injections==self.acks
