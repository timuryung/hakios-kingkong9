"""Strict UFS device model for the compiled read-only loader, not a hardware claim."""
import struct
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
class UfsReadModel:
    def __init__(self,uc,cfg,measured,scenario='success'):
        self.cfg=cfg;self.scenario=scenario;self.events=[];self.commands=0;self.pending=False
        self.regs={r['offset']:r['value'] for r in measured['registers']}
        self.regs[0x5c]=0;self.consumed=set();self.acknowledged_startup=False
        self.regs.update({o:0 for o in range(0x38,0x4c,4)})
        self.regs.update({0x2240:0x10000300,0x144:3,0x22c0:0x1234,0x22c8:0x20000001})
        if scenario=='link-hibern8':self.regs[0x22c8]=0x30000001
        if scenario=='link-down':self.regs[0x22c8]=0x10000001
        if scenario=='host-not-idle':self.regs[0x22c8]=0x20000008
        self.header=(ROOT/'kingkong9-assessment/storage-loader/android-sdc-gpt-prefix.bin').read_bytes()[4096:8192]
        self.old_list=cfg['PROBE_UFS_OLD_LIST'];self.old_ucd=self.old_list+0x1400
        self.old_start=self.old_list&~0xfffff;self.old_size=0x200000
        uc.mem_map(self.old_start,self.old_size)
        utrd=[0x14000000,0,0,0,self.old_ucd&0xffffffff,self.old_ucd>>32,0x00800080,0x01000001]
        uc.mem_write(self.old_list,struct.pack('<8I',*utrd))
        upiu=bytearray(32);upiu[:4]=bytes([1,0x40,2,0]);upiu[12:16]=struct.pack('>I',4096)
        upiu[16]=0x28;upiu[18:22]=struct.pack('>I',1);upiu[23:25]=struct.pack('>H',1)
        uc.mem_write(self.old_ucd,bytes(upiu))
        uc.mem_write(self.old_ucd+1024,struct.pack('<IIII',self.old_start+0x100000,0,0,4095))
        if scenario=='hce-off':self.regs[0x34]=0
        if scenario=='busy':self.regs[0x58]=2
        if scenario=='task-busy':self.regs[0x78]=1
        if scenario=='wrong-cap':self.regs[0]^=0x1000000
        if scenario=='wrong-version':self.regs[8]=0x300
        if scenario=='pending-status':self.regs[0x20]=1
        if scenario in ('startup-reset','startup-reset-pending','reset-recurs'):
            self.regs[0x38]=0x80000010
        if scenario=='startup-reset-pending':self.regs[0x20]=4
        if scenario=='unexplained-uic':self.regs[0x20]=4
        if scenario=='lane-error':self.regs[0x38]=0x80000001
        if scenario=='data-link-error':self.regs[0x3c]=0x80002000
        if scenario=='auto-hibernate':self.regs[0x18]=1
        if scenario=='old-write':uc.mem_write(self.old_ucd+16,b'\x2a')
        if scenario=='old-rpmb':uc.mem_write(self.old_ucd+2,b'\xc4')
        if scenario=='old-crypto':uc.mem_write(self.old_list,struct.pack('<I',0x14800000))
        if scenario=='old-dma-outside':uc.mem_write(self.old_ucd+1024,struct.pack('<I',0x40000000))
        self.before=dict(self.regs);self.old_before=bytes(uc.mem_read(self.old_start,self.old_size))
        uc.mmio_map(cfg['PROBE_UFS_BASE'],0x3000,self.read,None,self.write,None)
    def read(self,uc,offset,size,user):
        assert size==4 and offset in self.regs,('UFS unexpected read',offset,size)
        value=self.regs[offset]
        if 0x38<=offset<=0x48:
            self.consumed.add(offset)
            if self.scenario!='reset-recurs':self.regs[offset]=0
        return value
    def write(self,uc,offset,size,value,user):
        assert size==4 and offset in (0x20,0x24,0x58,0x5c,0x60,0x22c0),('UFS forbidden write',offset,size,value)
        self.events.append({'offset':offset,'value':value})
        if offset==0x22c0:
            assert value in (0x20,self.before[0x22c0])
            self.regs[offset]=value;return
        if offset==0x20:
            assert value in (1,4)
            if value==4:
                assert self.scenario=='startup-reset-pending' and self.commands==0
                self.acknowledged_startup=True
            self.regs[offset]&=~value;return
        if offset==0x5c:
            assert value==0xfffffffe and self.pending
            if self.scenario!='timeout-uncancellable':self.regs[0x58]=0;self.pending=False
            return
        if offset==0x60:
            assert value in (0,1) and not self.regs[0x58]
            if self.scenario=='stop-stuck' and value==0:return
        if offset==0x58:
            assert value==1 and self.regs[0x24]==0 and self.regs[0x60]==1 and not self.regs[0x58]
            address=self.regs[0x50]|self.regs[0x54]<<32
            assert address==self.cfg['PROBE_UFS_OLD_LIST'],'Doorbell with wrong list base'
            area=self.cfg['PROBE_UFS_AREA']
            d=struct.unpack('<8I',uc.mem_read(address,32));ucd=d[4]|d[5]<<32
            assert d==(0x14000000,0,15,0,(area+4096)&0xffffffff,(area+4096)>>32,0x00800080,0x01000001),d
            q=bytes(uc.mem_read(ucd,32))
            assert q[:4]==bytes([1,0x40,2,0]) and q[4:12]==bytes(8)
            assert struct.unpack('>I',q[12:16])[0]==4096 and q[16]==0x28 and q[17]==0
            assert struct.unpack('>I',q[18:22])[0]==1 and q[22]==0 and q[23:25]==b'\0\1' and q[25:]==bytes(7),q.hex()
            prd=struct.unpack('<4I',uc.mem_read(ucd+1024,16));target=prd[0]|prd[1]<<32
            assert (target,prd[2],prd[3])==(area+8192,0,4095)
            self.commands+=1;self.pending=True;self.regs[0x58]=1
            if self.scenario.startswith('timeout-'):return
            data=bytearray(self.header)
            if self.scenario=='wrong-data':data[100]^=1
            uc.mem_write(target,bytes(data))
            response=bytearray(32);response[:4]=bytes([0x21,0,2,0])
            if self.scenario=='check-condition':response[7]=2
            if self.scenario=='short-response':response[1]=0x20;response[15]=1
            uc.mem_write(ucd+512,bytes(response));uc.mem_write(address+8,struct.pack('<I',1 if self.scenario=='ocs-error' else 0))
            self.regs[0x58]=0;self.regs[0x20]|=1;self.pending=False
            if self.scenario=='new-link-error':self.regs[0x20]|=4;self.regs[0x3c]=0x80002000
            if self.scenario=='peer-communication-failure':
                uc.mem_write(address+8,struct.pack('<I',5));uc.mem_write(ucd+512,bytes(32))
                self.regs[0x20]|=4;self.regs[0x3c]=0x80000002
            return
        self.regs[offset]=value
        if offset==0x60 and value==0 and self.scenario=='base-changed':self.regs[0x50]=self.old_list+1024
        if offset==0x60 and value==1 and self.scenario=='descriptor-corrupt':
            uc.mem_write(self.cfg['PROBE_UFS_AREA']+4096+16,b'\x2a')
    def verify(self,uc,restored=True):
        current=bytes(uc.mem_read(self.old_start,self.old_size))
        slot=self.old_list-self.old_start
        assert current[:slot]==self.old_before[:slot] and current[slot+32:]==self.old_before[slot+32:],'Memory outside saved queue slot modified'
        if restored:
            assert current==self.old_before,'Firmware slot bytes not restored'
            expected=dict(self.before)
            for off in self.consumed:
                if self.scenario!='reset-recurs':expected[off]=0
            if self.acknowledged_startup:expected[0x20]&=~4
            assert self.regs==expected,(self.regs,expected)
            assert not self.pending
