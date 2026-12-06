#include <assert.h>
#include <stdio.h>
#include "kingkong9_keys_protocol.h"
static uint32_t status,top;static uint64_t ticks;static unsigned mode,writes;
static uint32_t read_reg(unsigned at) {
    if (at==KK9_PWR_STATUS) return status;
    assert(at==KK9_PWR_DATA);return top;
}
static void write_reg(unsigned at,uint32_t v) {
    writes++;
    if (at==KK9_PWR_CMD) {
        assert(v==0x28 && !(v&(1u<<29)));assert(kk9_fsm(status)==0);
        status=(1u<<15)|(mode==1?2u:6u)<<1;
    } else {
        assert(at==KK9_PWR_CLEAR && v==1 && kk9_fsm(status)==6);
        if (mode!=2) status=1u<<15;
    }
}
static uint64_t now(void) {return ticks++;}
static struct kk9_key_io io;
static void reset(unsigned fault) {
    status=1u<<15;top=0xa;ticks=0;writes=0;mode=fault;
    io=(struct kk9_key_io){.read=read_reg,.write=write_reg,.ticks=now,.timeout=10};
}
int main(void) {
    uint32_t value=0;
    reset(0);assert(kk9_read_topstatus(&io,&value)==KK9_KEY_OK && value==0xa && writes==2 && !io.pending);
    reset(0);status=0;assert(kk9_read_topstatus(&io,&value)==KK9_KEY_NOT_INITIALIZED && writes==0);
    reset(0);status|=6u<<1;assert(kk9_read_topstatus(&io,&value)==KK9_KEY_BUSY && writes==0);
    reset(1);assert(kk9_read_topstatus(&io,&value)==KK9_KEY_TIMEOUT && writes==1 && io.pending);
    assert(!kk9_drain(&io));status=(1u<<15)|(6u<<1);assert(kk9_drain(&io) && !io.pending && writes==2);
    reset(2);assert(kk9_read_topstatus(&io,&value)==KK9_KEY_TIMEOUT && io.pending);
    mode=0;assert(kk9_drain(&io) && !io.pending);
    reset(0);top=0xffff;assert(kk9_read_topstatus(&io,&value)==KK9_KEY_INVALID && !io.pending);
    assert(kk9_pressed(0xffff,0xa)==0);
    assert(kk9_pressed(0xfffe,0xa)==1);
    assert(kk9_pressed(0xffff,2)==2);
    assert(kk9_pressed(0xffff,8)==4);
    assert(kk9_pressed(0xfffe,0)==7);
    struct kk9_debounce d={0};
    assert(!kk9_debounce_step(&d,4) && !d.primed);
    assert(!kk9_debounce_step(&d,0) && d.primed);
    assert(!kk9_debounce_step(&d,1));assert(!kk9_debounce_step(&d,0));
    assert(!kk9_debounce_step(&d,1));assert(kk9_debounce_step(&d,1)==1 && d.stable==1);
    assert(!kk9_debounce_step(&d,1));assert(!kk9_debounce_step(&d,0));
    assert(kk9_debounce_step(&d,0)==1 && !d.stable);
    puts("PASS: read-only command allowlist, idle/init gates, timeout and drain, key mapping, held-at-boot and bounce/release");
}
