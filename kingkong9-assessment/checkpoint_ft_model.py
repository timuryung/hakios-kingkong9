"""Strict synthetic MT6789 pin banks and FT ID slave, not a hardware claim."""
class FtModel:
    def __init__(self,uc,touch=False,reset_release=False):
        self.regs={(0,0x400):0x12341132,(0,0x40):0x13241210,
                   (0,0x140):0x532498fc,(0,0x430):0x44556600,(1,0x80):0xa5a5a5a5}
        self.reset_release=reset_release
        if reset_release:self.regs[0,0x140]&=~(1<<24)
        self.before=dict(self.regs)
        self.slave_low=False;self.phase=0;self.bits=0;self.value=0;self.ack=False
        self.starts=0;self.stops=0;self.commands=[];self.readbytes=0;self.writes=0
        self.touch=touch;self.id_reads=0;self.report_frames=0;self.pointer=None
        self.response=b'';self.response_index=0
        uc.mmio_map(0x10005000,0x1000,self.read,0,self.write,0)
        uc.mmio_map(0x11e20000,0x1000,self.read,1,self.write,1)
    def line(self,pin):
        return not (self.regs[0,0x40]&(1<<(pin+2))) and not (pin==1 and self.slave_low)
    def read(self,uc,off,size,bank):
        assert size==4
        if (bank,off)==(0,0x240):return (self.regs[0,0x140]&(1<<24))|(int(self.line(0))<<2)|(int(self.line(1))<<3)
        assert (bank,off) in self.regs,('unlisted FT pin read',bank,off)
        return self.regs[bank,off]
    def edges(self,old_scl,old_sda):
        scl,sda=self.line(0),self.line(1)
        if old_scl and scl and old_sda!=sda:
            if not sda:self.starts+=1
            else:self.stops+=1
            self.phase=self.bits=self.value=0;self.slave_low=False
        if not old_scl and scl:
            if self.phase==0:
                if self.bits<8:self.value=(self.value<<1)|int(sda)
                self.bits+=1
            elif self.phase==1:self.bits+=1
            else:self.ack=not sda;self.bits+=1
        if old_scl and not scl:
            if self.phase==0 and self.bits==8:
                assert self.regs[0,0x140]&(1<<24),'FT cannot respond while reset is asserted'
                assert len(self.commands)<3000
                stage=len(self.commands)%3
                expected=[0x70,0xa3 if not self.id_reads else 1,0x71][stage]
                assert self.value==expected and (not self.id_reads or self.touch),'Only approved FT reads are allowed'
                if stage==1:self.pointer=self.value
                if stage==2:
                    self.response=b'\x87' if self.pointer==0xa3 else self.frame()
                    self.response_index=0
                self.commands.append(self.value);self.slave_low=True
            elif self.phase==0 and self.bits==9:
                self.slave_low=False
                if self.value==0x71:self.phase=1;self.slave_low=not(self.response[0]&0x80)
                self.bits=self.value=0
            elif self.phase==1:
                if self.bits==8:self.phase=2;self.bits=0;self.slave_low=False
                else:self.slave_low=not(self.response[self.response_index]&(0x80>>self.bits))
            elif self.phase==2 and self.bits==1:
                assert self.ack==(self.response_index+1<len(self.response)),'ACK every byte except the final byte'
                self.readbytes+=1;self.response_index+=1;self.bits=0
                if self.ack:
                    self.phase=1;self.slave_low=not(self.response[self.response_index]&0x80)
                else:
                    self.phase=0;self.slave_low=False
                    if self.pointer==0xa3:self.id_reads+=1
                    else:self.report_frames+=1
    def frame(self):
        data=bytearray(b'\xff'*62);data[:2]=b'\0\0'
        if self.report_frames in (1,2,3):
            event=[0,0,2,1][self.report_frames]
            x,y=(100,200) if self.report_frames==1 else (200,300)
            data[1]=int(event!=1)
            data[2:8]=bytes([(event<<6)|(x>>8),x&255,y>>8,y&255,0,0])
        return bytes(data)
    def write(self,uc,off,size,value,bank):
        assert size==4
        old_scl,old_sda=self.line(0),self.line(1)
        self.writes+=1
        if bank==1:
            assert off in (0x84,0x88) and not value&~0x8001
            if off==0x84:self.regs[1,0x80]|=value
            else:self.regs[1,0x80]&=~value
        elif off==0x40c:
            assert not value&~0xff00 and value&0x8800==0x8800
            self.regs[0,0x400]=(self.regs[0,0x400]&~0x7700)|(value&0x7700)
        else:
            allowed=0xc|((1<<24) if self.reset_release and off in (0x144,0x148) else 0)
            assert bank==0 and off in (0x44,0x48,0x144,0x148) and not value&~allowed
            if off==0x44:assert not self.regs[0,0x140]&value,'Push-pull high is forbidden'
            target=0x40 if off<0x100 else 0x140
            if off&15==4:self.regs[0,target]|=value
            else:self.regs[0,target]&=~value
        self.edges(old_scl,old_sda)
    def verify(self,entered):
        assert self.regs==self.before,'Touch pin state was not restored'
        if entered:
            assert self.commands[:3]==[0x70,0xa3,0x71] and self.id_reads==1
            assert self.report_frames>=4 if self.touch else self.report_frames==0
            assert self.readbytes==1+62*self.report_frames
            assert self.starts==2*(1+self.report_frames) and self.stops==1+self.report_frames
        else:assert self.writes==0
