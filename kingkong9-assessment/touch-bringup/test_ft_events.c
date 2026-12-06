#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "kingkong9_ft_events.h"
static struct {unsigned type,id,x,y;} events[32];static unsigned count;
static void post(uint32_t type,uint32_t id,uint32_t x,uint32_t y) {
    assert(count<32 && x<=65535 && y<=65535);
    events[count].type=type;events[count].id=id;events[count].x=x;events[count++].y=y;
}
static void contact(uint8_t *p,unsigned id,unsigned event,unsigned x,unsigned y) {
    p[0]=(event<<6)|(x>>8);p[1]=x;p[2]=(id<<4)|(y>>8);p[3]=y;p[4]=p[5]=0;
}
int main(void) {
    uint8_t b[62];memset(b,0xff,sizeof(b));b[0]=0;b[1]=2;
    struct kk9_ft_state s={0};
    contact(b+2,0,0,0,0);contact(b+8,9,2,1080,2408);
    assert(kk9_ft_apply(b,62,&s,post) && count==2);
    assert(events[0].type==HAKIOS_TOUCH_DOWN && events[0].x==0 && events[0].y==0);
    assert(events[1].id==9 && events[1].x==65535 && events[1].y==65535);
    assert(kk9_ft_apply(b,62,&s,post) && count==2); /* cached frame */
    contact(b+2,9,2,1080,2408);contact(b+8,0,2,540,1204);
    assert(kk9_ft_apply(b,62,&s,post) && count==3);
    assert(events[2].type==HAKIOS_TOUCH_MOVE && events[2].id==0 && events[2].x==32767 && events[2].y==32767);
    b[1]=1;contact(b+2,9,1,1,1); /* release retains that finger's last position */
    assert(kk9_ft_apply(b,62,&s,post) && count==4);
    assert(events[3].type==HAKIOS_TOUCH_UP && events[3].id==9 && events[3].x==65535 && events[3].y==65535);
    struct kk9_ft_state saved=s;memset(b,0xff,62);
    assert(!kk9_ft_apply(b,62,&s,post) && count==4 && memcmp(&s,&saved,sizeof(s))==0);
    kk9_ft_cancel(&s,post);assert(count==5 && events[4].id==0 && events[4].type==HAKIOS_TOUCH_UP);
    kk9_ft_cancel(&s,post);assert(count==5);
    b[0]=b[1]=0;assert(kk9_ft_apply(b,62,&s,post) && count==5);
    puts("PASS: per-finger down/move/up, cached frames, ID reordering, coordinate normalization, invalid-frame atomicity and cancellation");
}
