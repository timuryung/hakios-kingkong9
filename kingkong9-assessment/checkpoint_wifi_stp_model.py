"""Full STP mode negotiation fixture; only three fixed frames after basic query."""
from checkpoint_wifi_btif_model import WifiBtifModel
def crc16(data):
    value=0
    for byte in data:
        value^=byte
        for _ in range(8):value=(value>>1)^(0xa001 if value&1 else 0)
    return value
def frame(payload):
    head=[0x80,0x40,len(payload)]
    crc=crc16(payload)
    return head+[sum(head)&255]+payload+[crc&255,crc>>8]
class WifiStpModel(WifiBtifModel):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.stp_commands=[];self.stp_partial=[]
    def btif_read(self,uc,off,size,user):
        assert size==4 and not self.regs[0x10001090]&0x80000000
        if off==0x14 and not self.rx:
            if self.btif_scenario=='full-query-tx-busy' and len(self.stp_commands)==1:return 0
            if self.btif_scenario=='full-ack-tx-busy' and len(self.stp_commands)==2:return 0
        return super().btif_read(uc,off,size,user)
    def btif_write(self,uc,off,size,value,user):
        if off!=0 or len(self.tx)<11:return super().btif_write(uc,off,size,value,user)
        assert size==1 and not self.btif_regs[0x4c]&3 and not self.regs[0x10001090]&0x80000000
        self.btif_writes.append((off,size,value))
        query=[1,4,1,0,4];crc=crc16(query)
        expected=[
            [0x80,0x40,9,0,1,4,5,0,3,0xdb,0x0e,0x68,1,0,0],
            [0x87,0x40,5,0xcc]+query+[crc&255,crc>>8],
            [0x80,0,0,0x80],
        ]
        phase=len(self.stp_commands);assert phase<len(expected),'Unexpected STP command'
        wanted=expected[phase];assert value==wanted[len(self.stp_partial)],'Non-negotiation STP TX'
        self.stp_partial.append(value)
        if len(self.stp_partial)!=len(wanted):return
        self.stp_commands.append(self.stp_partial);self.stp_partial=[]
        assert not self.rx,'Sending a command before consuming its predecessor reply'
        if phase==0:
            if self.btif_scenario!='full-set-timeout':self.rx=[0x80,0x40,6,0,2,4,2,0,0,3,0,0]
        elif phase==1:
            if self.btif_scenario!='full-query-timeout':
                self.rx=frame([2,4,6,0,0,4,0xdb,0x0e,0x68,1])
                if self.btif_scenario=='full-bad-crc':self.rx[-1]^=1
                if self.btif_scenario=='full-bad-header':self.rx[3]^=1
    def verify(self,entered):
        super().verify(entered)
        assert not self.stp_partial,'Partial frame transmission'
        if len(self.tx)==11 and self.btif_scenario in ('success','clock-on-idle'):
            assert len(self.stp_commands)==3,'Missing mode negotiation or ACK'
        if self.btif_scenario in ('full-set-timeout','full-query-tx-busy') and self.stp_commands:assert len(self.stp_commands)==1
        if self.btif_scenario in ('full-query-timeout','full-bad-crc','full-bad-header','full-ack-tx-busy') and self.stp_commands:assert len(self.stp_commands)==2
