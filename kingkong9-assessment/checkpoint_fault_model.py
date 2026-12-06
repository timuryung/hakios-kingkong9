"""Deliver verified translation/access-flag faults; never fabricate guest pages.

Unicorn's CPU-TLB mode reports translation faults as UC_ERR_EXCEPTION rather
than taking the guest vector. Simple decoded loads/stores must have an invalid
descriptor or a cleared access flag; EL0 fetch translation faults are also
supported. The separate SVC fixture verifies the real trapping instruction.
"""
import struct
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
from capstone.arm64 import ARM64_OP_MEM,ARM64_OP_REG
from unicorn.arm64_const import *

def translate(uc,va):
    high=bool(va>>63)
    tcr=uc.cpr_read(3,0,2,0,2)
    bits=64-((tcr>>(16 if high else 0))&63)
    # This fixture implements the phone checkpoint's 4 KiB, L1-start tables.
    assert 30<bits<=39
    assert ((tcr>>30)&3)==2 if high else ((tcr>>14)&3)==0
    # The initial table may occupy less than a page. With T0SZ=26 the
    # L1 root has 256 entries (2 KiB); TTBR bit 11 is part of its address.
    # Subsequent tables still have 512 entries and require 4 KiB alignment.
    root_alignment=(1<<(bits-30))*8
    table=uc.cpr_read(3,0,2,0,1 if high else 0)&0x0000ffffffffffff&~(root_alignment-1)
    walk=[]
    for level,shift in ((1,30),(2,21),(3,12)):
        index=(va>>shift)&((1<<(bits-shift))-1 if level==1 else 511)
        descriptor=struct.unpack('<Q',uc.mem_read(table+index*8,8))[0]
        walk.append({'level':level,'table':table,'index':index,'descriptor':descriptor})
        if not descriptor&1: return None,level,walk
        if level==3 or descriptor&3==1:
            pa=(descriptor&0x0000fffffffff000&~((1<<shift)-1))|(va&((1<<shift)-1))
            return pa,None,walk
        table=descriptor&0x0000fffffffff000
    raise AssertionError('Invalid walk termination')

def enter_sync(uc,state,pc,far,syndrome):
    assert state&0xf in (0,4), 'Only EL0 and kernel SP0 faults are supported'
    thread_sp=uc.reg_read(UC_ARM64_REG_SP)
    exception_sp=uc.reg_read(UC_ARM64_REG_SP_EL1)
    assert exception_sp and exception_sp%16==0
    uc.cpr_write(3,0,4,0,0,state);uc.cpr_write(3,0,4,0,1,pc)
    uc.cpr_write(3,0,5,2,0,syndrome);uc.cpr_write(3,0,6,0,0,far)
    entry=(state&~(0x1f|(1<<21)))|0x3c5
    if not uc.cpr_read(3,0,1,0,0)&(1<<23): entry|=1<<22
    uc.reg_write(UC_ARM64_REG_SP_EL0,thread_sp)
    uc.reg_write(UC_ARM64_REG_PSTATE,entry)
    # Unicorn 2.1.4 PSTATE writes omit arm_rebuild_hflags; CP_REG writes call it.
    # Refresh the cached EL/MMU flags through the unchanged ESR after changing EL.
    uc.cpr_write(3,0,5,2,0,syndrome)
    uc.reg_write(UC_ARM64_REG_SP,exception_sp)
    uc.reg_write(UC_ARM64_REG_PC,uc.cpr_read(3,0,12,0,0)+(0x400 if state&0xf==0 else 0))

def data_fault(uc,address,size):
    # An unaligned pair may straddle a page: inspect every touched page,
    # including the second page even when the first is already mapped.
    for current in [address]+list(range((address+4096)&~4095,address+size,4096)):
        pa,level,walk=translate(uc,current)
        if pa is None:return current,4+level,level,walk
        if not walk[-1]['descriptor']&(1<<10):
            level=walk[-1]['level'];return current,8+level,level,walk
    return None

class TranslationFaults:
    def __init__(self):
        self.decoder=Cs(CS_ARCH_ARM64,CS_MODE_ARM);self.decoder.detail=True
        self.events=[];self.repeats={}

    def deliver(self,uc):
        pc=uc.reg_read(UC_ARM64_REG_PC);state=uc.reg_read(UC_ARM64_REG_PSTATE)
        if state&0xf not in (0,4): return False
        physical,level,walk=translate(uc,pc)
        if physical is None:
            if state&0xf!=0: return False
            syndrome=(0x20<<26)|(1<<25)|(4+level)
            key=(pc,pc,level);self.repeats[key]=self.repeats.get(key,0)+1
            assert self.repeats[key]<=3, ('Guest failed to resolve instruction fault',key)
            self.events.append({'pc':pc,'instruction':'EL0 instruction translation fault','address':pc,
                                'esr':syndrome,'page_walk':walk})
            enter_sync(uc,state,pc,pc,syndrome)
            return True
        ins=list(self.decoder.disasm(bytes(uc.mem_read(physical,4)),pc))
        if len(ins)!=1: return False
        ins=ins[0]
        reads={'ldr','ldur','ldrb','ldurb','ldrh','ldurh','ldrsw','ldp','ldnp'}
        writes={'str','stur','strb','sturb','strh','sturh','stp','stnp'}
        if ins.mnemonic not in reads|writes: return False
        operands=[op for op in ins.operands if op.type==ARM64_OP_MEM]
        if len(operands)!=1: return False
        op=operands[0];name=ins.reg_name(op.mem.base)
        if name=='sp': base=uc.reg_read(UC_ARM64_REG_SP)
        elif name.startswith('x') and name[1:].isdigit(): base=uc.reg_read(globals()['UC_ARM64_REG_'+name.upper()])
        else: return False
        address=(base+op.mem.disp)&0xffffffffffffffff
        if op.mem.index:
            index=ins.reg_name(op.mem.index)
            # Only plain 64-bit indexing is needed by init's byte scan.
            # Reject extension/shift forms until they have dedicated coverage.
            if not (index.startswith('x') and index[1:].isdigit()) or op.ext or op.shift.value:return False
            address=(address+uc.reg_read(globals()['UC_ARM64_REG_'+index.upper()]))&0xffffffffffffffff
        register_names=[ins.reg_name(o.reg) for o in ins.operands if o.type==ARM64_OP_REG]
        widths={'b':1,'h':2,'s':4,'w':4,'d':8,'x':8,'q':16}
        if not register_names or register_names[0][0] not in widths:return False
        size=widths[register_names[0][0]]
        if ins.mnemonic.endswith('b'):size=1
        elif ins.mnemonic.endswith('h'):size=2
        elif ins.mnemonic=='ldrsw':size=4
        if ins.mnemonic in ('ldp','ldnp','stp','stnp'):size*=2
        fault=data_fault(uc,address,size)
        if fault is None:
            print('Mapped-access exception',hex(pc),ins.mnemonic,ins.op_str,hex(address),size,flush=True)
            return False # No permission/MMIO/undefined-instruction emulation.
        address,fault_status,level,walk=fault
        key=(pc,address,level);self.repeats[key]=self.repeats.get(key,0)+1
        assert self.repeats[key]<=3, ('Guest failed to resolve translation fault',key)
        write=ins.mnemonic in writes
        syndrome=((0x24 if state&0xf==0 else 0x25)<<26)|(1<<25)|(int(write)<<6)|fault_status
        self.events.append({'pc':pc,'instruction':ins.mnemonic+' '+ins.op_str,'address':address,
                            'esr':syndrome,'page_walk':walk,'guest_resolves_fault':True})
        enter_sync(uc,state,pc,address,syndrome)
        return True

class UserExceptions:
    """Model EL0 SVC exception entry only after verifying the trapping opcode.

    The guest vector, syscall dispatcher and handlers execute normally.
    No return values, instructions or guest page tables are patched.
    """
    def __init__(self,uc,faults):
        from unicorn import UC_HOOK_INTR
        self.pending=None;self.events=[];self.faults=faults
        def interrupt(engine,number,user):
            assert self.pending is None
            self.pending=number
            engine.emu_stop()
        uc.hook_add(UC_HOOK_INTR,interrupt)

    def deliver(self,uc):
        if self.pending is None: return False
        number=self.pending;self.pending=None
        pc=uc.reg_read(UC_ARM64_REG_PC);state=uc.reg_read(UC_ARM64_REG_PSTATE)
        if number==2 and state&0xf==0:
            pa,level,walk=translate(uc,pc-4)
            assert pa is not None
            opcode=struct.unpack('<I',uc.mem_read(pa,4))[0]
            assert opcode==0xd4001001, ('Unexpected SVC opcode',hex(opcode))
            syscall=uc.reg_read(UC_ARM64_REG_X16)
            self.events.append({'pc':pc-4,'el':0,'svc_immediate':128,'syscall':syscall,
                                'x0':uc.reg_read(UC_ARM64_REG_X0)})
            enter_sync(uc,state,pc,0,(0x15<<26)|(1<<25)|0x80)
            return True
        assert self.faults.deliver(uc), ('Unhandled guest exception',number,hex(pc),hex(state))
        return True
