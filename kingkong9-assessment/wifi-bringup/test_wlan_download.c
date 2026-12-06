#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_download.h"
#define SOURCE 0x207000000ULL
static uint8_t payload[KWDL_PAYLOAD_BYTES],emi[0x500000];static uint32_t ram[0x10000/4];
static unsigned fault,tx_cpu,tx_dma,rx_dma,configs,downloaded,commands,emi_writes;static bool start_sent;static uint64_t counter;
static uint64_t tick(void){return counter+=100;}
static uint32_t rd(uint64_t a)
{
    assert(a%4==0);
    if(a>=SOURCE && a<SOURCE+sizeof(payload)){
        uint32_t v=kwr_le32(payload+a-SOURCE);return v^(fault==1 && a==SOURCE?1:0);
    }
    if(a>=KWROM_RAM && a<KWROM_RAM+0x10000)return ram[(a-KWROM_RAM)/4];
    if(a>=0x7e000000 && a<0x7e500000){
        assert(emi_writes);uint32_t v=kwr_le32(emi+a-0x7e000000);
        return v^(fault==6?1:0);
    }
    if(a==KWDL_READY)return fault==9?6:start_sent && fault!=8?6:2;
    assert(a==KWLS_BASE+0x433c);return tx_dma;
}
static void reply(uint8_t sequence,uint8_t status)
{
    unsigned slot=rx_dma;uint32_t *d=ram+0x100/4+slot*4;assert(!(d[1]>>31));
    uint8_t event[32]={32,0,0,0xe0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,12,0,0,0xe0,1};
    event[25]=sequence+(fault==5?1:0);event[28]=status;
    memcpy((uint8_t *)ram+0x5000+slot*0x1000,event,32);
    d[1]=0x80000000|((fault==13?31u:32u)<<16);rx_dma=(rx_dma+1)&3;
}
static void transmit(unsigned next)
{
    assert(next==((tx_cpu+1)&3));unsigned slot=tx_cpu;uint32_t *d=ram+slot*4;
    assert(d[0]==KWROM_RAM+0x1000+slot*0x1000 && !d[2] && !d[3]);
    unsigned bytes=(d[1]>>16)&0x3fff;uint8_t *p=(uint8_t *)ram+0x1000+slot*0x1000;
    assert(kwr_le16(p)==bytes && kwr_le16(p+32)==bytes-32 && p[39]==commands+3);commands++;
    if(fault==3)return;
    tx_cpu=tx_dma=next;d[1]|=1u<<31;
    if(p[36]==1){
        const uint32_t addresses[]={0x77000,0x02013400,0x40100000},lengths[]={3728,272,9824},offsets[]={0,3728,4000};
        assert(configs<3 && downloaded==offsets[configs] && bytes==76);
        assert(kwr_le32(p+64)==addresses[configs] && kwr_le32(p+68)==lengths[configs] && kwr_le32(p+72)==0x8000000f);
        configs++;if(fault!=4)reply(p[39],fault==2?3:0);
    }else if(p[36]==0){
        assert(configs>=1 && downloaded+bytes-64<=13824 && p[3]==0xf8 && p[7]==3);
        assert(!memcmp(p+64,payload+downloaded,bytes-64));downloaded+=bytes-64;
    }else{
        assert(p[36]==2 && configs==3 && downloaded==13824 && emi_writes==683856/4);
        assert(kwr_le32(p+64)==1 && kwr_le32(p+68)==0x77000);
        assert(!memcmp(emi+0x2f0000,payload+13824,520464));
        assert(!memcmp(emi+0x386000,payload+534288,163392));
        start_sent=true;reply(p[39],fault==7?1:0);
    }
}
static void wr(uint64_t a,uint32_t v)
{
    assert(a%4==0);
    if(a>=KWROM_RAM && a<KWROM_RAM+0x10000){ram[(a-KWROM_RAM)/4]=v;return;}
    if(a>=0x7e000000 && a<0x7e500000){
        assert(downloaded==13824 && !start_sent);
        assert((a>=0x7e2f0000 && a+4<=0x7e36f110) || (a>=0x7e386000 && a+4<=0x7e3ade40));
        kwdl_put32(emi+a-0x7e000000,v);emi_writes++;return;
    }
    if(a==KWLS_BASE+0x4418){assert(v<4);return;}
    assert(a==KWLS_BASE+0x4338);transmit(v);
}
int main(int argc,char **argv)
{
    assert(argc==2);FILE *f=fopen(argv[1],"rb");assert(f);
    assert(fread(payload,1,sizeof(payload),f)==sizeof(payload));assert(fgetc(f)==EOF);fclose(f);
    struct kws_io io={rd,wr,tick,1000};
    for(fault=0;fault<14;fault++){
        memset(ram,0,sizeof(ram));memset(emi,0xa5,sizeof(emi));
        tx_cpu=tx_dma=rx_dma=2;configs=downloaded=commands=emi_writes=0;start_sent=false;counter=0;
        for(unsigned i=0;i<4;i++){ram[i*4+1]=1u<<31;ram[0x104/4+i*4]=3840u<<16;}
        struct kwrom_result rom={.verified=true,.dma_enabled=true,.queries=2,.backed_up=true};
        if(fault==10)rom.verified=false;
        struct kwdl_result result;kwdl_run(&io,&result,&rom,SOURCE+(fault==12?1:0),fault!=11);
        assert(result.ready==(fault==0));
        if(!fault)assert(result.stage==8 && !result.error && result.configured==3 && result.dma_bytes==13824 && result.emi_bytes==683856 && result.started && result.stream.sent==12 && result.stream.received==4);
        if(fault==1 || fault==9 || fault==10 || fault==11 || fault==12)assert(!commands && !emi_writes);
        if(fault>=10 && fault<=12)assert(!result.entered);
        if(fault==6)assert(result.error==7 && !start_sent);
        if(fault==8)assert(result.error==8 && result.started);
        assert(counter<10000000);
        printf("PASS WLAN firmware scenario %u\n",fault);
    }
}
