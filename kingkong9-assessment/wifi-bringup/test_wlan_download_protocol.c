#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_download_protocol.h"
int main(void)
{
    uint8_t out[2114],original[2114],payload[2048];
    memset(out,0xa5,sizeof(out));memcpy(original,out,sizeof(out));
    for(unsigned i=0;i<2048;i++)payload[i]=(uint8_t)(i*13+7);
    const uint32_t addresses[]={0x77000,0x02013400,0x40100000},sizes[]={3728,272,9824};
    for(unsigned i=0;i<3;i++) {
        assert(kwdl_config(out,76,7,i)==76);
        assert(out[0]==76 && out[3]==0x80 && out[5]==0xa0 && out[7]==2);
        assert(out[32]==44 && out[36]==1 && out[37]==0xa0 && out[39]==7);
        assert(kwr_le32(out+64)==addresses[i] && kwr_le32(out+68)==sizes[i] && kwr_le32(out+72)==0x8000000f);
        assert(out[76]==0xa5);
    }
    puts("PASS three exact encrypted-region configs");
    memcpy(out,original,sizeof(out));
    assert(!kwdl_config(out,75,1,0) && !kwdl_config(out,sizeof(out),1,3));
    assert(!memcmp(out,original,sizeof(out)));puts("PASS config guards preserve output");
    for(unsigned n=1;n<=2048;n++) {
        memset(out,0xa5,sizeof(out));assert(kwdl_data(out,n+64,255,payload,n)==n+64);
        assert(kwr_le16(out)==n+64 && kwr_le16(out+32)==n+32);
        assert(out[3]==0xf8 && out[5]==0xa0 && out[7]==3 && out[36]==0 && out[37]==0xa0 && out[39]==255);
        assert(!memcmp(out+64,payload,n) && out[n+64]==0xa5);
    }
    puts("PASS all bounded PDA chunk lengths and guard bytes");
    memcpy(out,original,sizeof(out));
    assert(!kwdl_data(out,2114,0,payload,2049) && !kwdl_data(out,2111,0,payload,2048));
    assert(!kwdl_data(out,2114,0,0,1) && !kwdl_data(out,2114,0,payload,0));
    assert(!memcmp(out,original,sizeof(out)));puts("PASS invalid PDA inputs");
    assert(kwdl_pending(out,64,8)==64 && out[36]==4 && out[39]==8 && out[32]==32);
    assert(kwdl_start(out,72,9)==72 && out[36]==2 && out[39]==9 && out[32]==40);
    assert(kwr_le32(out+64)==1 && kwr_le32(out+68)==0x77000);puts("PASS pending and explicit entry commands");
    uint8_t event[32]={32,0,0,0xe0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,12,0,0,0xe0,1,7};
    uint8_t status=0xff;
    assert(kwdl_status(event,32,7,1,&status) && status==0);
    for(unsigned n=0;n<32;n++)assert(!kwdl_status(event,n,7,1,&status));
    for(unsigned n=0;n<5;n++) {event[28]=(uint8_t)n;assert(kwdl_status(event,32,7,1,&status) && status==n);}
    assert(!kwdl_status(event,32,8,1,&status) && !kwdl_status(event,32,7,3,&status));
    event[24]=3;assert(kwdl_status(event,32,7,3,&status));
    event[20]=11;assert(!kwdl_status(event,32,7,3,&status));event[20]=13;assert(!kwdl_status(event,32,7,3,&status));
    puts("PASS complete status frames, truncation, declared lengths and stale replies");
}
