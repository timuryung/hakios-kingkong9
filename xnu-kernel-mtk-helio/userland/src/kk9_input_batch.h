/* Only discard a move superseded by another move of the same contact.
 * Never cross that contact's down/up boundary; never discard button events. */
#ifndef KK9_INPUT_BATCH_H
#define KK9_INPUT_BATCH_H
#include <stdbool.h>
#include "hakios_input.h"
struct kk9_input_epoch { uint64_t discard_through; bool recovering; };
enum { KK9_INPUT_DROP, KK9_INPUT_SEND, KK9_INPUT_CANCEL };
static unsigned
kk9_input_gate(struct kk9_input_epoch *s,const struct hakios_touch *t,uint64_t now,uint64_t max_age)
{
    if (t->time>now || now-t->time>max_age) {
        bool first=!s->recovering;
        s->recovering=true;s->discard_through=now;
        return first?KK9_INPUT_CANCEL:KK9_INPUT_DROP;
    }
    if (s->recovering) {
        if (t->time<=s->discard_through ||
            (t->type!=HAKIOS_TOUCH_DOWN && t->type!=HAKIOS_BUTTON_DOWN)) return KK9_INPUT_DROP;
        s->recovering=false;
    }
    return KK9_INPUT_SEND;
}
static bool
kk9_move_superseded(const struct hakios_touch *batch,unsigned count,unsigned index)
{
    if (index>=count || batch[index].type!=HAKIOS_TOUCH_MOVE) return false;
    for (unsigned j=index+1;j<count;j++) {
        if (batch[j].type>=HAKIOS_TOUCH_DOWN && batch[j].type<=HAKIOS_TOUCH_UP &&
            batch[j].finger==batch[index].finger)
            return batch[j].type==HAKIOS_TOUCH_MOVE;
    }
    return false;
}
#endif
