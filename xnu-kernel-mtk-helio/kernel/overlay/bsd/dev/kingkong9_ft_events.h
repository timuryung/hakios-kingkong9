/* Validated FT packets -> per-finger transitions for the Hakios input queue. */
#ifndef KINGKONG9_FT_EVENTS_H
#define KINGKONG9_FT_EVENTS_H
#include <sys/hakios_input.h>
#include "kingkong9_ft_packet.h"
struct kk9_ft_state { bool down[10]; uint16_t x[10],y[10]; };
typedef void (*kk9_ft_post)(uint32_t,uint32_t,uint32_t,uint32_t);
static void kk9_ft_emit(kk9_ft_post post,unsigned type,unsigned id,unsigned x,unsigned y)
{ post(type,id,x*65535u/1080u,y*65535u/2408u); }
static void kk9_ft_cancel(struct kk9_ft_state *s,kk9_ft_post post)
{
    for (unsigned i=0;i<10;i++) if (s->down[i]) {
        kk9_ft_emit(post,HAKIOS_TOUCH_UP,i,s->x[i],s->y[i]);s->down[i]=false;
    }
}
static bool kk9_ft_apply(const uint8_t *data,unsigned length,struct kk9_ft_state *s,kk9_ft_post post)
{
    struct kk9_ft_frame f;bool seen[10]={false};
    if (!kk9_ft_decode(data,length,&f)) return false;
    for (unsigned n=0;n<f.count;n++) {
        struct kk9_ft_contact *c=&f.contacts[n];
        if (c->event==1) continue;
        seen[c->id]=true;
    }
    /* Lift absent contacts before reusing their places in the HID report. */
    for (unsigned i=0;i<10;i++) if (s->down[i] && !seen[i]) {
        kk9_ft_emit(post,HAKIOS_TOUCH_UP,i,s->x[i],s->y[i]);s->down[i]=false;
    }
    for (unsigned n=0;n<f.count;n++) {
        struct kk9_ft_contact *c=&f.contacts[n];unsigned i=c->id;
        if (c->event==1) continue;
        if (!s->down[i] || s->x[i]!=c->x || s->y[i]!=c->y)
            kk9_ft_emit(post,s->down[i]?HAKIOS_TOUCH_MOVE:HAKIOS_TOUCH_DOWN,i,c->x,c->y);
        s->down[i]=true;s->x[i]=c->x;s->y[i]=c->y;
    }
    return true;
}
#endif
