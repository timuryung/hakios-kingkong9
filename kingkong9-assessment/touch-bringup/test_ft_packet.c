#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "kingkong9_ft_packet.h"
static void invalid(const uint8_t *b,unsigned n) {
    struct kk9_ft_frame f,old;
    memset(&f,0xa5,sizeof(f));old=f;
    assert(!kk9_ft_decode(b,n,&f));assert(memcmp(&f,&old,sizeof(f))==0);
}
int main(int argc,char **argv) {
    assert(argc==2);
    FILE *input=fopen(argv[1],"r");assert(input);
    char line[128];unsigned frames=0;
    while (fscanf(input,"%127s",line)==1) {
        assert(strlen(line)==124);
        uint8_t b[62];
        for (unsigned i=0;i<62;i++) { unsigned v;assert(sscanf(line+i*2,"%2x",&v)==1);b[i]=v; }
        struct kk9_ft_frame f;
        assert(kk9_ft_decode(b,62,&f));assert(f.active==(b[1]&15));frames++;
    }
    fclose(input);assert(frames==29);
    uint8_t b[62];memset(b,0xff,62);invalid(b,62);
    b[0]=b[1]=0;struct kk9_ft_frame f;assert(kk9_ft_decode(b,62,&f) && f.count==0);
    invalid(b,61);b[1]=0x10;invalid(b,62);b[1]=11;invalid(b,62);
    b[1]=1;b[2]=0;b[3]=0;b[4]=0;b[5]=0;
    assert(kk9_ft_decode(b,62,&f) && f.active==1);
    b[1]=0;invalid(b,62);b[1]=1;
    b[2]=0xc0;invalid(b,62);b[2]=0x04;b[3]=0x39;invalid(b,62);
    b[2]=0x04;b[3]=0x38;b[4]=0x09;b[5]=0x68;
    assert(kk9_ft_decode(b,62,&f) && f.contacts[0].x==1080 && f.contacts[0].y==2408);
    b[5]=0x69;invalid(b,62);b[5]=0x68;
    memcpy(b+8,b+2,6);b[1]=2;invalid(b,62); /* duplicate contact ID */
    b[10]=0x19;assert(kk9_ft_decode(b,62,&f) && f.active==2);
    b[8]|=0x40;b[1]=1;assert(kk9_ft_decode(b,62,&f) && f.count==2 && f.active==1);
    puts("PASS: 29 captured frames; unavailable, length, format, count, bounds, duplicates, release and two-contact cases");
}
