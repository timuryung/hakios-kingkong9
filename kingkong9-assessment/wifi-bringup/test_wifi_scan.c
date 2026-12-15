#include <assert.h>
#include <string.h>
#include <stdio.h>
#include "../../xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/mtk_wifi_scan.h"
/* Model the gen4m field alignment separately from the byte encoder. */
struct ssid { uint32_t length; uint8_t text[32]; };
struct channel { uint8_t band, number; };
struct request {
    uint8_t seq,bss,kind,ssid_type,ssids,probes,flags,ver;
    struct ssid primary[4];
    uint16_t probe_delay,dwell,timeout;
    uint8_t channel_type,channels;
    struct channel first[32];
    uint16_t ie_len;
    uint8_t ie[600],extra_channels,extra_ssids;
    uint16_t min_dwell;
    struct channel more[32];
    struct ssid secondary[6];
    uint8_t mac[6],random[6],extra[4][6],short_count,match_chan[4],match_ssid[4],reserved[31];
};
int main(void) {
    uint8_t buf[sizeof(struct request)+2];
    assert(sizeof(struct request)==WF_SCAN_V2_BYTES);
    memset(buf,0xa5,sizeof buf);
    assert(!wf_scan_passive(buf,1187,1) && !wf_scan_passive(buf,1188,0));
    for (unsigned i=0;i<sizeof buf;i++) assert(buf[i]==0xa5);
    for (unsigned i=1;i<=255;i++) {
        struct request expected;
        memset(&expected,0,sizeof expected);
        expected.seq=i;expected.ssid_type=1;expected.flags=2;expected.ver=1;
        assert(wf_scan_passive(buf+1,sizeof buf-2,i));
        assert(!memcmp(buf+1,&expected,sizeof expected) && buf[0]==0xa5 && buf[1189]==0xa5);
    }
    uint8_t event[12]={33,0,0,0,11,0,2,0,0x45,0x23,1,0};
    struct wf_scan_report result={0};
    for(unsigned n=0;n<12;n++) assert(!wf_scan_done(event,n,33,&result));
    assert(!wf_scan_done(event,12,32,&result));
    assert(wf_scan_done(event,12,33,&result));
    assert(result.beacons==0x12345 && result.channels==11 && result.version==2);
    event[4]=0;assert(!wf_scan_done(event,12,33,&result));
    event[4]=65;assert(!wf_scan_done(event,12,33,&result));
    assert(result.channels==11);
    puts("PASS MT6789 scan request ABI, all sequences, bounded completion event");
}
