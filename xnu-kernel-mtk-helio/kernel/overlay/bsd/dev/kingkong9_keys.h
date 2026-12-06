/* Bounded single-core KINGKONG9 button bring-up; included by mtk_keys.c. */
#include <kern/thread_call.h>
#include <pexpert/device_tree.h>
#include <arm/machine_routines.h>
#include "kingkong9_keys_protocol.h"
static vm_offset_t kk9_kpd,kk9_pwrap;
static thread_call_t kk9_key_call;
static bool kk9_keys_active,kk9_keys_ever;
static unsigned kk9_key_mode,kk9_key_failures,kk9_key_down[3],kk9_key_up[3];
static struct kk9_debounce kk9_deb;
static uint32_t kk9_io_read(unsigned at) { return rd(kk9_pwrap,at); }
static void kk9_io_write(unsigned at,uint32_t value) {
    wr(kk9_pwrap,at,value);__asm__ volatile("dsb sy":::"memory");
}
static uint64_t kk9_ticks(void) { uint64_t v;__asm__ volatile("mrs %0,cntvct_el0":"=r"(v));return v; }
static struct kk9_key_io kk9_io={.read=kk9_io_read,.write=kk9_io_write,.ticks=kk9_ticks};
static void kk9_key_poll(__unused thread_call_param_t a,__unused thread_call_param_t b)
{
    if (!kk9_keys_active) return;
    uint32_t top=0;
    /* The build requires cpus=1. A bounded transaction finishes before a timer
     * can switch away to loader_return; the PMIC never gets a write command. */
    boolean_t irq=ml_set_interrupts_enabled(FALSE);
    uint32_t keypad=rd(kk9_kpd,4);
    unsigned result=kk9_read_topstatus(&kk9_io,&top);
    ml_set_interrupts_enabled(irq);
    if (result!=KK9_KEY_OK) {
        kk9_key_failures++;kk9_keys_active=false;
        printf("KK9 keys: stopped, transaction status=%u pending=%u\n",result,kk9_io.pending);
        return;
    }
    unsigned changed=kk9_debounce_step(&kk9_deb,kk9_pressed(keypad,top));
    static const unsigned buttons[3]={HAKIOS_BUTTON_VOLUME_UP,HAKIOS_BUTTON_VOLUME_DOWN,HAKIOS_BUTTON_LOCK};
    for (unsigned i=0;i<3;i++) if (changed&(1u<<i)) {
        bool down=(kk9_deb.stable&(1u<<i))!=0;
        if (down) kk9_key_down[i]++;else kk9_key_up[i]++;
        printf("KK9 keys: button=%u %s keypad=%#x top=%#x deliver=%u\n",buttons[i],down?"down":"up",keypad,top,kk9_key_mode==2);
        if (kk9_key_mode==2) hakios_touch_post(down?HAKIOS_BUTTON_DOWN:HAKIOS_BUTTON_UP,buttons[i],0,0);
    }
    uint64_t deadline;clock_interval_to_deadline(20,NSEC_PER_MSEC,&deadline);
    if (kk9_keys_active) thread_call_enter_delayed(kk9_key_call,deadline);
}
/* Called with IRQs masked, immediately before the return-to-loader jump. */
void kingkong9_keys_quiesce(void)
{
    if (!kk9_keys_ever) return;
    kk9_keys_active=false;
    bool drained=kk9_drain(&kk9_io);
    char line[240];
    snprintf(line,sizeof(line),"KK9 keys final: mode=%u up=%u/%u down=%u/%u power=%u/%u failures=%u drained=%u\n",
        kk9_key_mode,kk9_key_down[0],kk9_key_up[0],kk9_key_down[1],kk9_key_up[1],kk9_key_down[2],kk9_key_up[2],kk9_key_failures,drained);
    extern void loader_log_line(const char *);
    loader_log_line(line);
}
static bool kingkong9_keys_start(void)
{
    unsigned mode=0,cpus=0;
    if (!PE_parse_boot_argn("kk9_keys",&mode,sizeof(mode)) || mode==0) return false;
    DTEntry chosen;void *value;unsigned size;
    uint64_t expected[4]={0x10010000,0x1000,0x10026000,0x1000};
    if (mode>2 || !PE_parse_boot_argn("cpus",&cpus,sizeof(cpus)) || cpus!=1 ||
        SecureDTLookupEntry(NULL,"/chosen",&chosen)!=kSuccess ||
        SecureDTGetProperty(chosen,"darwin-board",&value,&size)!=kSuccess ||
        size!=10 || memcmp(value,"kingkong9",10)!=0 ||
        SecureDTGetProperty(chosen,"kingkong9-keys",&value,&size)!=kSuccess ||
        size!=sizeof(expected) || memcmp(value,expected,sizeof(expected))!=0) {
        printf("KK9 keys: rejected board/range/CPU configuration\n");return true;
    }
    uint64_t frequency;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(frequency));
    if (frequency<1000000 || frequency>1000000000) return true;
    kk9_kpd=ml_io_map(expected[0],expected[1]);kk9_pwrap=ml_io_map(expected[2],expected[3]);
    if (!kk9_kpd || !kk9_pwrap) return true;
    kk9_io.timeout=frequency/2000; /* 500 us per FSM transition */
    kk9_key_call=thread_call_allocate(kk9_key_poll,NULL);
    if (!kk9_key_call) return true;
    kk9_key_mode=mode;kk9_keys_active=kk9_keys_ever=true;
    printf("KK9 keys: polling at 20 ms, mode=%u, keypad=%#x PMIC status=%#x\n",mode,rd(kk9_kpd,4),rd(kk9_pwrap,KK9_PWR_STATUS));
    thread_call_enter(kk9_key_call);return true;
}
