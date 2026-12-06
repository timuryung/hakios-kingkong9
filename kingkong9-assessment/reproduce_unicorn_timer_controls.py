"""Reproduce native virtual-timer MSR omissions without hooks or MMIO."""
import json,struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'.tools/probe-tests'))
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_TLB_CPU
from unicorn.arm64_const import *
results=[]
for op2,name,value in [(1,'CNTV_CTL_EL0',1),(2,'CNTV_CVAL_EL0',123456789)]:
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    u.ctl_set_cpu_model(UC_CPU_ARM64_MAX);u.ctl_set_tlb_mode(UC_TLB_CPU)
    u.mem_map(0x1000,4096)
    u.mem_write(0x1000,struct.pack('<II',0xd51be300+(op2<<5),0xd53be301+(op2<<5)))
    u.reg_write(UC_ARM64_REG_PSTATE,0x3c5)
    u.cpr_write(3,6,1,1,0,1025);u.cpr_write(3,4,1,1,0,1<<31);u.cpr_write(3,0,1,0,0,0)
    u.cpr_write(3,3,14,3,op2,2);u.reg_write(UC_ARM64_REG_X0,value)
    u.emu_start(0x1000,0x1008,count=2)
    assert u.reg_read(UC_ARM64_REG_PC)==0x1008
    actual=u.reg_read(UC_ARM64_REG_X1)
    results.append({'register':name,'requested':value,'initial':2,'readback':actual,
                    'native_write_mismatch':actual!=value,'hooks_installed':False})
print(json.dumps(results,indent=2))
