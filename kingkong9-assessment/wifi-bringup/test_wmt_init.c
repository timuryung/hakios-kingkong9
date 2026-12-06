#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_init.h"
static unsigned scenario,step,acks,at,length,waited,delayed;static uint8_t rx[700];
static bool send_packet(const uint8_t *p,unsigned n)
{
    if(n==4) {
        assert(p[0]==(0x80|((step+1)&7)) && !p[1] && !p[2] && p[3]==p[0]);
        acks++;return scenario!=4 || step!=4;
    }
    assert(step<KWMI_STEP_COUNT);
    if(acks) step=acks;
    const struct kwmi_command *cmd=&kwmi_commands[step];
    unsigned seq=(step+1)&7,ack=step&7;
    assert(n==cmd->tx_len+6u && p[0]==(0x80|(seq<<3)|ack));
    assert(p[1]==0x40 && p[2]==cmd->tx_len && p[3]==(uint8_t)(p[0]+p[1]+p[2]));
    assert(!memcmp(p+4,cmd->tx,cmd->tx_len));
    assert(kwst_crc(p+4,cmd->tx_len)==(p[n-2]|(p[n-1]<<8)));
    if(scenario==1 && step==0) return false;
    at=0;length=cmd->reply_len;
    uint8_t payload[640];memcpy(payload,cmd->reply,length);
    if(scenario==2 && step==1) payload[4]=1;
    if(scenario==7 && step==1) {payload[5]=0x31;payload[6]=0x66;payload[7]=payload[8]=0;length=9;}
    if(scenario>=10 && step==5) {
        length=scenario==15?640:558;
        for(unsigned i=6;i<length;i++) payload[i]=(uint8_t)i;
        payload[2]=(uint8_t)(length-4);payload[3]=(uint8_t)((length-4)>>8);
        if(scenario==11) payload[2]^=1;
        if(scenario==12) payload[4]=1;
    }
    if(scenario==16 && step==6) {memset(payload+length,0,100-length);length=100;}
    length=kwst_encode(rx,sizeof(rx),seq,seq,4,payload,length);
    if(scenario==3 && step==5) length=0;
    if(scenario==5 && step==8) rx[length-1]^=1;
    if(scenario==6 && step==9) {rx[0]^=1;rx[3]=(uint8_t)(rx[0]+rx[1]+rx[2]);}
    if((scenario==8 || scenario==9) && step==5) {rx[0]=0xb6;rx[1]=0x70;rx[2]=65;rx[3]=0x67;memset(rx+4,0x41,65);rx[69]=rx[70]=0;length=71;}
    if(scenario==13 && step==5) rx[length-1]^=1;
    if(scenario==14 && step==5) {rx[0]=0xb6;rx[1]=0x42;rx[2]=0x81;rx[3]=0x79;length=4;}
    return true;
}
static int read_byte(unsigned us) {assert(us==100);waited+=us;return at<length?rx[at++]:scenario==9 && step==5?0x41:-1;}
static void delay_us(unsigned us) {delayed+=us;}
int main(void)
{
    struct kwmt_io io={send_packet,read_byte,delay_us};
    unsigned cases=10;
#if defined(PROBE_WIFI_INIT_EXTENDED)
    cases=17;
#endif
    for(scenario=0;scenario<cases;scenario++) {
        step=acks=at=length=waited=delayed=0;
        struct kwst_parser stp;kwst_init(&stp);stp.expected=1;stp.ack=0;stp.peer_ack=0;
        struct kwmi_result r;kwmi_run(&io,&stp,&r);
        assert(r.complete==(scenario==0 || scenario==7 || scenario==10 || scenario==15));assert(waited<3100000);
        if(r.complete) assert(r.completed==10 && acks==10 && delayed==5000);
        if(scenario==1) assert(r.error==1 && r.completed==0);
        if(scenario==2) assert(r.error==5 && r.completed==1);
        if(scenario==3) assert(r.error==6 && r.completed==5 && r.steps[5].sent);
        if(scenario==4) assert(r.error==4 && r.completed==4);
        if(scenario==5) assert(r.error==3 && r.completed==8);
        if(scenario==6) assert(r.error==5 && r.completed==9);
        if(scenario==8) {
            assert(r.error==3 && r.completed==5 && r.failure_length==65 && !r.failure_at && r.failure_header==0x674170b6);
            assert(!memcmp(r.raw+r.rx_count-71,rx,71));
        }
        assert(r.rx_count<=sizeof(r.raw));
        if(scenario==9) assert(r.error==3 && r.completed==5 && r.rx_count==sizeof(r.raw) && r.raw[r.rx_count-1]==0x41 && acks==5);
        if(scenario==10 || scenario==15) assert(r.steps[5].length==(scenario==15?640:558));
        if(scenario==11 || scenario==12) assert(r.error==5 && r.completed==5);
        if(scenario==13 || scenario==14) assert(r.error==3 && r.completed==5);
        if(scenario==14) assert(r.failure_length==641);
        if(scenario==16) assert(r.error==5 && r.completed==6);
        printf("WMT init case %u PASS\n",scenario);
    }
    return 0;
}
