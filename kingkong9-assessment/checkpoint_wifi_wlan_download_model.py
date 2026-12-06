"""Exact main WLAN packet/EMI fixture, not execution of the radio firmware."""
import struct
from unicorn import UC_HOOK_MEM_READ,UC_MEM_WRITE
from checkpoint_wifi_wlan_rom_model import WifiWlanRomModel

class WifiWlanDownloadModel(WifiWlanRomModel):
    def __init__(self,*args,download_source,download_payload,download_scenario='success',**kwargs):
        super().__init__(*args,**kwargs)
        self.download_source=download_source;self.download_payload=download_payload
        self.download_scenario=download_scenario
        self.main_commands=[];self.main_configured=0;self.main_downloaded=0
        self.main_emi_bytes=0;self.main_emi_corrupted=False;self.main_started=False
        self.main_tx=2;self.main_rx=2;self.main_source_corrupted=False
        if download_scenario=='source-hash':
            def corrupt(uc,access,address,size,value,user):
                if not self.main_source_corrupted and len(self.rom_queries)==2:
                    old=bytes(uc.mem_read(address,4));uc.mem_write(address,bytes([old[0]^1])+old[1:])
                    self.main_source_corrupted=True
            self.uc.hook_add(UC_HOOK_MEM_READ,corrupt,begin=download_source,end=download_source+3)

    def radio(self,address,size):
        if address==0x180c1140:
            assert size==4 and len(self.rom_queries)==2 and not self.wlan_own
            return 6 if self.download_scenario=='already-ready' or (self.main_started and self.download_scenario!='ready-timeout') else 2
        return super().radio(address,size)

    def main_emi_access(self,uc,access,address,size,value):
        assert size==4 and len(self.rom_queries)==2 and self.main_downloaded==13824 and not self.main_started
        assert self.main_configured==3 and self.rom_regs[0x4208]&5==5
        regions=[(0x7e2f0000,520464,13824),(0x7e386000,163392,534288)]
        match=[(start,length,offset) for start,length,offset in regions if start<=address and address+size<=start+length]
        assert len(match)==1,('Out-of-range live EMI access',hex(address))
        start,length,offset=match[0]
        if access==UC_MEM_WRITE:
            assert value==struct.unpack_from('<I',self.download_payload,offset+address-start)[0]
            self.main_emi_bytes+=4
        elif self.download_scenario=='emi-readback' and not self.main_emi_corrupted:
            old=bytes(uc.mem_read(address,4));uc.mem_write(address,bytes([old[0]^1])+old[1:]);self.main_emi_corrupted=True

    def reply(self,sequence,status):
        slot=self.main_rx;descriptor=self.ram+0x100+slot*16
        assert not struct.unpack('<I',self.uc.mem_read(descriptor+4,4))[0]>>31
        event=bytearray(32);struct.pack_into('<HH',event,0,32,0xe000)
        struct.pack_into('<HHBB',event,20,12,0xe000,1,(sequence+(self.download_scenario=='bad-seq'))&255)
        event[28]=status
        self.uc.mem_write(self.ram+0x5000+slot*0x1000,bytes(event))
        length=31 if self.download_scenario=='short-rx' else 32
        self.uc.mem_write(descriptor+4,struct.pack('<I',0x80000000|(length<<16)))
        self.main_rx=(slot+1)&3;self.rom_regs[0x441c]=self.main_rx

    def dma(self,next_index):
        if len(self.rom_queries)<2:return super().dma(next_index)
        assert next_index==((self.main_tx+1)&3)
        slot=self.main_tx;descriptor=self.ram+slot*16
        address,flags,hi,reserved=struct.unpack('<4I',self.uc.mem_read(descriptor,16))
        assert address==self.ram+0x1000+slot*0x1000 and not hi and not reserved and flags&(1<<30) and not flags>>31
        size=(flags>>16)&0x3fff;assert 64<=size<=2112
        packet=bytes(self.uc.mem_read(address,size));sequence=packet[39]
        assert struct.unpack_from('<H',packet)[0]==size and struct.unpack_from('<H',packet,32)[0]==size-32
        assert sequence==len(self.main_commands)+3 and packet[5]==packet[37]==0xa0
        self.main_commands.append(packet.hex())
        if self.download_scenario=='tx-timeout':return
        self.main_tx=next_index;self.rom_regs[0x433c]=next_index
        self.uc.mem_write(descriptor+4,struct.pack('<I',flags|(1<<31)))
        if packet[36]==1:
            index=self.main_configured;assert index<3 and size==76 and packet[3]==0x80 and packet[7]==2
            addresses=[0x77000,0x02013400,0x40100000];lengths=[3728,272,9824];offsets=[0,3728,4000]
            assert self.main_downloaded==offsets[index]
            assert struct.unpack_from('<III',packet,64)==(addresses[index],lengths[index],0x8000000f)
            self.main_configured+=1
            if self.download_scenario!='rx-timeout':self.reply(sequence,3 if self.download_scenario=='config-reject' else 0)
        elif packet[36]==0:
            assert self.main_configured and packet[3]==0xf8 and packet[7]==3
            assert packet[64:]==self.download_payload[self.main_downloaded:self.main_downloaded+size-64]
            self.main_downloaded+=size-64;assert self.main_downloaded<=13824
        else:
            assert packet[36]==2 and size==72 and self.main_configured==3 and self.main_downloaded==13824
            assert struct.unpack_from('<II',packet,64)==(1,0x77000) and self.main_emi_bytes==683856
            assert bytes(self.uc.mem_read(0x7e2f0000,520464))==self.download_payload[13824:534288]
            assert bytes(self.uc.mem_read(0x7e386000,163392))==self.download_payload[534288:697680]
            self.main_started=True;self.reply(sequence,1 if self.download_scenario=='start-reject' else 0)

    def verify(self,entered):
        super().verify(entered)
        if self.main_commands:
            assert len(self.rom_queries)==2 and self.main_configured>=0
        if self.main_started:assert self.main_downloaded==13824 and self.main_emi_bytes==683856
        if self.download_scenario=='success' and self.main_commands:
            assert len(self.main_commands)==12 and self.main_configured==3 and self.main_started
