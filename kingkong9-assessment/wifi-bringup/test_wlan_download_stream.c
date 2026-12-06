#include <assert.h>
#include <string.h>
#include <stdio.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_download_stream.h"
static uint32_t ram[0x10000/4],tx_cpu,tx_dma,rx_cpu;
static unsigned txs,scenario,writes;static uint64_t count;
static uint64_t tick(void){return count+=100;}
static uint32_t rd(uint64_t a)
{
    if(a>=KWROM_RAM && a<KWROM_RAM+0x10000){assert(a%4==0);return ram[(a-KWROM_RAM)/4];}
    assert(a==KWLS_BASE+0x433c);return tx_dma;
}
static void wr(uint64_t a,uint32_t v)
{
    writes++;
    if(a>=KWROM_RAM && a<KWROM_RAM+0x10000){assert(a%4==0);ram[(a-KWROM_RAM)/4]=v;return;}
    if(a==KWLS_BASE+0x4418){assert(v<4);rx_cpu=v;return;}
    assert(a==KWLS_BASE+0x4338 && v<4 && v==((tx_cpu+1)&3));
    unsigned slot=tx_cpu;uint32_t *d=ram+slot*4;
    assert(d[0]==KWROM_RAM+0x1000+slot*0x1000 && !d[2] && !d[3] && !(d[1]>>31));
    assert(d[1]&(1u<<30));unsigned n=(d[1]>>16)&0x3fff;assert(n>=64 && n<=2112);
    uint8_t *packet=(uint8_t *)ram+0x1000+slot*0x1000;
    for(unsigned i=0;i<n;i++)assert(packet[i]==(uint8_t)(i*13+txs));
    txs++;tx_cpu=v;if(scenario==1)return;
    tx_dma=v;if(scenario!=2)d[1]|=1u<<31;
}
static void setup(unsigned fault)
{
    scenario=fault;memset(ram,0xa5,sizeof(ram));tx_cpu=tx_dma=2;rx_cpu=1;txs=writes=0;count=0;
    for(unsigned i=0;i<4;i++){
        ram[i*4+1]=1u<<31;
        ram[0x100/4+i*4+1]=3840u<<16;
    }
}
static void received(unsigned slot,unsigned length)
{
    uint8_t *b=(uint8_t *)ram+0x5000+slot*0x1000;
    for(unsigned i=0;i<length && i<3840;i++)b[i]=(uint8_t)(i+slot*7);
    ram[0x104/4+slot*4]=(1u<<31)|(length<<16);
}
int main(void)
{
    struct kws_io io={rd,wr,tick,1000};struct kwds_stream s;uint8_t packet[2112],out[129];unsigned bytes;
    setup(0);kwds_after_rom(&s);
    for(unsigned i=0;i<100;i++){
        unsigned length=64+(i*37)%2049;
        for(unsigned j=0;j<length;j++)packet[j]=(uint8_t)(j*13+i);
        assert(kwds_send(&io,&s,packet,length));
        if(i%3==0){
            unsigned slot=s.rx,n=32+i%97;received(slot,n);memset(out,0xa5,sizeof(out));
            assert(kwds_receive(&io,&s,out,128,&bytes) && bytes==n && out[n]==0xa5);
            for(unsigned j=0;j<n;j++)assert(out[j]==(uint8_t)(j+slot*7));
            assert(rx_cpu==slot);
        }
    }
    assert(s.sent==100 && s.received==34 && !s.failed);puts("PASS independent TX/RX ring wrap and odd packet lengths");
    for(unsigned fault=1;fault<=3;fault++){
        setup(fault);kwds_after_rom(&s);for(unsigned j=0;j<64;j++)packet[j]=(uint8_t)(j*13);
        if(fault==3)ram[2*4+1]=0;
        assert(!kwds_send(&io,&s,packet,64));assert(s.error==(fault==1?3: fault==2?4:2));
        unsigned before=writes;assert(!kwds_send(&io,&s,packet,64) && !kwds_receive(&io,&s,out,128,&bytes));
        assert(writes==before && count<2000000);
    }
    puts("PASS TX timeout, missing completion, owned descriptor and latched failures");
    for(unsigned length=0;length<3;length++){
        setup(0);kwds_after_rom(&s);
        if(length)received(2,length==1?31:129);
        assert(!kwds_receive(&io,&s,out,128,&bytes) && s.error==(length?7:6));
        assert(!writes && count<3000000);
    }
    puts("PASS RX timeout and invalid DMA lengths leave descriptors unrecycled");
    setup(0);kwds_after_rom(&s);assert(!kwds_send(&io,&s,packet,2113) && !writes && !txs);
    kwds_after_rom(&s);assert(!kwds_receive(&io,&s,out,129,0) && !writes);
    puts("PASS buffer bounds and invalid output pointer");
}
