"""Execute the actual cancellation functions against a recording HID shim."""
import hashlib,json,re,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'xnu-kernel-mtk-helio/userland/src/inject.c').read_text()
def function(name):
    start=source.index('static void\n'+name+'(')
    brace=source.index('{',start);depth=1;end=brace+1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]
defines='\n'.join(line for line in source.splitlines() if re.match(r'#define (HID_USAGE_|HID_PAGE_CONSUMER|DIGITIZER_|FIELD_|MAX_FINGERS)',line))
prelude=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include "hakios_input.h"
typedef unsigned IOHIDServiceClientRef;
struct event { unsigned kind,mask,range,touch,index,identity,n; struct {unsigned mask,range,touch,index,identity;} child[10]; };
typedef struct event *IOHIDEventRef;
static struct event sent[64];static unsigned sent_count;
static uint32_t buttons_held;static bool lock_down;
static struct {bool touching,edge;double x,y;} fingers[10];
static uint64_t mach_absolute_time(void) {return 100000;}
static void publish_lock_button(bool down) {lock_down=down;}
static IOHIDEventRef make_event(unsigned kind,unsigned mask,unsigned range,unsigned touch,unsigned index,unsigned identity) {
    IOHIDEventRef e=calloc(1,sizeof(*e));assert(e);e->kind=kind;e->mask=mask;e->range=range;e->touch=touch;e->index=index;e->identity=identity;return e;
}
#define IOHIDEventCreateDigitizerEvent(a,b,c,d,e,f,g,h,i,j,k,l,m,n,o,p) make_event(0,f,n,o,d,e)
#define IOHIDEventCreateDigitizerFingerEvent(a,b,c,d,e,f,g,h,i,j,k,l,m) make_event(1,e,k,l,c,d)
#define IOHIDEventCreateKeyboardEvent(a,b,c,d,e,f) make_event(2,0,0,e,d,0)
static void IOHIDEventSetIntegerValue(IOHIDEventRef e,unsigned field,unsigned value) {(void)e;(void)field;(void)value;}
static void IOHIDEventAppendEvent(IOHIDEventRef hand,IOHIDEventRef finger,unsigned options) {
    (void)options;assert(hand->n<10);unsigned n=hand->n++;
    hand->child[n].mask=finger->mask;hand->child[n].range=finger->range;hand->child[n].touch=finger->touch;
    hand->child[n].index=finger->index;hand->child[n].identity=finger->identity;
}
static void IOHIDVirtualServiceClientDispatchEvent(unsigned service,IOHIDEventRef event) {(void)service;assert(sent_count<64);sent[sent_count++]=*event;}
#define CFRelease free
'''
test=r'''
int main(void) {
    fingers[0].touching=fingers[5].touching=true;fingers[0].edge=true;
    struct hakios_touch key={.type=HAKIOS_BUTTON_DOWN,.finger=HAKIOS_BUTTON_LOCK};
    send_button(2,&key);key.finger=HAKIOS_BUTTON_VOLUME_DOWN;send_button(2,&key);
    assert(lock_down && buttons_held==((1u<<1)|(1u<<3)));sent_count=0;
    cancel_input(1,2);
    assert(sent_count==3 && sent[0].kind==0 && sent[0].n==2);
    assert(!sent[0].touch && !sent[0].range);
    for(unsigned i=0;i<2;i++) assert(sent[0].child[i].mask==(DIGITIZER_RANGE|DIGITIZER_TOUCH|128) && !sent[0].child[i].touch && !sent[0].child[i].range);
    assert(sent[0].child[0].index==1 && sent[0].child[1].index==6);
    assert(sent[1].kind==2 && !sent[1].touch && sent[2].kind==2 && !sent[2].touch);
    assert(!fingers[0].touching && !fingers[5].touching && !fingers[0].edge && !buttons_held && !lock_down);
    cancel_input(1,2);assert(sent_count==3);
    key.type=HAKIOS_BUTTON_UP;send_button(2,&key);assert(sent_count==3);
    key.type=HAKIOS_BUTTON_DOWN;send_button(2,&key);key.type=HAKIOS_BUTTON_UP;send_button(2,&key);
    assert(sent_count==5 && sent[3].touch && !sent[4].touch);
    key.finger=99;send_button(2,&key);assert(sent_count==5);
    puts("PASS: actual cancellation sends one canceled hand, releases held buttons, clears state and ignores unmatched releases");
}
'''
out=Path('/home/port-builder/hakios-kingkong9/build/kk9-input-cancel-test.c')
out.write_text(prelude+'\n'+defines+'\n'+function('send_button')+'\n'+function('cancel_input')+'\n'+test)
binary=out.with_suffix('')
subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Wno-unused-variable','-fsanitize=address,undefined',
               '-I'+str(root/'xnu-kernel-mtk-helio/userland/src'),str(out),'-o',str(binary)],check=True)
subprocess.run([str(binary)],check=True)
(Path(__file__).parent/'input-cancellation-test.json').write_text(json.dumps({
    'actual_source_sha256':hashlib.sha256(source.encode()).hexdigest(),'test_passed':True,
    'scope':'Actual send_button and cancel_input functions; recording HID shim; address/undefined-behavior sanitizers',
    'cancel_bit_reference':'https://raw.githubusercontent.com/WebKit/WebKit/main/Source/WebCore/PAL/pal/spi/ios/IOKitSPIIOS.h',
    'cancel_event_reference':'https://raw.githubusercontent.com/WebKit/WebKit/main/Tools/WebKitTestRunner/ios/HIDEventGenerator.mm'
},indent=2)+'\n')
