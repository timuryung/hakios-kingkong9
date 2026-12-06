"""Strict host fixture: whitelist controller/UIC operations and two UPIUs."""
import struct
from pathlib import Path
from builder_context import context_path
P=Path(__file__).resolve().parent
class ColdUfsModel:
    def __init__(self,uc,cfg,measured,scenario='success',bulk_image=None,system_image=None,preload_system=False,map_reset=True):
        self.cfg=cfg;self.scenario=scenario;self.events=[];self.commands=0;self.nops=0;self.uic=[];self.initialized=False;self.enables=0
        self.regs={r['offset']:r['value'] for r in measured['registers']}
        self.regs.update({o:0 for o in (0x38,0x3c,0x40,0x44,0x48,0x90,0x94,0x98,0x9c,0x140)})
        if scenario=='wrong-cap':self.regs[0]^=1
        if scenario=='hce-off':self.regs[0x34]=0
        if scenario=='busy':self.regs[0x58]=2
        if scenario=='task-busy':self.regs[0x78]=2
        self.before=dict(self.regs)
        self.header=context_path('gpt_prefix',P/'storage-loader/android-sdc-gpt-prefix.bin').read_bytes()[4096:8192]
        self.area=cfg['PROBE_UFS_AREA']
        self.bulk_commands=0;self.bulk_image=bulk_image;self.bulk_guard=bytes([0xe3])*4096
        self.hs_commands=[];self.hs_done=False
        self.watchdog_writes=[];self.watchdog_reads=[]
        if cfg.get('PROBE_WATCHDOG_BASE'):
            uc.mmio_map(cfg['PROBE_WATCHDOG_BASE'],4096,self.watchdog_read,None,self.watchdog_write,None)
        self.system_commands=0;self.system_image=system_image;self.preload_system=preload_system
        if 'PROBE_UFS_BULK_DEST' in cfg:
            assert bulk_image is not None and len(bulk_image)==cfg['PROBE_UFS_BULK_BYTES']
            dest=cfg['PROBE_UFS_BULK_DEST'];uc.mem_map(dest-4096,len(bulk_image)+8192)
            uc.mem_write(dest-4096,self.bulk_guard);uc.mem_write(dest+len(bulk_image),self.bulk_guard)
        if 'PROBE_UFS_SYSTEM_DEST' in cfg:
            dest=cfg['PROBE_UFS_SYSTEM_DEST'];size=cfg['PROBE_UFS_SYSTEM_BYTES']
            assert system_image is not None and len(system_image)==size
            if preload_system:
                import ctypes
                from unicorn import UC_PROT_ALL
                self.system_buffer=ctypes.c_char.from_buffer(system_image)
                uc.mem_map_ptr(dest,size,UC_PROT_ALL,ctypes.addressof(self.system_buffer))
            else:uc.mem_map(dest,size)
            for page in (dest-4096,dest+size):
                if not any(a<=page<=b for a,b,_ in uc.mem_regions()):uc.mem_map(page,4096)
                uc.mem_write(page,self.bulk_guard)
        self.old_start=cfg['PROBE_UFS_OLD_LIST']&~0xfffff
        uc.mem_map(self.old_start,0x200000)
        self.old=bytes([0x7b])*0x200000;uc.mem_write(self.old_start,self.old)
        uc.mmio_map(cfg['PROBE_UFS_BASE'],0x3000,self.read,None,self.write,None)
        self.reset_events=[]
        self.smc_events=[];self.device_reset_asserted=False;self.queries=0;self.init_done=False
        if 'PROBE_UFS_RESET_HCI_ASSERT' in cfg:
            self.reset_base=cfg['PROBE_UFS_RESET_HCI_ASSERT']&~0xfff
            self.reset_sequence=[(cfg['PROBE_UFS_RESET_'+name+'_'+action],cfg['PROBE_UFS_RESET_'+name+'_MASK'])
                for name,action in [('HCI','ASSERT'),('CRYPTO','ASSERT'),('UNIPRO','ASSERT'),
                                    ('UNIPRO','RELEASE'),('CRYPTO','RELEASE'),('HCI','RELEASE')]]
            if map_reset:uc.mmio_map(self.reset_base,0x1000,self.reset_read,None,self.reset_write,None)
    def bind_smc(self,uc,address):
        from unicorn import UC_HOOK_CODE
        from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3,UC_ARM64_REG_X4,UC_ARM64_REG_X5,UC_ARM64_REG_X6,UC_ARM64_REG_X7,UC_ARM64_REG_PC
        regs=(UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3,UC_ARM64_REG_X4,UC_ARM64_REG_X5,UC_ARM64_REG_X6,UC_ARM64_REG_X7)
        assert bytes(uc.mem_read(address,4))==bytes.fromhex('030000d4'),'Expected actual SMC #0 opcode'
        def smc(engine,pc,size,user):
            args=tuple(engine.reg_read(r) for r in regs)
            high=len(self.smc_events)%2
            assert self.regs[0x34]==0 and len(self.smc_events)<6
            assert args==(0xc2000276,2,high,0,0,0,0,0),('Unapproved firmware call',args)
            self.smc_events.append(args)
            result=0xffffffffffffffff if self.scenario=='smc-unsupported' else 1 if self.scenario==('smc-release-error' if high else 'smc-assert-error') else 0
            if result==0:self.device_reset_asserted=not high
            for r in regs:engine.reg_write(r,0)
            engine.reg_write(UC_ARM64_REG_X0,result);engine.reg_write(UC_ARM64_REG_PC,pc+4)
        uc.hook_add(UC_HOOK_CODE,smc,begin=address,end=address)
    def watchdog_read(self,uc,offset,size,user):
        assert size==4 and offset in (0,4,12)
        self.watchdog_reads.append(offset)
        return {0:0x65,4:0xf808,12:0x80000000}[offset]
    def watchdog_write(self,uc,offset,size,value,user):
        assert (offset,size,value)==(8,4,0x1971),'Only the watchdog reload key is permitted'
        self.watchdog_writes.append(value)
    def reset_read(self,uc,off,size,user):
        raise AssertionError('No reset status register exists; reset MMIO must be write-only')
    def reset_write(self,uc,off,size,value,user):
        assert size==4 and self.regs[0x34]==0,'Host reset while HCE active'
        assert not self.device_reset_asserted
        assert len(self.reset_events)<18,'More than three reset pulses'
        assert (self.reset_base+off,value)==self.reset_sequence[len(self.reset_events)%6],'Unapproved reset register/bit/order'
        self.reset_events.append((self.reset_base+off,value))
        if len(self.reset_events)%6==0:
            # Hardware reset clears host state; require explicit reprogramming.
            for o in self.regs:
                if o not in (0,8):self.regs[o]=0
    def read(self,uc,off,size,user):
        assert size==4 and off in self.regs,('unexpected register read',off,size)
        v=self.regs[off]
        if 0x38<=off<=0x48:self.regs[off]=0
        return v
    def write(self,uc,off,size,value,user):
        assert size==4 and off in (0x18,0x20,0x24,0x34,0x4c,0x50,0x54,0x58,0x60,0x70,0x74,0x80,0x90,0x94,0x98,0x9c,0x140),('forbidden controller write',off,value)
        self.events.append({'offset':off,'value':value})
        if off==0x20:
            assert value&~self.regs[off]==0,'Clearing unobserved status bits'
            self.regs[off]&=~value;return
        if off==0x34:
            assert value in (0,1)
            if value==0:
                if self.scenario=='hce-disable-stuck' or (self.scenario=='shutdown-stuck' and self.commands):return
                self.regs[off]=0
                for o in (0x30,0x58,0x78,0x60,0x80):self.regs[o]=0
            else:
                assert self.regs[off]==0,'Enable without quiescing old DMA'
                if hasattr(self,'reset_sequence'):assert len(self.reset_events)==6*(self.enables+1)
                if self.scenario=='hce-enable-stuck':return
                self.initialized=True;self.regs[off]=1
                self.enables+=1
                self.regs[0x30]=0 if self.scenario=='uic-not-ready' else 8
            return
        if off==0x90:
            assert self.initialized and self.regs[0x24]==0
            a,b,c=self.regs[0x94],self.regs[0x98],self.regs[0x9c]
            if self.cfg.get('PROBE_UFS_HS_G1') and self.commands:
                return self.high_speed(value,a,b,c)
            sequence=[(2,0xd0a80000,0,0),(2,0x155e0000,0,0),(1,0xd0a60000,0,0),(2,0xd0a60000,0,1),(0x16,0,0,0)]
            assert len(self.uic)<3*len(sequence) and (value,a,b,c)==sequence[len(self.uic)%5],('unapproved UIC request',value,a,b,c)
            self.uic.append((value,a,b,c));self.regs[off]=value
            if self.scenario=='uic-timeout' or (self.scenario=='link-timeout' and value==0x16):return
            self.regs[0x98]=1 if self.scenario=='uic-error' else 0
            if value==0x16 and (self.scenario=='link-always-error' or (self.scenario=='link-second-success' and self.enables==1) or (self.scenario=='link-third-success' and self.enables<3)):
                self.regs[0x98]=1
            if value==1:self.regs[0x9c]=0x41
            if value==0x16:self.regs[0x30]=14 if self.scenario=='link-no-device' else 15
            self.regs[0x20]|=0x400;return
        if off==0x58:
            assert value==1 and self.regs[0x24]==0 and self.regs[0x60]==1 and self.regs[0x34]==1
            assert self.regs[0x30]&15==15 and len(self.uic) in (5,10,15)
            assert self.regs[0x50]|self.regs[0x54]<<32==self.area
            assert self.regs[0x70]|self.regs[0x74]<<32==self.area+1024
            d=struct.unpack('<8I',uc.mem_read(self.area,32));q=bytes(uc.mem_read(self.area+4096,32))
            read=q[0]==1;query=q[0]==0x16
            lba=int.from_bytes(q[18:22],'big');blocks=int.from_bytes(q[23:25],'big')
            bulk=read and lba!=1
            system=bulk and 'PROBE_UFS_SYSTEM_LBA' in self.cfg and lba>=self.cfg['PROBE_UFS_SYSTEM_LBA']
            assert d==(0x15000000 if read else 0x11000000,0,15,0,(self.area+4096)&0xffffffff,(self.area+4096)>>32,0x00800080,0x01000001 if read else 0x01000000),d
            if read:
                assert self.nops==1
                if not bulk:
                    assert self.commands<2
                    if self.commands:assert self.scenario in ('reset-attention-once','reset-attention-repeated')
                if self.cfg.get('PROBE_UFS_INIT_HANDSHAKE'):assert self.init_done
                if bulk:
                    assert self.bulk_image is not None and self.commands in (1,2)
                    if self.cfg.get('PROBE_UFS_HS_G1'):assert self.hs_done
                    key='PROBE_UFS_SYSTEM_' if system else 'PROBE_UFS_BULK_'
                    image=self.system_image if system else self.bulk_image
                    index=self.system_commands if system else self.bulk_commands
                    assert lba==self.cfg[key+'LBA']+index*16
                    offset=(lba-self.cfg[key+'LBA'])*4096
                    assert blocks==min(16,(len(image)-offset)//4096)
                    assert offset+blocks*4096<=len(image)
                    dest=self.cfg[key+'DEST']+offset
                    if system:self.system_commands+=1
                    else:self.bulk_commands+=1
                else:assert lba==1 and blocks==1;dest=self.area+8192
                expected=bytearray(32);expected[:4]=bytes([1,0x40,2,0]);expected[12:16]=struct.pack('>I',blocks*4096)
                expected[16]=0x28;expected[18:22]=struct.pack('>I',lba);expected[23:25]=struct.pack('>H',blocks)
                assert q==bytes(expected),'Any other CDB/UPIU is forbidden'
                assert struct.unpack('<4I',uc.mem_read(self.area+5120,16))==(dest&0xffffffff,dest>>32,0,blocks*4096-1)
                if not bulk:self.commands+=1
            elif query:
                assert self.nops==1 and self.commands==0
                assert self.queries<151
                expected=bytearray(32);expected[0]=0x16;expected[5]=0x81 if self.queries==0 else 1
                expected[12]=6 if self.queries==0 else 5;expected[13]=1
                assert q==bytes(expected),'Only the volatile fDeviceInit SET/READ flag is allowed'
                self.queries+=1
            else:
                assert q==bytes(32) and self.nops==0 and self.commands==0
                self.nops+=1
            self.regs[0x58]=1
            if bulk:
                index=self.system_commands if system else self.bulk_commands
                fault=self.scenario.replace('system-','bulk-',1) if system else self.scenario
                target=2 if system else 33
                if fault=='bulk-timeout' and index==target:return
                response=bytearray(64);response[:4]=bytes([0x21,0,2,0])
                ocs=5 if fault=='bulk-peer-fail' and index==target else 0
                if fault=='bulk-short-read' and index==target:response[1]=0x20;response[15]=1
                payload=bytearray(image[offset:offset+blocks*4096])
                if fault=='bulk-corrupt-data' and index==target:payload[100]^=1
                if fault=='bulk-silent-partial' and index==1:
                    # Lies about completion and never writes the NXSB block.
                    # Completion alone must not permit entry into XNU.
                    payload=bytearray()
                uc.mem_write(dest,bytes(payload));uc.mem_write(self.area+8,struct.pack('<I',ocs));uc.mem_write(self.area+4608,bytes(response))
                self.regs[0x58]=0;self.regs[0x20]|=1;return
            if query:
                if self.scenario=='query-timeout':return
                response=bytearray(64);response[0]=0x36;response[5]=q[5];response[12:16]=q[12:16]
                flag=int(self.queries==1 or self.scenario=='init-flag-stuck' or (self.scenario=='init-flag-delayed' and self.queries<4))
                response[23]=flag
                if self.scenario=='query-bad-response':response[13]=2
                if self.scenario=='query-error':response[6]=0xff
                uc.mem_write(self.area+8,struct.pack('<I',0));uc.mem_write(self.area+4608,bytes(response))
                self.regs[0x58]=0;self.regs[0x20]|=1
                if self.queries>1 and not flag:self.init_done=True
                return
            if self.scenario==('read-timeout' if read else 'nop-timeout'):return
            response=bytearray(64);response[:4]=bytes([0x21,0,2,0] if read else [0x20,0,0,0])
            attention=read and self.scenario.startswith('reset-attention') and (self.commands==1 or self.scenario=='reset-attention-repeated')
            if attention:
                response=bytearray(struct.pack('>16I',0x21000200,0x102,0x14,0,0,0,0,0,0x00127000,0x06000000,0x000a0000,0x00002902,0,0,0,0))
                if self.scenario=='reset-attention-other-sense':response[46]=0x20
                if self.scenario=='reset-attention-bad-length':response[33]=16
                if self.scenario=='reset-attention-fatal':self.regs[0x20]|=0x10000
            if self.scenario==('read-bad-response' if read else 'nop-bad-response'):response[0]=0xff
            ocs=0
            if read and self.scenario=='read-peer-fail':ocs=5;self.regs[0x20]|=4;self.regs[0x3c]=0x80000002
            if not read and self.scenario=='nop-ocs':ocs=5
            if attention and self.scenario=='reset-attention-ocs':ocs=5
            uc.mem_write(self.area+8,struct.pack('<I',ocs));uc.mem_write(self.area+4608,bytes(response))
            if read and not attention:
                data=bytearray(self.header)
                if self.scenario=='wrong-data':data[100]^=1
                uc.mem_write(self.area+8192,bytes(data))
            self.regs[0x58]=0;self.regs[0x20]|=1;return
        if off==0x140:assert value in (self.before[off],self.before[off]|0x80)
        if off==0x24:assert value==0
        self.regs[off]=value
        if self.scenario=='restore-reg-corrupt' and off==0x50 and value==self.before[off] and self.initialized:self.regs[off]^=1024
    def verify(self,uc,safe=True):
        assert len(self.smc_events)%2==0,'Device reset release was not attempted'
        if safe:assert not self.device_reset_asserted
        assert len(self.reset_events)%6==0,'A reset line was left asserted'
        assert bytes(uc.mem_read(self.old_start,0x200000))==self.old,'Firmware queue RAM changed'
        if safe and not self.events:assert self.regs==self.before
        elif safe:
            for off in (0x34,0x24,0x58,0x78,0x60,0x80):assert self.regs[off]==0,(off,self.regs[off])
            for off in (0x18,0x4c,0x50,0x54,0x70,0x74,0x140):assert self.regs[off]==self.before[off],off
    def verify_bulk_guards(self,uc):
        if self.bulk_image is not None:
            dest=self.cfg['PROBE_UFS_BULK_DEST']
            assert bytes(uc.mem_read(dest-4096,4096))==self.bulk_guard
            assert bytes(uc.mem_read(dest+len(self.bulk_image),4096))==self.bulk_guard
        if self.system_image is not None:
            dest=self.cfg['PROBE_UFS_SYSTEM_DEST']
            assert bytes(uc.mem_read(dest-4096,4096))==self.bulk_guard
            assert bytes(uc.mem_read(dest+len(self.system_image),4096))==self.bulk_guard

    def bind_preloaded_system(self,uc,address):
        """Kernel integration fixture only. Driver loops/hash are tested separately.
        Map the real APFS file privately and model the large DMA transaction so
        the integration run can exercise the real XNU APFS mount within RAM limits.
        """
        from unicorn import UC_HOOK_CODE
        from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3,UC_ARM64_REG_X4,UC_ARM64_REG_X30,UC_ARM64_REG_PC
        assert self.preload_system
        def load(engine,pc,size,user):
            if engine.reg_read(UC_ARM64_REG_X1)!=self.cfg['PROBE_UFS_SYSTEM_DEST']:return
            args=[engine.reg_read(r) for r in (UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3,UC_ARM64_REG_X4)]
            assert args==[self.cfg['PROBE_UFS_SYSTEM_'+k] for k in ('DEST','BYTES','LBA','HASH')]
            assert self.hs_done and self.bulk_commands==(self.cfg['PROBE_UFS_BULK_BYTES']+65535)//65536 and not self.system_commands
            r=engine.reg_read(UC_ARM64_REG_X0);n=args[1];self.system_commands=(n+65535)//65536
            status=3 if self.scenario=='system-corrupt-data' else 0
            engine.mem_write(r+228,struct.pack('<II',status,self.system_commands))
            engine.mem_write(r+240,struct.pack('<6Q',n,args[3]^(1 if status else 0),1,1,1,1))
            engine.mem_write(r+96,struct.pack('<I',0x21000200))
            engine.reg_write(UC_ARM64_REG_PC,engine.reg_read(UC_ARM64_REG_X30))
        uc.hook_add(UC_HOOK_CODE,load,begin=address,end=address)

    def high_speed(self,op,a,b,c):
        assert self.init_done and self.commands in (1,2) and not self.bulk_commands
        assert not self.regs[0x58] and not self.regs[0x78]
        caps=[(1,0x1581,0),(1,0x1561,0),(1,0x1587,0),(3,0x1587,0)]
        attrs=[(0x1583,1),(0x1580,1),(0x1584,1),(0x1568,1),(0x1560,1),(0x1569,1),(0x156a,1),
            (0x15b0,8191),(0x15b1,65535),(0x15b2,32767),(0x15b3,8191),(0x15b4,65535),(0x15b5,32767),
            (0xd041,8191),(0xd042,65535),(0xd043,32767)]
        checks=[0x1571,0x1583,0x1568,0x1580,0x1560,0x156a]
        sequence=caps+[(2,k,v) for k,v in attrs]+[(2,0x1571,0x11)]+[(1,k,0) for k in checks]
        index=len(self.hs_commands);assert index<len(sequence)
        want=sequence[index];assert (op,a,b,c)==(want[0],want[1]<<16,0,want[2]),('unapproved gear operation',op,a,b,c)
        self.hs_commands.append((op,a,b,c));attr=a>>16
        self.regs[0x98]=0;self.regs[0x20]|=0x400
        if index<4:
            self.regs[0x9c]=2 if index<2 else 4
            if self.scenario=='hs-capability-zero' and index==2:self.regs[0x9c]=0
            if self.scenario=='hs-peer-error' and index==3:self.regs[0x98]=1
        elif op==2 and attr!=0x1571:
            if self.scenario=='hs-attribute-reject' and attr==0x1583:self.regs[0x98]=1
        elif op==2:
            if self.scenario=='hs-power-command-error':self.regs[0x98]=1
            if self.scenario!='hs-power-timeout':self.regs[0x20]|=0x10
            self.regs[0x30]=15 if self.scenario=='hs-power-result-zero' else 0x10f
            if self.scenario=='hs-fatal-error':self.regs[0x20]|=0x10000
        else:
            self.regs[0x9c]=0x11 if attr==0x1571 else 1
            if self.scenario=='hs-mode-unchanged' and attr==0x1571:self.regs[0x9c]=0x55
            if self.scenario=='hs-readback-gear' and attr==0x1583:self.regs[0x9c]=2
        if len(self.hs_commands)==len(sequence):self.hs_done=True
