"""Minimal native Unicorn 2.1.4 CNTV_CVAL write defect; no hooks or MMIO.

Diagnostic only. The checkpoint fixture models this single architectural write
through cpr_write; all other timer accesses execute natively. Hardware read-back
checks in the loader separately verify that real restoration succeeded.
"""
import json,struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'.tools/probe-tests'))
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_TLB_CPU
from unicorn.arm64_const import *
u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
u.ctl_set_cpu_model(UC_CPU_ARM64_MAX); u.ctl_set_tlb_mode(UC_TLB_CPU)
u.mem_map(0x1000,4096)
u.mem_write(0x1000,struct.pack('<II',0xd51be340,0xd53be341)) # MSR/MRS CNTV_CVAL_EL0
u.reg_write(UC_ARM64_REG_PSTATE,0x3c5)
u.cpr_write(3,6,1,1,0,1025); u.cpr_write(3,4,1,1,0,1<<31)
u.cpr_write(3,0,1,0,0,0)
value=0x7fffffff12345678
u.reg_write(UC_ARM64_REG_X0,value)
u.emu_start(0x1000,0x1008,count=2)
result={'requested':value,'read_back':u.reg_read(UC_ARM64_REG_X1),
        'register_api_value':u.cpr_read(3,3,14,3,2),'pc':u.reg_read(UC_ARM64_REG_PC),
        'hooks_installed':False}
assert result['pc']==0x1008
result['native_write_mismatch']=result['read_back']!=value
print(json.dumps(result,indent=2))
