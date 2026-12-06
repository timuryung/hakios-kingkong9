"""Ten fixed MT6789 WMT commands, no WLAN or AP DMA commands permitted."""
from checkpoint_wifi_stp_model import WifiStpModel,crc16
class WifiInitModel(WifiStpModel):
    def __init__(self,*args,init_plan,extended=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.init_plan=init_plan;self.extended=extended;self.init_commands=[];self.init_acks=0;self.init_partial=[];self.awaiting_ack=False
    def btif_write(self,uc,off,size,value,user):
        if off!=0 or len(self.stp_commands)<3:return super().btif_write(uc,off,size,value,user)
        assert size==1 and not self.btif_regs[0x4c]&3 and not self.regs[0x10001090]&0x80000000
        self.btif_writes.append((off,size,value))
        index=len(self.init_commands)-(1 if self.awaiting_ack else 0);seq=(index+1)&7
        if self.awaiting_ack:wanted=[0x80|seq,0,0,0x80|seq]
        else:
            assert index<len(self.init_plan['steps']),'Unexpected initialization command'
            payload=list(bytes.fromhex(self.init_plan['steps'][index]['command']))
            header=[0x80|(seq<<3)|(index&7),0x40,len(payload)]
            crc=crc16(payload);wanted=header+[sum(header)&255]+payload+[crc&255,crc>>8]
        assert value==wanted[len(self.init_partial)],'Incorrect MT6789 initialization frame'
        self.init_partial.append(value)
        if len(self.init_partial)!=len(wanted):return
        assert not self.rx,'Unconsumed response before next command/ACK'
        if self.awaiting_ack:
            self.init_acks+=1;self.awaiting_ack=False;self.init_partial=[];return
        self.init_commands.append(self.init_partial);self.init_partial=[];self.awaiting_ack=True
        payload=list(bytes.fromhex(self.init_plan['steps'][index]['reply_prefix']))
        if self.extended and index==5:
            payload=[2,20,0x2a,2,0,1]+[i&255 for i in range(6,558)]
            if self.btif_scenario=='init-calibration-length':payload[2]^=1
            if self.btif_scenario=='init-calibration-reject':payload[4]=1
        if self.btif_scenario=='init-first-reject' and index==0:payload[4]=1
        if self.btif_scenario=='init-adie-reject' and index==1:payload[4]=1
        if self.btif_scenario=='init-calibration-timeout' and index==5:return
        header=[0x80|(seq<<3)|seq,0x40|(len(payload)>>8),len(payload)&255];crc=crc16(payload)
        self.rx=header+[sum(header)&255]+payload+[crc&255,crc>>8]
        if self.btif_scenario=='init-late-crc' and index==8:self.rx[-1]^=1
        if self.btif_scenario=='init-oversize' and index==5:self.rx=[0xb6,0x70,65,0x67]+[0x41]*65+[0,0]
        if self.btif_scenario=='init-calibration-crc' and index==5:self.rx[-1]^=1
        if self.btif_scenario=='init-calibration-overflow' and index==5:self.rx=[0xb6,0x42,0x81,0x79]
    def verify(self,entered):
        super().verify(entered)
        assert not self.init_partial
        if len(self.stp_commands)==3 and self.btif_scenario in ('success','clock-on-idle'):
            assert len(self.init_commands)==self.init_acks==10
        counts={'init-first-reject':1,'init-adie-reject':2,'init-calibration-timeout':6,'init-late-crc':9,'init-oversize':6}
        counts.update({'init-calibration-'+s:6 for s in ('length','reject','crc','overflow')})
        if self.init_commands and self.btif_scenario in counts:assert len(self.init_commands)==counts[self.btif_scenario]
