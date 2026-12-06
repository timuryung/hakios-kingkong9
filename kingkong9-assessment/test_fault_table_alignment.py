"""Check TTBR root alignment independently of the full XNU integration run."""
import struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'.tools/probe-tests'))
from checkpoint_fault_model import translate,data_fault
class CPU:
    def __init__(self,bits,root,asid=0):
        self.regs={(3,0,2,0,2):(64-bits)|((64-39)<<16)|(2<<30),
                   (3,0,2,0,0):root|(asid<<48),(3,0,2,0,1):0x8000}
        self.words={}
    def cpr_read(self,*r):return self.regs[r]
    def mem_read(self,a,n):assert n==8;return struct.pack('<Q',self.words.get(a,0))
for bits,root in [(38,0x5800),(38,0x5000),(39,0x5000)]:
    cpu=CPU(bits,root,4);va=0x1000058e8
    cpu.words[root+4*8]=0x7003;cpu.words[0x7000]=0x9003
    cpu.words[0x9000+5*8]=0xa403
    address,level,walk=translate(cpu,va)
    assert address==0xa8e8 and level is None and walk[0]['table']==root
    print(bits,hex(root),'PASS')
cpu=CPU(38,0x5800,4)
cpu.words.update({0x5820:0x7003,0x7000:0x9003,0x9098:0xa403})
assert data_fault(cpu,0x100013ff1,15) is None
assert data_fault(cpu,0x100013ff1,16)[:3]==(0x100014000,7,3)
cpu.words[0x90a0]=0xb003
assert data_fault(cpu,0x100013ff1,16)[:3]==(0x100014000,11,3)
cpu.words[0x90a0]=0xb403
assert data_fault(cpu,0x100013ff1,16) is None
print('Cross-page pair: translation/access-flag/valid PASS')
