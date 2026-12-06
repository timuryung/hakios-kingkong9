"""Synthetic MT6789 keypad/SWINF2 fixture; rejects every PMIC write command."""
class KeysModel:
    def __init__(self,uc,pwrap=True):
        self.status=1<<15;self.transactions=0;self.clears=0;self.reads=0
        uc.mmio_map(0x10010000,0x1000,self.keypad,None,self.reject_write,None)
        if pwrap:uc.mmio_map(0x10026000,0x1000,self.read,None,self.write,None)
    def keypad(self,uc,off,size,user):
        assert off==4 and size==4
        return 0xffff
    def reject_write(self,uc,off,size,value,user):
        raise AssertionError('Keypad writes are forbidden')
    def read(self,uc,off,size,user):
        assert size==4 and off in (0x8a8,0x894)
        self.reads+=1
        if off==0x8a8:return self.status
        assert self.status&14==12
        return 0xa
    def write(self,uc,off,size,value,user):
        assert size==4
        if off==0x880:
            assert value==0x28 and self.status&14==0,'Only idle-channel TOPSTATUS read allowed'
            self.transactions+=1;self.status=(1<<15)|12
        else:
            assert off==0x8a4 and value==1 and self.status&14==12,'Only owned read acknowledgement allowed'
            self.clears+=1;self.status=1<<15
