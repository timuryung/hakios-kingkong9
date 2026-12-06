#include <assert.h>
#include <stdio.h>
#include "kk9_input_batch.h"
#define EVENT(t,f) {.type=(t),.finger=(f)}
int main(void) {
    struct hakios_touch b[]={EVENT(1,0),EVENT(2,0),EVENT(2,1),EVENT(2,0),
        EVENT(4,0),EVENT(2,1),EVENT(3,0),EVENT(1,0),EVENT(2,0),EVENT(3,0),EVENT(5,0)};
    unsigned n=sizeof(b)/sizeof(b[0]),kept=0;
    for (unsigned i=0;i<n;i++) {
        bool skip=kk9_move_superseded(b,n,i);
        assert(skip==(i==1 || i==2));
        if (!skip) kept++;
    }
    assert(kept==9);
    assert(!kk9_move_superseded(b,n,n));
    assert(!kk9_move_superseded(b,0,0));
    struct hakios_touch full[64];
    for(unsigned i=0;i<64;i++) full[i]=(struct hakios_touch)EVENT(2,0);
    for(unsigned i=0;i<64;i++) assert(kk9_move_superseded(full,64,i)==(i<63));
    full[31].type=HAKIOS_TOUCH_UP;full[32].type=HAKIOS_TOUCH_DOWN;
    assert(!kk9_move_superseded(full,64,30));
    assert(!kk9_move_superseded(full,64,31));
    assert(!kk9_move_superseded(full,64,32));
    struct kk9_input_epoch state={0};
    struct hakios_touch t={.type=HAKIOS_TOUCH_DOWN,.time=1000};
    assert(kk9_input_gate(&state,&t,1500,500)==KK9_INPUT_SEND);
    assert(kk9_input_gate(&state,&t,1501,500)==KK9_INPUT_CANCEL);
    assert(state.recovering && state.discard_through==1501);
    assert(kk9_input_gate(&state,&t,2000,500)==KK9_INPUT_DROP);
    t.time=2000;t.type=HAKIOS_TOUCH_DOWN;
    assert(kk9_input_gate(&state,&t,2001,500)==KK9_INPUT_DROP);
    t.time=2001;t.type=HAKIOS_TOUCH_MOVE;
    assert(kk9_input_gate(&state,&t,2002,500)==KK9_INPUT_DROP);
    t.type=HAKIOS_TOUCH_UP;
    assert(kk9_input_gate(&state,&t,2002,500)==KK9_INPUT_DROP);
    t.type=HAKIOS_BUTTON_UP;
    assert(kk9_input_gate(&state,&t,2002,500)==KK9_INPUT_DROP);
    t.type=HAKIOS_TOUCH_DOWN;
    assert(kk9_input_gate(&state,&t,2002,500)==KK9_INPUT_SEND && !state.recovering);
    t.type=HAKIOS_TOUCH_UP;
    assert(kk9_input_gate(&state,&t,2003,500)==KK9_INPUT_SEND);
    t.time=4000;
    assert(kk9_input_gate(&state,&t,3000,500)==KK9_INPUT_CANCEL);
    t.time=3001;t.type=HAKIOS_BUTTON_DOWN;
    assert(kk9_input_gate(&state,&t,3002,500)==KK9_INPUT_SEND);
    puts("PASS: stale backlog cancels once, skips old gestures and unmatched continuations, resumes on a fresh down");
    puts("PASS: coalesced moves; two contacts, lifts/reuse, buttons and batch boundaries preserved");
}
