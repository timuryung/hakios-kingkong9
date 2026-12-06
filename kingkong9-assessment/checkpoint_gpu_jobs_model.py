"""Independent G57 job/MMU fixture: DMA confined to the linked loader scratch.
Not hardware evidence. Refuses unknown registers, pointers, descriptors or PTEs.
"""
import struct
class GpuJobsModel:
    def __init__(self,uc,ram,scenario,sparse_tests=False):
        self.uc=uc;self.ram=ram;self.scenario=scenario;self.resets=0;self.jobs=0;self.inflight=False
        self.sparse_tests=sparse_tests
        self.locked=False;self.flushes=0
        self.regs={a:0 for a in (0x20,0x140,0x150,0x160,0x1000,0x18a4,0x241c,0x2428)}
        self.config={}
    def read(self,off):
        assert off in self.regs,('Unknown GPU job read',hex(off))
        return self.regs[off]
    def write(self,off,value):
        if off in (0x28,0x1008,0x2008):assert value==0;return
        if off==0x24:self.regs[0x20]&=~value;return
        if off==0x1004:self.regs[0x1000]&=~value;return
        if off==0x2004:assert value==0xffffffff;return
        if off==0x30:
            assert value in (1,2);self.resets+=1
            if self.scenario!='reset-timeout':
                self.regs={a:0 for a in self.regs};self.regs[0x20]=256;self.inflight=False
            return
        if off in (0x1a0,0x180,0x190):
            assert self.resets and value=={0x1a0:1,0x180:5,0x190:1}[off]
            if self.scenario!='core-timeout':self.regs[off-0x40]=value
            return
        if off in (0x2400,0x2404,0x2408,0x240c,0x2410,0x2414,0x2430,0x2434):self.config[off]=value;return
        if off==0x2418:
            assert value in (1,2,5) and not self.inflight
            if value==2:
                assert self.config[0x2410]==34 and self.config[0x2414]==0 and not self.locked
                self.locked=True;return
            if value==5:
                assert self.locked;self.locked=False;self.flushes+=1;return
            assert self.config[0x2408]==self.config[0x240c]==0x88888888 and not self.config[0x2434]
            if self.scenario=='as-timeout':self.regs[0x2428]=1
            return
        if off in (0x18c0,0x18c4,0x18d0,0x18d4,0x18d8):self.config[off]=value;return
        assert off==0x18e0 and value==1,('Forbidden GPU job write',hex(off),value)
        assert [self.regs[a] for a in (0x140,0x150,0x160)]==[5,1,1]
        assert self.config[0x18d0]==5 and self.config[0x18d4]==0 and self.config[0x18d8]==0x83300
        ptr=self.config[0x18c0]|self.config[0x18c4]<<32
        mode=self.config[0x2430]
        native_kernel=self.scenario=='xnu'
        if native_kernel and self.jobs==0:
            assert 0x200000000<=ptr<0x300000000 and ptr%4096==0
            self.ram=ptr
        if self.jobs==0:assert mode==2 and ptr==self.ram
        else:
            expected_addresses=(0x100000,0x1000000,0x9071000,0x40001000,0x7fffff000) if native_kernel and self.sparse_tests else (0x100000,)
            assert 1<=self.jobs<=len(expected_addresses) and mode in (0x1000506,0x42000506) and ptr==expected_addresses[self.jobs-1]
            table=self.config[0x2400]|self.config[0x2404]<<32
            if native_kernel:
                assert self.flushes>=1,'G57 paged job submitted without explicit invalidation'
                seen=set();leaves=[]
                def walk(address,level,base):
                    assert 0x200000000<=address<0x300000000 and address%4096==0 and address not in seen
                    seen.add(address)
                    page=struct.unpack('<512Q',self.uc.mem_read(address,4096))
                    for index,entry in enumerate(page):
                        if not entry:continue
                        assert level or index<32,'GPU mapping exceeds the configured 35-bit address space'
                        assert entry&4095==(0x743 if level==2 else 3)
                        va=base|(index<<(30,21,12)[level])
                        if level==2:leaves.append((va,entry&~4095))
                        else:walk(entry&~4095,level+1,va)
                walk(table,0,0)
                assert leaves==[(ptr,self.ram)],'GPU self-test maps anything except its one private job page'
            else:
                assert table==self.ram+4096
                tables=struct.unpack('<1536Q',self.uc.mem_read(table,12288))
                expected=[0]*1536;expected[0]=(self.ram+8192)|3;expected[512]=(self.ram+12288)|3;expected[1024+256]=self.ram|0x743
                assert list(tables)==expected,'Unexpected GPU mappings'
        words=struct.unpack('<1024I',self.uc.mem_read(self.ram,4096))
        expected=[0]*1024;expected[4]=0x10004;expected[8]=(ptr+0x800)&0xffffffff;expected[9]=(ptr+0x800)>>32
        expected[10]=6;expected[12]=0xc0ffee01+(0 if native_kernel else self.jobs)
        if not native_kernel:expected[511]=0x13579bdf;expected[513]=0x2468ace0;expected[1023]=0x5aa55aa5
        assert list(words)==expected,'Unexpected v9 job descriptor or memory'
        self.jobs+=1;self.inflight=True
        if self.scenario=='job-timeout' or self.scenario=='second-timeout' and self.jobs==2:return
        if self.scenario=='mmu-fault':self.regs[0x241c]=0xc1;self.regs[0x1000]=0x20000;self.inflight=False;return
        value=0 if self.scenario=='wrong-value' else expected[12]
        self.uc.mem_write(self.ram+0x800,struct.pack('<I',value));self.uc.mem_write(self.ram,struct.pack('<I',1))
        self.regs[0x1000]=2;self.inflight=False
    def verify(self,ran):
        assert not self.inflight,'DMA not reset before Android return'
        if not ran:assert not self.resets and not self.jobs
        elif self.scenario=='success':assert self.jobs==2 and self.resets==2
        elif self.scenario=='handoff':assert self.jobs==0 and self.resets==1
        elif self.scenario=='xnu':assert (self.jobs,self.resets) in ((0,1),(6 if self.sparse_tests else 2,2))
        else:assert self.resets>=2
