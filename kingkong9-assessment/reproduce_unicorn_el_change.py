"""Isolate stale cached EL after Unicorn 2.1.4's PSTATE register API."""
import json,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import *
from unicorn.arm64_const import *
results=[]
for refresh in (False,True):
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
    u.mem_map(0x1000,4096)
    u.mem_write(0x1000,struct.pack('<II',0xd503201f,0xd5384240)) # nop; mrs x0, CurrentEL
    u.cpr_write(3,4,1,1,0,1<<31);u.cpr_write(3,6,1,1,0,(1<<10)|1)
    u.reg_write(UC_ARM64_REG_PSTATE,0)
    u.cpr_write(3,0,5,2,0,0) # Rebuild flags for the initial EL0.
    u.emu_start(0x1000,0x1004,count=1)
    u.reg_write(UC_ARM64_REG_PSTATE,0x3c5)
    if refresh:u.cpr_write(3,0,5,2,0,0)
    error=None
    try:u.emu_start(0x1004,0x1008,count=1)
    except UcError as e:error=str(e)
    results.append({'refresh_via_cp_reg':refresh,'error':error,'current_el_result':u.reg_read(UC_ARM64_REG_X0)})
assert results[0]['error'] and results[1]['error'] is None and results[1]['current_el_result']==4,results
out=ROOT/'kingkong9-assessment/xnu-bringup/unicorn-el-change-reproduction.json'
out.write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(results,indent=2))
