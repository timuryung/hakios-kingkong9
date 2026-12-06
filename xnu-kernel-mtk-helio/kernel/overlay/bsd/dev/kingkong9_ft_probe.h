/* Opt-in FT bring-up: mode 1 reads the ID; mode 2 polls validated reports. */
#include <kern/thread_call.h>
#include <pexpert/device_tree.h>
#include <arm/machine_routines.h>
#include "kingkong9_ft_i2c.h"
#include "kingkong9_ft_gpio.h"
#include "kingkong9_ft_events.h"
#include "kingkong9_ft_reset.h"
static vm_offset_t kk9_ft_gpio,kk9_ft_pad;
static bool kk9_ft_requested,kk9_ft_attempted,kk9_ft_restored,kk9_ft_clock_failed;
static unsigned kk9_ft_status=KK9_FT_ARGUMENT;
static uint8_t kk9_ft_id;
static uint64_t kk9_ft_half_period;
static unsigned kk9_ft_mode,kk9_ft_packets,kk9_ft_invalid,kk9_ft_failures;
static unsigned kk9_ft_downs,kk9_ft_moves,kk9_ft_ups;
static bool kk9_ft_active,kk9_ft_primed;
static thread_call_t kk9_ft_poll_call;
static thread_call_t kk9_ft_id_call;
static bool kk9_ft_reset_prepared,kk9_ft_reset_restored;
static struct kk9_ft_state kk9_ft_contacts;
/* Opt-in bounded calibration evidence, retained through noisy userspace logs. */
static unsigned kk9_ft_trace,kk9_ft_trace_down_count,kk9_ft_trace_bad_count;
static unsigned kk9_ft_bad_ff,kk9_ft_bad_format,kk9_ft_bad_standard;
static struct { uint32_t id,x,y; uint64_t ticks; } kk9_ft_trace_down[32];
static uint8_t kk9_ft_trace_bad[8][62];
static uint32_t kk9_ft_reg_read(unsigned bank,unsigned offset)
{ return rd(bank?kk9_ft_pad:kk9_ft_gpio,offset); }
static void kk9_ft_reg_write(unsigned bank,unsigned offset,uint32_t value)
{ wr(bank?kk9_ft_pad:kk9_ft_gpio,offset,value);__asm__ volatile("dsb sy":::"memory"); }
static struct kk9_ft_pins kk9_ft_pins={.read=kk9_ft_reg_read,.write=kk9_ft_reg_write};
static struct kk9_ft_reset kk9_ft_reset_state={.read=kk9_ft_reg_read,.write=kk9_ft_reg_write};
static void kk9_ft_low(unsigned pin,bool low) {kk9_ft_pin_low(&kk9_ft_pins,pin,low);}
static bool kk9_ft_high(unsigned pin) {return kk9_ft_pin_high(&kk9_ft_pins,pin);}
static uint64_t kk9_ft_ticks(void)
{ uint64_t v;__asm__ volatile("mrs %0,cntvct_el0":"=r"(v));return v; }
static void kk9_ft_delay(void)
{
    uint64_t start=kk9_ft_ticks();
    for (unsigned n=0;n<100000;n++) if (kk9_ft_ticks()-start>=kk9_ft_half_period) return;
    kk9_ft_clock_failed=true;
}
static struct kk9_ft_bus kk9_ft_bus={kk9_ft_low,kk9_ft_high,kk9_ft_delay,20};
static bool kk9_ft_transaction(uint8_t reg,uint8_t *buffer,unsigned length)
{
    boolean_t irq=ml_set_interrupts_enabled(FALSE);
    bool acquired=kk9_ft_pins_acquire(&kk9_ft_pins);
    if (acquired) {
        kk9_ft_status=kk9_ft_read(&kk9_ft_bus,reg,buffer,length);
    } else kk9_ft_status=KK9_FT_BUSY;
    kk9_ft_restored=kk9_ft_pins_restore(&kk9_ft_pins);
    ml_set_interrupts_enabled(irq);
    return acquired;
}
static void kk9_ft_post_event(uint32_t type,uint32_t id,uint32_t x,uint32_t y)
{
    if (kk9_ft_trace && type==HAKIOS_TOUCH_DOWN && kk9_ft_trace_down_count<32) {
        unsigned n=kk9_ft_trace_down_count++;
        kk9_ft_trace_down[n].id=id;kk9_ft_trace_down[n].x=x;
        kk9_ft_trace_down[n].y=y;kk9_ft_trace_down[n].ticks=kk9_ft_ticks();
    }
    if (type==HAKIOS_TOUCH_DOWN) kk9_ft_downs++;
    else if (type==HAKIOS_TOUCH_MOVE) kk9_ft_moves++;
    else if (type==HAKIOS_TOUCH_UP) kk9_ft_ups++;
    hakios_touch_post(type,id,x,y);
}
static void kk9_ft_poll(__unused thread_call_param_t a,__unused thread_call_param_t b)
{
    if (!kk9_ft_active) return;
    uint8_t bytes[62];struct kk9_ft_frame frame;
    kk9_ft_transaction(1,bytes,sizeof(bytes));
    if (kk9_ft_status || !kk9_ft_restored || kk9_ft_clock_failed) {
        kk9_ft_active=false;kk9_ft_failures++;
        kk9_ft_cancel(&kk9_ft_contacts,kk9_ft_post_event);
        boolean_t irq=ml_set_interrupts_enabled(FALSE);
        kk9_ft_reset_restored=kk9_ft_reset_restore(&kk9_ft_reset_state);
        ml_set_interrupts_enabled(irq);
        printf("KK9 FT polling stopped: status=%u restored=%u clock_failed=%u\n",kk9_ft_status,kk9_ft_restored,kk9_ft_clock_failed);
        return;
    }
    kk9_ft_packets++;
    if (!kk9_ft_decode(bytes,sizeof(bytes),&frame)) {
        if (kk9_ft_trace) {
            bool all_ff=true,seen=false;
            for (unsigned i=0;i<sizeof(bytes);i++) if (bytes[i]!=0xff) all_ff=false;
            if (all_ff) kk9_ft_bad_ff++;
            else if (bytes[1]>>4) kk9_ft_bad_format++;
            else kk9_ft_bad_standard++;
            for (unsigned i=0;i<kk9_ft_trace_bad_count;i++)
                if (!memcmp(bytes,kk9_ft_trace_bad[i],sizeof(bytes))) seen=true;
            if (!seen && kk9_ft_trace_bad_count<8)
                memcpy(kk9_ft_trace_bad[kk9_ft_trace_bad_count++],bytes,sizeof(bytes));
        }
        kk9_ft_invalid++;kk9_ft_cancel(&kk9_ft_contacts,kk9_ft_post_event);
    } else if (!kk9_ft_primed) {
        /* A finger held during boot must lift before it can operate iOS. */
        if (!frame.active) kk9_ft_primed=true;
    } else kk9_ft_apply(bytes,sizeof(bytes),&kk9_ft_contacts,kk9_ft_post_event);
    uint64_t deadline;clock_interval_to_deadline(32,NSEC_PER_MSEC,&deadline);
    if (kk9_ft_active) thread_call_enter_delayed(kk9_ft_poll_call,deadline);
}
static void kk9_ft_probe_call(__unused thread_call_param_t a,__unused thread_call_param_t b)
{
    if (!kk9_ft_reset_prepared) {
        boolean_t irq=ml_set_interrupts_enabled(FALSE);
        bool released=kk9_ft_reset_release(&kk9_ft_reset_state);
        kk9_ft_reset_prepared=true;
        if (!released) {
            kk9_ft_status=KK9_FT_BUSY;kk9_ft_restored=true;
            kk9_ft_reset_restored=kk9_ft_reset_restore(&kk9_ft_reset_state);
        }
        ml_set_interrupts_enabled(irq);
        if (!released) return;
        if (kk9_ft_reset_state.changed) {
            /* Bootloader held reset low. Allow startup without blocking IRQs;
             * no firmware write, rail change or reset pulse is needed. */
            uint64_t deadline;clock_interval_to_deadline(200,NSEC_PER_MSEC,&deadline);
            thread_call_enter_delayed(kk9_ft_id_call,deadline);return;
        }
    }
    kk9_ft_attempted=kk9_ft_transaction(0xa3,&kk9_ft_id,1);
    printf("KK9 FT ID probe: attempted=%u status=%u id=%#x restored=%u clock_failed=%u mode=%#x dir=%#x dout=%#x eh=%#x\n",
        kk9_ft_attempted,kk9_ft_status,kk9_ft_id,kk9_ft_restored,kk9_ft_clock_failed,
        kk9_ft_pins.mode,kk9_ft_pins.dir,kk9_ft_pins.dout,kk9_ft_pins.eh);
    if (kk9_ft_mode==2 && kk9_ft_attempted && !kk9_ft_status && kk9_ft_id==0x87 &&
        kk9_ft_restored && !kk9_ft_clock_failed && kk9_ft_poll_call) {
        kk9_ft_active=true;thread_call_enter(kk9_ft_poll_call);
    } else {
        boolean_t irq=ml_set_interrupts_enabled(FALSE);
        kk9_ft_reset_restored=kk9_ft_reset_restore(&kk9_ft_reset_state);
        ml_set_interrupts_enabled(irq);
    }
}
void kingkong9_ft_quiesce(void)
{
    if (!kk9_ft_requested) return;
    kk9_ft_active=false;
    if (kk9_ft_pins.owned) kk9_ft_restored=kk9_ft_pins_restore(&kk9_ft_pins);
    kk9_ft_reset_restored=kk9_ft_reset_restore(&kk9_ft_reset_state);
    char line[224];
    snprintf(line,sizeof(line),"KK9 FT final: attempted=%u status=%u id=%#x restored=%u clock_failed=%u\n",
        kk9_ft_attempted,kk9_ft_status,kk9_ft_id,kk9_ft_restored,kk9_ft_clock_failed);
    extern void loader_log_line(const char *);loader_log_line(line);
    snprintf(line,sizeof(line),"KK9 FT pins: mode=%#x dir=%#x dout=%#x eh=%#x resetmode=%#x din=%#x rejected=%#x\n",
        kk9_ft_pins.mode,kk9_ft_pins.dir,kk9_ft_pins.dout,kk9_ft_pins.eh,
        kk9_ft_pins.resetmode,kk9_ft_pins.din,kk9_ft_pins.rejected);
    loader_log_line(line);
    snprintf(line,sizeof(line),"KK9 FT reset: prepared=%u changed=%u original=%#x restored=%u\n",
        kk9_ft_reset_prepared,kk9_ft_reset_state.changed,kk9_ft_reset_state.original,kk9_ft_reset_restored);
    loader_log_line(line);
    if (kk9_ft_mode==2) {
        snprintf(line,sizeof(line),"KK9 FT touch final: packets=%u invalid=%u down=%u move=%u up=%u failures=%u primed=%u restored=%u\n",
            kk9_ft_packets,kk9_ft_invalid,kk9_ft_downs,kk9_ft_moves,kk9_ft_ups,kk9_ft_failures,kk9_ft_primed,kk9_ft_restored);
        loader_log_line(line);
    }
    if (kk9_ft_trace) {
        extern void hakios_touch_log_queue_stats(void);
        hakios_touch_log_queue_stats();
        snprintf(line,sizeof(line),"KK9 FT rejected: all_ff=%u format=%u standard=%u\n",
            kk9_ft_bad_ff,kk9_ft_bad_format,kk9_ft_bad_standard);loader_log_line(line);
        for (unsigned i=0;i<kk9_ft_trace_down_count;i++) {
            snprintf(line,sizeof(line),"KK9 FT calibration down: n=%u id=%u x=%u y=%u ticks=%llu\n",
                i,kk9_ft_trace_down[i].id,kk9_ft_trace_down[i].x,kk9_ft_trace_down[i].y,
                (unsigned long long)kk9_ft_trace_down[i].ticks);loader_log_line(line);
        }
        for (unsigned i=0;i<kk9_ft_trace_bad_count;i++) {
            char hex[125];static const char digits[]="0123456789abcdef";
            for (unsigned n=0;n<62;n++) {
                hex[n*2]=digits[kk9_ft_trace_bad[i][n]>>4];
                hex[n*2+1]=digits[kk9_ft_trace_bad[i][n]&15];
            }
            hex[124]=0;
            snprintf(line,sizeof(line),"KK9 FT rejected sample %u: %s\n",i,hex);loader_log_line(line);
        }
    }
}
static void kingkong9_ft_start(void)
{
    unsigned mode=0,cpus=0;
    if (!PE_parse_boot_argn("kk9_ft_probe",&mode,sizeof(mode)) || !mode) return;
    DTEntry chosen;void *value;unsigned size;
    uint64_t expected[4]={0x10005000,0x1000,0x11e20000,0x1000};
    if (mode>2 || !PE_parse_boot_argn("cpus",&cpus,sizeof(cpus)) || cpus!=1 ||
        SecureDTLookupEntry(NULL,"/chosen",&chosen)!=kSuccess ||
        SecureDTGetProperty(chosen,"darwin-board",&value,&size)!=kSuccess ||
        size!=10 || memcmp(value,"kingkong9",10)!=0 ||
        SecureDTGetProperty(chosen,"kingkong9-ft-probe",&value,&size)!=kSuccess ||
        size!=sizeof(expected) || memcmp(value,expected,sizeof(expected))!=0) return;
    uint64_t frequency;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(frequency));
    if (frequency<1000000 || frequency>1000000000) return;
    kk9_ft_half_period=(frequency+199999)/200000;
    kk9_ft_gpio=ml_io_map(expected[0],expected[1]);kk9_ft_pad=ml_io_map(expected[2],expected[3]);
    if (!kk9_ft_gpio || !kk9_ft_pad) return;
    kk9_ft_id_call=thread_call_allocate(kk9_ft_probe_call,NULL);
    if (!kk9_ft_id_call) return;
    if (mode==2) {
        kk9_ft_poll_call=thread_call_allocate(kk9_ft_poll,NULL);
        if (!kk9_ft_poll_call) return;
    }
    PE_parse_boot_argn("kk9_ft_trace",&kk9_ft_trace,sizeof(kk9_ft_trace));
    kk9_ft_mode=mode;kk9_ft_requested=true;thread_call_enter(kk9_ft_id_call);
}
