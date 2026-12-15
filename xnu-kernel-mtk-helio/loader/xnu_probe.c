/* Bounded kernel-checkpoint loader. Optional read-only peripheral snapshots.
 * The host parses and bounds-checks Mach-O segments, then provides a flat image
 * and generated constants. Cache/MMU return handling is in xnu_probe_start.S.
 */
#include <stdint.h>
#include "checkpoint_config.h"
#if defined(PROBE_WIFI_XNU_HANDOFF)
#if !defined(PROBE_WIFI_WLAN_CAPABILITY) || defined(PROBE_WIFI_WLAN_LISTEN) || !defined(PROBE_XNU_FB) || PROBE_CHECKPOINT != 54
#error "Wi-Fi handoff requires the bounded display build and dedicated capability callback"
#endif
#include "kingkong9_wifi_resume.h"
#define probe_returned kk9_finish
#endif

extern uint8_t _start[];
extern uint8_t probe_vectors[];
extern void probe_return(void);
extern void probe_enter(uint64_t entry, uint64_t args) __attribute__((noreturn));
extern void probe_chain(uint64_t dtb, uint64_t dst, uint64_t src, uint64_t len,
    uint64_t entry, uint64_t stub) __attribute__((noreturn));
static uint64_t android_dtb;
static uint64_t saved_vbar, saved_sctlr, saved_tcr, saved_mair, saved_ttbr0, saved_ttbr1, saved_cpacr;
static uint64_t saved_cntv_ctl, saved_cntv_cval, saved_cntp_ctl, saved_cntp_cval, saved_cntkctl;
#if PROBE_CHECKPOINT >= 21
#if !defined(PROBE_GICD) || !defined(PROBE_GICR)
#error Interrupt checkpoints require measured GIC addresses
#endif
static uint64_t saved_sre, saved_pmr, saved_bpr, saved_grpen, saved_ap1;
static uint32_t saved_gicd_ctl, saved_group, saved_mod, saved_enable, saved_pending, saved_waker;
static uint8_t saved_priority, gic_saved;
static uint8_t gic_restored;
#define TIMER_BIT (1u << 27)
static void restore_gic(void)
{
	if (!gic_saved) return;
	/* DAIF remains masked. Disable our source before restoring its configuration. */
	__asm__ volatile("msr cntv_ctl_el0, %0; msr icc_igrpen1_el1, xzr; isb" : : "r"(2ULL) : "memory");
	*(volatile uint32_t *)(PROBE_GICR + 0x10180) = TIMER_BIT;
	*(volatile uint32_t *)(PROBE_GICR + 0x10080) = saved_group;
	*(volatile uint32_t *)(PROBE_GICR + 0x10d00) = saved_mod;
	*(volatile uint8_t *)(PROBE_GICR + 0x1041b) = saved_priority;
	if (!(saved_pending & TIMER_BIT)) *(volatile uint32_t *)(PROBE_GICR + 0x10280) = TIMER_BIT;
	if (saved_enable & TIMER_BIT) *(volatile uint32_t *)(PROBE_GICR + 0x10100) = TIMER_BIT;
	*(volatile uint32_t *)(PROBE_GICD + 0) = saved_gicd_ctl;
	*(volatile uint32_t *)(PROBE_GICR + 0x14) = saved_waker;
	__asm__ volatile("dsb sy; msr icc_ap1r0_el1, %0; msr icc_pmr_el1, %1;"
	    "msr icc_bpr1_el1, %2; msr icc_igrpen1_el1, %3; msr icc_sre_el1, %4; isb"
	    : : "r"(saved_ap1), "r"(saved_pmr), "r"(saved_bpr), "r"(saved_grpen), "r"(saved_sre) : "memory");
	uint64_t sre, pmr, bpr, grpen, ap1;
	__asm__ volatile("mrs %0, icc_sre_el1; mrs %1, icc_pmr_el1; mrs %2, icc_bpr1_el1;"
	    "mrs %3, icc_igrpen1_el1; mrs %4, icc_ap1r0_el1"
	    : "=r"(sre), "=r"(pmr), "=r"(bpr), "=r"(grpen), "=r"(ap1));
	gic_restored = sre == saved_sre && pmr == saved_pmr && bpr == saved_bpr &&
	    grpen == saved_grpen && ap1 == saved_ap1 &&
	    *(volatile uint32_t *)(PROBE_GICD + 0) == saved_gicd_ctl &&
	    *(volatile uint32_t *)(PROBE_GICR + 0x14) == saved_waker &&
	    *(volatile uint32_t *)(PROBE_GICR + 0x10080) == saved_group &&
	    *(volatile uint32_t *)(PROBE_GICR + 0x10d00) == saved_mod &&
	    (*(volatile uint32_t *)(PROBE_GICR + 0x10100) & TIMER_BIT) == (saved_enable & TIMER_BIT) &&
	    *(volatile uint8_t *)(PROBE_GICR + 0x1041b) == saved_priority;
}
#endif
static uint32_t log_at;
static uint8_t cpu_saved;

static void putc(char c)
{
	volatile uint32_t *header = (volatile uint32_t *)PROBE_CONSOLE;
	volatile uint8_t *data = (volatile uint8_t *)(PROBE_CONSOLE + 12);
	if (log_at >= PROBE_CONSOLE_SIZE - 12) return;
	data[log_at++] = (uint8_t)c;
	header[1] = log_at;
	header[2] = log_at;
	header[0] = 0x43474244u;
}
static void puts(const char *p) { while (*p) putc(*p++); }
static void hex(uint64_t v)
{
	puts("0x");
	for (int shift = 60; shift >= 0; shift -= 4) putc("0123456789abcdef"[(v >> shift) & 15]);
}
#if defined(PROBE_WIFI_SUPPLIES)
#include "kingkong9_wifi_supplies.h"
#if defined(PROBE_WIFI_POWER)
#include "kingkong9_wifi_power.h"
static struct kwp_result kwp_native_result;
#if defined(PROBE_WIFI_FIRMWARE)
#include "kingkong9_wifi_firmware.h"
static struct kwf_result kwf_native_result;
#if defined(PROBE_WIFI_MCU)
#include "kingkong9_wifi_mcu.h"
static struct kwm_result kwm_native_result;
#if defined(PROBE_WIFI_BTIF)
#include "kingkong9_wifi_btif.h"
static struct kwb_result kwb_native_result;
static void kwb_native_write8(uint64_t a,uint8_t b) {*(volatile uint8_t *)a=b;__asm__ volatile("dsb sy":::"memory");}
#if defined(PROBE_WIFI_STP)
#if defined(PROBE_WIFI_INIT_EXTENDED)
#define KWS_STP_ROOM 640u
#endif
#include "kingkong9_wifi_wmt_pio.h"
static struct kwmt_result kwmt_native_result;
#if defined(PROBE_WIFI_INIT)
#include "kingkong9_wifi_init.h"
static struct kwmi_result kwmi_native_result;
#if defined(PROBE_WIFI_WLAN_STATE)
#include "kingkong9_wifi_wlan_state.h"
static struct kwls_result kwls_native_result;
#if defined(PROBE_WIFI_WLAN_ROM)
#include "kingkong9_wifi_wlan_rom.h"
static struct kwrom_result kwrom_native_result;
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
#include "kingkong9_wifi_download.h"
static struct kwdl_result kwdl_native_result;
#if defined(PROBE_WIFI_WLAN_CAPABILITY)
#include "kingkong9_wifi_capability.h"
static struct kwcp_result kwcp_native_result;
#if defined(PROBE_WIFI_XNU_HANDOFF)
#include "kingkong9_wifi_handoff.h"
static bool kk9_returned;
static void kk9_wlan_enter(struct kws_io *io)
{
    struct kwcp_result *cap=&kwcp_native_result;
    if(!cap->verified || cap->error || cap->stage!=5 ||
       !kwrom_native_result.backed_up || !kwf_native_result.backed_up ||
       !kwdl_native_result.ready || !kk9_wlan_reserved(io))return;
    uint32_t glo=kwrom_rd(io,0x4208),mask=kwrom_rd(io,0x4204);
    if((glo&0x205)!=5 || kwrom_rd(io,0x43f8)!=1 || kwrom_rd(io,0x43fc)!=1 ||
       (mask&~(1u<<29)) || kwrom_rd(io,0x4334))return;
    kwrom_wr(io,0x4208,glo&~5u);
    if(!kwrom_wait(io,0x4208,15,0,100000))return;
    if(mask==(1u<<29) && kwrom_rd(io,0x4204)==mask)kwrom_wr(io,0x4204,0);
    if(kwrom_rd(io,0x4204) || !kk9_publish(io))return;
    kk9_enter(XNU_ENTRY,XNU_BOOT_ARGS);
    io->write(PROBE_WIFI_HANDOFF_DT,0);
    kk9_returned=true;
}
#endif
#if defined(PROBE_WIFI_WLAN_LISTEN)
#include "kingkong9_wifi_listen.h"
static struct kwln_result kwln_native_result;
#endif
#endif
static void kwdl_native_probe(struct kws_io *io,const struct kwrom_result *rom) {
    kwdl_run(io,&kwdl_native_result,rom,PROBE_WIFI_DL_SOURCE,
             kwf_native_result.backed_up==3 && !kwf_native_result.restored && kwm_native_result.ready);
#if defined(PROBE_WIFI_WLAN_CAPABILITY)
    if(kwdl_native_result.ready)
        kwcp_run(io,&kwcp_native_result,rom,&kwdl_native_result);
#if defined(PROBE_WIFI_XNU_HANDOFF)
    kk9_wlan_enter(io);
#endif
#if defined(PROBE_WIFI_WLAN_LISTEN)
    kwln_run(io,&kwln_native_result,&kwcp_native_result);
#endif
#endif
}
#endif
#endif
#endif
static void kwmi_native_probe(struct kwmt_io *io,struct kwst_parser *stp) {
    kwmi_run(io,stp,&kwmi_native_result);
#if defined(PROBE_WIFI_WLAN_STATE)
    if(kwmi_native_result.complete) kwls_snapshot(kwmt_pio_io,&kwls_native_result);
#if defined(PROBE_WIFI_WLAN_ROM)
    if(kwls_native_result.owned && kwls_native_result.restored && kwls_native_result.idle && kwls_native_result.rings_empty)
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
        kwrom_probe_with_callback(kwmt_pio_io,&kwrom_native_result,&kwls_native_result,kwdl_native_probe);
#else
        kwrom_probe(kwmt_pio_io,&kwrom_native_result,&kwls_native_result);
#endif
#endif
#endif
}
static void kwmt_native_probe(struct kws_io *io) {kwmt_pio_negotiate_with_probe(io,&kwmt_native_result,kwb_native_write8,kwmi_native_probe);}
#else
static void kwmt_native_probe(struct kws_io *io) {kwmt_pio_negotiate(io,&kwmt_native_result,kwb_native_write8);}
#endif
static void kwb_native_probe(struct kws_io *io) {kwb_cycle_with_probe(io,&kwb_native_result,kwb_native_write8,kwmt_native_probe);}
#else
static void kwb_native_probe(struct kws_io *io) {kwb_cycle(io,&kwb_native_result,kwb_native_write8);}
#endif
static bool kwm_native_probe(struct kws_io *io) {return kwm_cycle_with_probe(io,&kwm_native_result,kwb_native_probe);}
#else
static bool kwm_native_probe(struct kws_io *io) {return kwm_cycle(io,&kwm_native_result);}
#endif
static void kwf_native_probe(struct kws_io *io) {kwf_cycle_with_probe(io,&kwf_native_result,kwm_native_probe);}
#else
static void kwf_native_probe(struct kws_io *io) {kwf_cycle(io,&kwf_native_result);}
#endif
static void kwp_native_probe(struct kws_io *io) {kwp_cycle_with_probe(io,&kwp_native_result,kwf_native_probe);}
#else
static void kwp_native_probe(struct kws_io *io) {kwp_cycle(io,&kwp_native_result);}
#endif
#endif
static uint32_t kws_native_read(uint64_t address) {return *(volatile uint32_t *)address;}
static void kws_native_write(uint64_t address,uint32_t value) {
    *(volatile uint32_t *)address=value;__asm__ volatile("dsb sy":::"memory");
}
static uint64_t kws_native_ticks(void) {uint64_t t;__asm__ volatile("mrs %0,cntvct_el0":"=r"(t));return t;}
static bool kws_native_cycle(void)
{
    uint64_t f;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(f));
    struct kws_io io={kws_native_read,kws_native_write,kws_native_ticks,f/1000};
#if defined(PROBE_WIFI_POWER)
    struct kws_result r=kws_cycle_with_probe(&io,kwp_native_probe);
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
    kwf_restore_after_poweroff(&io,&kwf_native_result);
#endif
#if defined(PROBE_WIFI_WLAN_ROM)
    kwrom_restore_ram(&io,&kwrom_native_result);
#endif
    struct kwp_result *p=&kwp_native_result;
    for(unsigned n=0;n<9;n++) {
        puts("WiFi domain state: address=");hex(kwp_saved[n]);puts(" before=");hex(p->before[n]);
        puts(" after=");hex(p->after[n]);putc('\n');
    }
    puts("WiFi domain: prepared=");hex(p->prepared);puts(" identified=");hex(p->identified);
    puts(" restored=");hex(p->restored);puts(" stage=");hex(p->stage);
    puts(" id=");hex(p->id);puts(" config=");hex(p->config);puts(" hw=");hex(p->hw);puts(" fw=");hex(p->fw);
    puts(" xo_before=");hex(p->xo_before);puts(" xo_after=");hex(p->xo_after);putc('\n');
#if defined(PROBE_WIFI_FIRMWARE)
    struct kwf_result *fw=&kwf_native_result;
    puts("WiFi firmware: source_ok=");hex(fw->source_ok);puts(" backed_up=");hex(fw->backed_up);
    puts(" loaded=");hex(fw->loaded);puts(" restored=");hex(fw->restored);
    for(unsigned n=0;n<3;n++) {puts(" hash=");hex(fw->readback[n]);}putc('\n');
#if defined(PROBE_WIFI_MCU)
    struct kwm_result *m=&kwm_native_result;
    for(unsigned n=0;n<13;n++) {
        puts("WiFi MCU state: address=");hex(kwm_addresses[n]);puts(" before=");hex(m->before[n]);
        puts(" after=");hex(m->after[n]);putc('\n');
    }
    puts("WiFi MCU: prepared=");hex(m->prepared);puts(" released=");hex(m->released);puts(" ready=");hex(m->ready);
    puts(" reset=");hex(m->reset_verified);puts(" restored=");hex(m->restored);puts(" stage=");hex(m->stage);
    puts(" initial_com=");hex(m->initial_com);puts(" com=");hex(m->com);puts(" pc=");hex(m->pc);putc('\n');
    puts("WiFi MCU initial PC=");hex(m->initial_pc);putc('\n');
    for(unsigned n=0;n<m->samples;n++) {
        puts("WiFi MCU sample: ms=");hex(m->sample_ms[n]);puts(" com=");hex(m->sample_com[n]);
        puts(" pc=");hex(m->sample_pc[n]);putc('\n');
    }
#if defined(PROBE_WIFI_BTIF)
    struct kwb_result *b=&kwb_native_result;
    for(unsigned n=0;n<6;n++) {
        puts("WiFi BTIF state: offset=");hex(kwb_offsets[n]);puts(" before=");hex(b->before[n]);puts(" after=");hex(b->after[n]);putc('\n');
    }
    puts("WiFi BTIF: prepared=");hex(b->prepared);puts(" sent=");hex(b->sent);puts(" reply=");hex(b->reply);
    puts(" restored=");hex(b->restored);puts(" stage=");hex(b->stage);puts(" rx_count=");hex(b->rx_count);
    puts(" clock_before=");hex(b->clock_before);puts(" clock_after=");hex(b->clock_after);puts(" lsr=");hex(b->lsr);putc('\n');
    puts("WiFi BTIF RX:");
    for(unsigned n=0;n<b->rx_count && n<sizeof(b->rx);n++) {putc(' ');hex(b->rx[n]);}putc('\n');
#if defined(PROBE_WIFI_STP)
    struct kwmt_result *w=&kwmt_native_result;
    puts("WiFi STP: verified=");hex(w->full_verified);puts(" stage=");hex(w->stage);
    puts(" rx_count=");hex(w->rx_count);puts(" full_rx_offset=");hex(w->full_rx_offset);
    puts(" acks=");hex(w->acks);puts(" duplicates=");hex(w->duplicates);putc('\n');
    puts("WiFi STP RX:");
    for(unsigned n=0;n<w->rx_count && n<sizeof(w->rx);n++) {putc(' ');hex(w->rx[n]);}putc('\n');
#if defined(PROBE_WIFI_INIT)
    struct kwmi_result *z=&kwmi_native_result;
    puts("WiFi INIT: complete=");hex(z->complete);puts(" completed=");hex(z->completed);puts(" stage=");hex(z->stage);
    puts(" error=");hex(z->error);puts(" rx_count=");hex(z->rx_count);putc('\n');
    puts("WiFi INIT failure: header=");hex(z->failure_header);puts(" length=");hex(z->failure_length);puts(" at=");hex(z->failure_at);putc('\n');
    puts("WiFi INIT raw:");
    for(unsigned i=0;i<z->rx_count && i<sizeof(z->raw);i++) {putc(' ');hex(z->raw[i]);}putc('\n');
    for(unsigned i=0;i<KWMI_STEP_COUNT;i++) {
        struct kwmi_step *s=&z->steps[i];puts("WiFi INIT step: index=");hex(i);puts(" sent=");hex(s->sent);
        puts(" replied=");hex(s->replied);puts(" length=");hex(s->length);puts(" header=");hex(s->header);puts(" crc=");hex(s->crc);puts(" data:");
        for(unsigned j=0;j<s->length && j<sizeof(s->reply);j++) {putc(' ');hex(s->reply[j]);}putc('\n');
    }
#if defined(PROBE_WIFI_WLAN_STATE)
    struct kwls_result *q=&kwls_native_result;
    puts("WiFi WLAN state: entered=");hex(q->entered);puts(" owned=");hex(q->owned);puts(" restored=");hex(q->restored);
    puts(" idle=");hex(q->idle);puts(" rings_empty=");hex(q->rings_empty);puts(" stage=");hex(q->stage);
    puts(" before=");hex(q->before);puts(" after=");hex(q->after);putc('\n');
    for(unsigned i=0;i<10;i++) {puts("WiFi WLAN control: offset=");hex(kwls_offsets[i]);puts(" value=");hex(q->control[i]);putc('\n');}
    for(unsigned ring=0;ring<20;ring++) {
        puts("WiFi WLAN ring: index=");hex(ring);puts(" words:");
        for(unsigned field=0;field<4;field++) {putc(' ');hex(ring<16?q->tx[ring][field]:q->rx[ring-16][field]);}putc('\n');
    }
#if defined(PROBE_WIFI_WLAN_ROM)
    struct kwrom_result *v=&kwrom_native_result;
    puts("WiFi WLAN ROM: entered=");hex(v->entered);puts(" backed_up=");hex(v->backed_up);
    puts(" dma_enabled=");hex(v->dma_enabled);puts(" stopped=");hex(v->stopped);
    puts(" memory_restored=");hex(v->memory_restored);puts(" own_restored=");hex(v->own_restored);
    puts(" verified=");hex(v->verified);puts(" stage=");hex(v->stage);puts(" error=");hex(v->error);
    puts(" queries=");hex(v->queries);puts(" own_before=");hex(v->own_before);
    puts(" glo_before=");hex(v->glo_before);puts(" glo_after=");hex(v->glo_after);
    puts(" interrupts=");hex(v->interrupts);puts(" hvr=");hex(v->hvr);puts(" fvr=");hex(v->fvr);putc('\n');
    for(unsigned i=0;i<2;i++) {
        puts("WiFi WLAN ROM reply: index=");hex(i);puts(" length=");hex(v->reply_bytes[i]);
        puts(" status=");hex(v->reply_status[i]);puts(" data:");
        for(unsigned j=0;j<v->reply_bytes[i] && j<128;j++) {putc(' ');hex(v->replies[i][j]);}putc('\n');
    }
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
    struct kwdl_result *d=&kwdl_native_result;
    puts("WiFi WLAN download: entered=");hex(d->entered);puts(" source_ok=");hex(d->source_ok);
    puts(" configured=");hex(d->configured);puts(" dma_bytes=");hex(d->dma_bytes);puts(" emi_bytes=");hex(d->emi_bytes);
    puts(" started=");hex(d->started);puts(" ready=");hex(d->ready);puts(" stage=");hex(d->stage);puts(" error=");hex(d->error);
    puts(" source_hash=");hex(d->source_hash);puts(" before=");hex(d->ready_before);puts(" after=");hex(d->ready_after);
    puts(" tx=");hex(d->stream.sent);puts(" rx=");hex(d->stream.received);puts(" stream_error=");hex(d->stream.error);putc('\n');
    for(unsigned i=0;i<4;i++) {
        puts("WiFi WLAN download reply: index=");hex(i);puts(" length=");hex(d->reply_bytes[i]);
        puts(" status=");hex(d->status[i]);puts(" data:");
        for(unsigned j=0;j<d->reply_bytes[i] && j<128;j++){putc(' ');hex(d->replies[i][j]);}putc('\n');
    }
#if defined(PROBE_WIFI_WLAN_CAPABILITY)
    const struct kwcp_result *cap=&kwcp_native_result;
#if defined(PROBE_WIFI_WLAN_LISTEN)
    const struct kwln_result *listen=&kwln_native_result;
    puts("WiFi WLAN guard: bad=");hex(listen->bad);putc('\n');
    for(unsigned i=0;i<10;i++){
        puts("WiFi WLAN guard word: ");hex(i);putc(' ');hex(listen->before[i]);putc(' ');hex(listen->paused[i]);putc('\n');
    }
    puts("WiFi WLAN receive: stage=");hex(listen->stage);puts(" error=");hex(listen->error);
    puts(" sent=");hex(listen->sent);puts(" events=");hex(listen->events);
    puts(" frames=");hex(listen->frames);puts(" beacons=");hex(listen->beacons);
    puts(" channels=");hex(listen->channels);puts(" reported=");hex(listen->reported);
    puts(" done=");hex(listen->done);putc('\n');
#endif
    puts("WiFi WLAN capability: entered=");hex(cap->entered);puts(" stage=");hex(cap->stage);
    puts(" error=");hex(cap->error);puts(" sent=");hex(cap->sent);puts(" verified=");hex(cap->verified);
    puts(" ignored=");hex(cap->ignored);puts(" product=");hex(cap->capability.product);
    puts(" software=");hex(cap->capability.software);puts(" band5=");hex(cap->capability.band5);
    puts(" length=");hex(cap->reply_bytes);putc('\n');
    for(unsigned i=0;i<cap->reply_bytes && i<KWCP_MAX_RX;i+=64) {
        puts("WiFi WLAN capability data: ");hex(i);putc(' ');
        for(unsigned j=i;j<i+64 && j<cap->reply_bytes && j<KWCP_MAX_RX;j++) {
            putc("0123456789abcdef"[cap->reply[j]>>4]);
            putc("0123456789abcdef"[cap->reply[j]&15]);
        }
        putc('\n');
    }
#endif
#endif
#endif
#endif
#endif
#endif
#endif
#endif
#endif
#else
    struct kws_result r=kws_cycle(&io);
#endif
    for(unsigned i=0;i<7;i++) {
        puts("WiFi supply: register=");hex(kws_regs[i]);puts(" before=");hex(r.before[i]);
        puts(" after=");hex(r.after[i]);putc('\n');
    }
    puts("WiFi supplies: entered=");hex(r.entered);puts(" powered=");hex(r.powered);
    puts(" restored=");hex(r.restored);puts(" stage=");hex(r.stage);puts(" writes=");hex(r.writes);
    puts(" status18=");hex(r.status18);puts(" status33=");hex(r.status33);putc('\n');
#if defined(PROBE_WIFI_POWER)
    if(p->prepared && !p->restored) return false;
#endif
#if defined(PROBE_WIFI_FIRMWARE)
    if(fw->backed_up && !fw->restored) return false;
#endif
#if defined(PROBE_WIFI_BTIF)
    if(kwm_native_result.ready && !kwb_native_result.restored) return false;
#endif
#if defined(PROBE_WIFI_MCU)
    if(kwm_native_result.prepared && !kwm_native_result.restored) return false;
#endif
#if defined(PROBE_WIFI_WLAN_ROM)
    if(kwrom_native_result.backed_up && !kwrom_native_result.memory_restored) return false;
#endif
    return r.restored;
}
#endif
#if defined(PROBE_WIFI_STATE)
#include "kingkong9_wifi_state.h"
static uint32_t kw_native_read(uint64_t address) { return *(volatile uint32_t *)address; }
static void kw_native_write(uint64_t address,uint32_t value) {
    *(volatile uint32_t *)address=value; __asm__ volatile("dsb sy":::"memory");
}
static uint64_t kw_native_ticks(void) {uint64_t t;__asm__ volatile("mrs %0,cntvct_el0":"=r"(t));return t;}
static void kw_snapshot(void)
{
    const uint64_t addresses[]={0x1000616c,0x10006170,0x10006304,
        0x10001220,0x10001228,0x10001250,0x10001258,
        0x10001380,0x10001388,0x10001398,0x1000139c,0x10001f00};
    for (unsigned i=0;i<sizeof(addresses)/sizeof(addresses[0]);i++) {
        puts("WiFi state: address=");hex(addresses[i]);puts(" value=");hex(kw_native_read(addresses[i]));putc('\n');
    }
    uint64_t f;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(f));
    struct kw_io io={kw_native_read,kw_native_write,kw_native_ticks,f/1000,false};
    const unsigned regs[]={0xa,0x1c58,0x1c66,0x1d1c,0x1d2a,0x1d2c,0x1d88,0x1d96,0x1e28,0x1e8c};
    unsigned count=0;
    for (unsigned i=0;i<sizeof(regs)/sizeof(regs[0]);i++) {
        uint32_t value=0; unsigned status=kw_read(&io,regs[i],&value);
        puts("WiFi rail: register=");hex(regs[i]);puts(" status=");hex(status);puts(" value=");hex(value);putc('\n');
        if (status || (i==0 && (value>>8)!=0x66)) break;
        count++;
    }
    bool idle=kw_drain(&io) && kw_fsm(kw_native_read(KW_PWR+KW_STATUS))==0;
    puts("WiFi snapshot complete: count=");hex(count);puts(" channel_idle=");hex(idle);putc('\n');
}
#endif
#if defined(PROBE_GPU_PMIC)
#include "kingkong9_gpu_pmic.h"
static uint32_t kg_native_read(uint64_t address) {return *(volatile uint32_t *)address;}
static void kg_native_write(uint64_t address,uint32_t value) {
    *(volatile uint32_t *)address=value;__asm__ volatile("dsb sy" : : : "memory");
}
static uint64_t kg_native_ticks(void) {uint64_t t;__asm__ volatile("mrs %0,cntvct_el0":"=r"(t));return t;}
static void kg_snapshot_rails(void)
{
    uint64_t f;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(f));
    struct kg_io io={kg_native_read,kg_native_write,kg_native_ticks,0,f/1000,0};
    const unsigned regs[]={0xa,0x1508,0x151e,0x1520,0x1526,0x1bc8,0x1be2,0x1be4,0x1bf4};
    unsigned n=0;
    for (unsigned i=0;i<sizeof(regs)/sizeof(regs[0]);i++) {
        uint32_t value=0;unsigned status=kg_pmic_read(&io,regs[i],&value);
        puts("GPU rail snapshot: reg=");hex(regs[i]);puts(" status=");hex(status);puts(" value=");hex(value);putc('\n');
        if (status || (i==0 && (value>>8)!=0x66)) break;
        n++;
    }
    bool idle=kg_pmic_drain(&io) && kg_fsm(kg_native_read(KG_PWR+KG_STATUS))==0;
    puts("GPU rails complete: count=");hex(n);puts(" channel_idle=");hex(idle);putc('\n');
    puts("GPU clock selection=");hex(kg_native_read(PROBE_GPU_TOP+0x50));putc('\n');
}
#endif
#if defined(PROBE_GPU_POWER_CYCLE)
#include "kingkong9_gpu_power.h"
static struct kg_power kg_power_state;
static struct kg_io kg_power_io;
#if defined(PROBE_GPU_JOBS) || defined(PROBE_GPU_XNU)
#include "kingkong9_gpu_jobs.h"
#endif
#if defined(PROBE_GPU_XNU)
static bool kg_xnu_held;
#endif
#if defined(PROBE_GPU_JOBS)
static volatile uint64_t kg_job_ram[2048] __attribute__((aligned(4096)));
static struct kg_jobs kg_job_state;
#endif
static void kg_native_delay(unsigned us)
{
    uint64_t f;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(f));
    uint64_t start=kg_native_ticks(),wait=(f*us+999999)/1000000;
    for (unsigned n=0;n<1000000 && kg_native_ticks()-start<wait;n++) __asm__ volatile("yield");
}
static void kg_cleanup_fault(void)
{
    if (!kg_power_state.prepared) return;
#if defined(PROBE_GPU_XNU)
    if (kg_xnu_held && !kg_power_state.restoring) {
        bool reset=kg_gpu_reset(&kg_power_io);
        puts("GPU XNU shutdown: reset=");hex(reset);putc('\n');
    }
#endif
#if defined(PROBE_GPU_JOBS)
    if (kg_job_state.touched && !kg_power_state.restoring) kg_gpu_reset(&kg_power_io);
#endif
    bool ok=kg_power_down(&kg_power_state);
    puts("GPU exception cleanup: restored=");hex(ok);puts(" stage=");hex(kg_power_state.stage);putc('\n');
#if defined(PROBE_GPU_XNU)
    puts("GPU power cycle: powered=");hex(kg_xnu_held);puts(" restored=");hex(ok);
    puts(" remaining_domains=");hex(kg_power_state.domains);putc('\n');
    kg_xnu_held=false;
#endif
}
static bool kg_identify_cycle(void)
{
    uint64_t f;__asm__ volatile("mrs %0,cntfrq_el0":"=r"(f));
    kg_power_io=(struct kg_io){kg_native_read,kg_native_write,kg_native_ticks,kg_native_delay,f/50,0};
    bool powered=kg_power_up(&kg_power_state,&kg_power_io);
    puts("GPU powered: ok=");hex(powered);puts(" stage=");hex(kg_power_state.stage);
    puts(" id=");hex(kg_power_state.id);puts(" shaders=");hex(kg_power_state.shaders);
    puts(" mmu=");hex(kg_power_state.mmu);puts(" tiler=");hex(kg_power_state.tiler);puts(" l2=");hex(kg_power_state.l2);putc('\n');
#if defined(PROBE_GPU_XNU)
    if (powered) {kg_xnu_held=true;puts("GPU power held for checked XNU handoff\n");return true;}
#endif
#if defined(PROBE_GPU_JOBS)
    if (powered) kg_run_jobs(&kg_power_state,&kg_job_state,kg_job_ram);
    puts("GPU jobs: completed=");hex(kg_job_state.completed);puts(" stage=");hex(kg_job_state.stage);
    puts(" raw=");hex(kg_job_state.raw);puts(" status=");hex(kg_job_state.status);puts(" fault=");hex(kg_job_state.fault);
    puts(" exception=");hex(kg_job_state.exception);puts(" word=");hex(kg_job_state.word);
    puts(" guards=");hex(kg_job_state.guards_ok);puts(" reset=");hex(kg_job_state.reset_ok);putc('\n');
#endif
    bool restored=kg_power_down(&kg_power_state);
    puts("GPU power cycle: powered=");hex(powered);puts(" restored=");hex(restored);
    puts(" remaining_domains=");hex(kg_power_state.domains);putc('\n');
#if defined(PROBE_GPU_XNU)
    return restored && powered;
#else
    return restored;
#endif
}
#endif
#if defined(PROBE_UFS_READ) || defined(PROBE_UFS_COLD_READ)
static uint64_t uro_counter(void) { uint64_t t; __asm__ volatile("mrs %0, cntvct_el0" : "=r"(t)); return t; }
static uint64_t uro_frequency(void) { uint64_t f; __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f)); return f; }
#define URO_TICKS() uro_counter()
#define URO_FREQ() uro_frequency()
#define URO_RD(o) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o)))
#define URO_WR(o,v) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o))=(v))
#define URO_BARRIER() __asm__ volatile("dsb sy" : : : "memory")
#if defined(PROBE_UFS_COLD_READ)
static void ufs_progress(unsigned phase,uint64_t done,uint64_t total) {
	puts("UFS progress: phase=");hex(phase);puts(" done=");hex(done);puts(" total=");hex(total);putc('\n');
}
#define URO_PROGRESS(phase,done,total) ufs_progress(phase,done,total)
#include "ufs_cold_readonly.h"
#if defined(PROBE_UFS_BULK_DEST)
static int ufs_bulk_ready;
#endif
static void probe_ufs_read(void)
{
	struct ucr_result r=ucr_probe();
	puts("UFS cold read: status=");hex(r.status);puts(" handoff_safe=");hex(r.handoff_safe);
	puts(" reads=");hex(r.reads);puts(" nops=");hex(r.nops);puts(" hash=");hex(r.hash);putc('\n');
	puts("UFS cold detail: stage=");hex(r.stage);puts(" opcode=");hex(r.opcode);
	puts(" result=");hex(r.uic_result);puts(" ocs=");hex(r.ocs);puts(" is=");hex(r.interrupt_status);putc('\n');
	puts("UFS cold link attempts=");hex(r.attempts);putc('\n');
	puts("UFS cold device reset: assert=");hex(r.reset_assert_result);puts(" release=");hex(r.reset_release_result);putc('\n');
	puts("UFS cold init: queries=");hex(r.queries);puts(" flag=");hex(r.init_flag);putc('\n');
	puts("UFS cold response:");for(unsigned i=0;i<16;i++){putc(' ');hex(r.response[i]);}putc('\n');
	puts("UFS cold reset-attention retries=");hex(r.unit_attention_retries);putc('\n');
	if(r.unit_attention_retries){puts("UFS cold reset-attention response:");for(unsigned i=0;i<16;i++){putc(' ');hex(r.unit_attention_response[i]);}putc('\n');}
#if defined(PROBE_UFS_BULK_DEST)
	puts("UFS bulk APFS: status=");hex(r.bulk_status);puts(" commands=");hex(r.bulk_reads);
	puts(" bytes=");hex(r.bulk_bytes);puts(" hash=");hex(r.bulk_hash);puts(" ticks=");hex(r.bulk_ticks);putc('\n');
	puts("UFS bulk timing: prepare=");hex(r.bulk_prepare_ticks);puts(" wait=");hex(r.bulk_wait_ticks);
	puts(" hash=");hex(r.bulk_hash_ticks);puts(" frequency=");hex(r.timer_frequency);putc('\n');
#if defined(PROBE_UFS_HS_G1)
	puts("UFS HS-G1: status=");hex(r.hs_status);puts(" mode=");hex(r.hs_mode);
	puts(" upmcrs=");hex(r.hs_upmcrs);puts(" attribute=");hex(r.hs_attribute);putc('\n');
	puts("UFS HS capabilities:");hex(r.hs_rx_max);putc(' ');hex(r.hs_peer_rx_max);
	putc(' ');hex(r.hs_rx_lanes);putc(' ');hex(r.hs_tx_lanes);putc('\n');
#endif
	ufs_bulk_ready=r.status==0 && r.bulk_status==0 && r.handoff_safe;
#if defined(PROBE_UFS_SYSTEM_DEST)
	puts("UFS system APFS: status=");hex(r.system_status);puts(" commands=");hex(r.system_reads);
	puts(" bytes=");hex(r.system_bytes);puts(" hash=");hex(r.system_hash);
	puts(" ticks=");hex(r.system_ticks);puts(" hash_ticks=");hex(r.system_hash_ticks);putc('\n');
	ufs_bulk_ready=ufs_bulk_ready && r.system_status==0;
#endif
#endif
	puts("UFS cold errors:");for(unsigned i=0;i<5;i++){putc(' ');hex(r.errors[i]);}putc('\n');
#if defined(PROBE_WATCHDOG_BASE)
	puts("Loader watchdog: mode=");hex(r.watchdog_mode);puts(" length=");hex(r.watchdog_length);
	puts(" status=");hex(r.watchdog_status);puts(" pets=");hex(r.watchdog_pets);
	puts(" configuration_preserved=");hex(r.watchdog_preserved);putc('\n');
#endif
	if(!r.handoff_safe) {
		puts("UFS cold shutdown failed: halt before Android; hardware reset required\n");
		for(;;)__asm__ volatile("wfe");
	}
}
#else
#include "ufs_readonly.h"
static void probe_ufs_read(void)
{
	struct uro_result r=uro_probe();
	puts("UFS native GPT read: status=");hex(r.status);puts(" restored=");hex(r.restored);
	puts(" commands=");hex(r.commands);puts(" hash=");hex(r.hash);putc('\n');
	puts("UFS old slot: dw0=");hex(r.old_dw0);puts(" upiu0=");hex(r.old_upiu0);
	puts(" cdb0=");hex(r.old_cdb0);puts(" ucd=");hex(r.old_ucd);putc('\n');
	puts("UFS response: ocs=");hex(r.ocs);
	for (unsigned i=0;i<4;i++) {putc(' ');hex(r.response[i]);}putc('\n');
	puts("UFS startup: initial_is=");hex(r.initial_is);
	puts(" reports_consumed=");hex(r.startup_report_consumed);
	puts(" status_cleared=");hex(r.startup_is_cleared);
	for (unsigned i=0;i<5;i++) {putc(' ');hex(r.uic[i]);}putc('\n');
	puts("UFS vendor: ip refclk selector probe");
	for (unsigned i=0;i<4;i++) {putc(' ');hex(r.vendor[i]);}putc('\n');
	puts("UFS failure: stage=");hex(r.failure_stage);puts(" is hcs hce db run lo hi ie");
	for (unsigned i=0;i<8;i++) {putc(' ');hex(r.failure_regs[i]);}putc('\n');
	puts("UFS failure UIC:");
	for (unsigned i=0;i<5;i++) {putc(' ');hex(r.failure_uic[i]);}putc('\n');
	if (!r.restored) {
		puts("UFS restoration failed: halt before Android; hardware reset required\n");
		for (;;) __asm__ volatile("wfe");
	}
}
#endif
#endif
static int overlap(uint64_t a, uint64_t n, uint64_t b, uint64_t m)
{
	return a < b + m && b < a + n;
}
static uint32_t be32(const uint8_t *p)
{
	return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}
static void android(void) __attribute__((noreturn));
static void android(void)
{
#if defined(PROBE_GPU_POWER_CYCLE)
    kg_cleanup_fault(); /* Includes declines after power-up but before XNU entry. */
#endif
	const uint64_t *header = (const uint64_t *)_start;
	if (cpu_saved) __asm__ volatile("msr vbar_el1, %0; isb" : : "r"(saved_vbar) : "memory");
	puts("Returning to original Android kernel\n");
	probe_chain(android_dtb, (uint64_t)_start, (uint64_t)_start + 0x40000,
	    (header[5] + 7) & ~7ULL, (uint64_t)_start, (uint64_t)_start + header[6]);
}

#include "checkpoint_graphics_log.h"

void probe_returned(uint64_t log, uint64_t length, uint64_t reason, uint64_t code,
    uint64_t elr, uint64_t far) __attribute__((noreturn));
#if defined(PROBE_FB_BASE)
#include "checkpoint_console.h"
#endif
void probe_returned(uint64_t log, uint64_t length, uint64_t reason, uint64_t code,
    uint64_t elr, uint64_t far)
{
	(void)log; (void)length;
#if defined(PROBE_GPU_POWER_CYCLE)
    kg_cleanup_fault();
#endif
#if defined(PROBE_XNU_FB)
	ucr_watchdog_pet();
	probe_framebuffer_restore();
#endif
#if PROBE_CHECKPOINT >= 21
	restore_gic();
#endif
	/* Stop XNU timers before replacing compare values; restore enable bits last. */
	__asm__ volatile("msr cntv_ctl_el0, %0; msr cntp_ctl_el0, %0; isb;"
	    "msr cntv_cval_el0, %1; msr cntp_cval_el0, %2; msr cntkctl_el1, %3;"
	    "msr cntv_ctl_el0, %4; msr cntp_ctl_el0, %5; isb"
	    : : "r"(2ULL), "r"(saved_cntv_cval), "r"(saved_cntp_cval), "r"(saved_cntkctl),
	        "r"(saved_cntv_ctl), "r"(saved_cntp_ctl) : "memory");
	uint64_t vctl, vcval, pctl, pcval, kctl;
	__asm__ volatile("mrs %0, cntv_ctl_el0; mrs %1, cntv_cval_el0; mrs %2, cntp_ctl_el0;"
	    "mrs %3, cntp_cval_el0; mrs %4, cntkctl_el1"
	    : "=r"(vctl), "=r"(vcval), "=r"(pctl), "=r"(pcval), "=r"(kctl));
	puts(((vctl & 3) == (saved_cntv_ctl & 3) && vcval == saved_cntv_cval &&
	    (pctl & 3) == (saved_cntp_ctl & 3) && pcval == saved_cntp_cval && kctl == saved_cntkctl)
	    ? "Timer state restored and verified\n" : "Timer restoration MISMATCH\n");
#if PROBE_CHECKPOINT >= 21
	puts(gic_restored ? "GIC state restored and verified\n" : "GIC restoration unverified\n");
#endif
	puts("XNU returned: reason="); hex(reason); puts(" code="); hex(code);
	if (reason == 1) { puts(" ELR="); hex(elr); puts(" FAR="); hex(far); }
	putc('\n');
	if (log >= XNU_PHYS_BASE && log < XNU_PHYS_BASE + XNU_MEMORY_SIZE &&
	    length <= XNU_PHYS_BASE + XNU_MEMORY_SIZE - log && length <= 0x180000) {
		const volatile char *p = (const volatile char *)log;
		uint64_t diagnostic_room = log_at + 2048 < PROBE_CONSOLE_SIZE - 12
		    ? PROBE_CONSOLE_SIZE - 12 - log_at - 2048 : 0;
		if (length > diagnostic_room && diagnostic_room > 32768) {
			puts("\n--- selected graphics diagnostics ---\n");
			probe_graphics_log(p, length, 16384);
			puts("--- selected graphics diagnostics end ---\n");
		}
		puts("XNU log follows:\n");
		/* Keep the end (including return guards) and room for console/Android
		 * restoration markers when the thumbnail and kernel log exceed pstore. */
		uint64_t budget = log_at + 2048 < PROBE_CONSOLE_SIZE - 12
		    ? PROBE_CONSOLE_SIZE - 12 - log_at - 2048 : 0;
		if (length <= budget) {
			for (uint64_t i = 0; i < length; ++i) putc(p[i]);
		} else {
			/* The appended kernel buffer duplicates early kernel output. Keep
			 * both recent userspace messages BEFORE it and recovery AFTER it. */
			static const char marker[] = "\n--- kernel message buffer ---\n";
			uint64_t split = length;
			for (uint64_t i = 0; i + sizeof(marker) - 1 <= length; ++i) {
				unsigned j = 0;
				while (j < sizeof(marker) - 1 && p[i + j] == marker[j]) ++j;
				if (j == sizeof(marker) - 1) { split = i; break; }
			}
			uint64_t head = budget / 3, middle = split > head ? split - head : 0;
			if (middle > budget / 3) middle = budget / 3;
			uint64_t tail = budget - head - middle;
			if (tail > length - split) tail = length - split;
			for (uint64_t i = 0; i < head; ++i) putc(p[i]);
			puts("\n--- pstore log middle omitted; recent runtime follows ---\n");
			for (uint64_t i = split - middle; i < split; ++i) putc(p[i]);
			puts("\n--- pstore recent kernel and recovery tail ---\n");
			for (uint64_t i = length - tail; i < length; ++i) putc(p[i]);
		}
		putc('\n');
#if defined(PROBE_FB_BASE)
		probe_console_show(log, length, reason, code);
#endif
	}
	__asm__ volatile("msr vbar_el1, %0; msr tcr_el1, %1; msr mair_el1, %2;"
	    "msr ttbr0_el1, %3; msr ttbr1_el1, %4; msr cpacr_el1, %5;"
	    "msr sctlr_el1, %6; tlbi vmalle1; dsb sy; isb"
	    : : "r"(saved_vbar), "r"(saved_tcr), "r"(saved_mair), "r"(saved_ttbr0),
	        "r"(saved_ttbr1), "r"(saved_cpacr), "r"(saved_sctlr) : "memory");
	android();
}

void probe_main(uint64_t dtb)
{
	uint64_t el, sctlr;
	android_dtb = dtb;
	__asm__ volatile("mrs %0, CurrentEL" : "=r"(el));
	if (el == 4) __asm__ volatile("mrs %0, sctlr_el1" : "=r"(sctlr));
	else if (el == 8) __asm__ volatile("mrs %0, sctlr_el2" : "=r"(sctlr));
	else for (;;) __asm__ volatile("wfe");
	if (sctlr & 5) for (;;) __asm__ volatile("wfe");
	puts("HAKIOS XNU early checkpoint probe "); hex(PROBE_CHECKPOINT);
	puts(" EL="); hex(el >> 2); puts(" DTB="); hex(dtb); putc('\n');
	if (el != 4) { puts("EL1 entry required for this test\n"); android(); }
	const uint8_t *fdt = (const uint8_t *)dtb;
	uint32_t dt_size = be32(fdt + 4);
	const uint64_t *header = (const uint64_t *)_start;
	if ((dtb & 7) || be32(fdt) != 0xd00dfeed || dt_size < 40 || dt_size > 0x200000 ||
	    overlap(dtb, dt_size, (uint64_t)_start, header[2]) ||
	    overlap(dtb, dt_size, XNU_PHYS_BASE, XNU_MEMORY_SIZE)) {
		puts("DTB bounds rejected\n"); android();
	}
	__asm__ volatile("mrs %0, vbar_el1; mrs %1, sctlr_el1; mrs %2, tcr_el1;"
	    "mrs %3, mair_el1; mrs %4, ttbr0_el1; mrs %5, ttbr1_el1; mrs %6, cpacr_el1"
	    : "=r"(saved_vbar), "=r"(saved_sctlr), "=r"(saved_tcr), "=r"(saved_mair),
	      "=r"(saved_ttbr0), "=r"(saved_ttbr1), "=r"(saved_cpacr));
	__asm__ volatile("mrs %0, cntv_ctl_el0; mrs %1, cntv_cval_el0; mrs %2, cntp_ctl_el0;"
	    "mrs %3, cntp_cval_el0; mrs %4, cntkctl_el1"
	    : "=r"(saved_cntv_ctl), "=r"(saved_cntv_cval), "=r"(saved_cntp_ctl),
	      "=r"(saved_cntp_cval), "=r"(saved_cntkctl));
	cpu_saved = 1;
	puts("Copying checked XNU segments to "); hex(XNU_FLAT_DEST); putc('\n');
	volatile uint64_t *dst = (volatile uint64_t *)XNU_FLAT_DEST;
	const volatile uint64_t *src = (const volatile uint64_t *)(_start + header[6] + XNU_PAYLOAD_OFFSET);
	for (uint64_t i = 0; i < XNU_FLAT_SIZE / 8; ++i) dst[i] = src[i];
#if defined(XNU_DEVICE_TREE)
	uint64_t freq, mpidr;
	__asm__ volatile("mrs %0, cntfrq_el0; mrs %1, mpidr_el1" : "=r"(freq), "=r"(mpidr));
	/* This headless tree describes only the measured boot CPU, affinity zero. */
	if (freq == 0 || (mpidr & 0xff00ffffffULL) != 0) {
		puts("Single-core DT CPU/timer check rejected\n"); android();
	}
	volatile uint8_t *timebase = (volatile uint8_t *)XNU_DT_TIMEBASE;
	volatile uint8_t *fixed = (volatile uint8_t *)XNU_DT_FIXED_FREQ;
	for (unsigned i = 0; i < 8; ++i) timebase[i] = fixed[i] = (uint8_t)(freq >> (8 * i));
	puts("CPU affinity and Apple DT ready; CNTFRQ="); hex(freq); putc('\n');
#endif
#if defined(PROBE_GICD)
	/* Read-only identification/state snapshot of measured GIC ranges. */
	__asm__ volatile("msr vbar_el1, %0; isb" : : "r"(probe_vectors) : "memory");
	puts("Reading measured GIC registers\n");
	puts("GICD_CTLR="); hex(*(volatile uint32_t *)(PROBE_GICD + 0));
	puts(" TYPER="); hex(*(volatile uint32_t *)(PROBE_GICD + 4));
	puts(" IIDR="); hex(*(volatile uint32_t *)(PROBE_GICD + 8)); putc('\n');
	puts("GICR0_TYPER="); hex(*(volatile uint64_t *)(PROBE_GICR + 8));
	puts(" WAKER="); hex(*(volatile uint32_t *)(PROBE_GICR + 0x14)); putc('\n');
	puts("GICR0_IGROUPR="); hex(*(volatile uint32_t *)(PROBE_GICR + 0x10080));
	puts(" ISENABLER="); hex(*(volatile uint32_t *)(PROBE_GICR + 0x10100));
	puts(" IGRPMODR="); hex(*(volatile uint32_t *)(PROBE_GICR + 0x10d00)); putc('\n');
#endif
	volatile uint64_t *slot = (volatile uint64_t *)XNU_STUB_SLOT;
#if defined(PROBE_GPU_SPM)
	/* MT6789 vendor gpufreq/scpsys register definitions, checked against the
	 * captured phone DT. Always-on status/config only: never access an unpowered
	 * Mali/MFG aperture, clear interrupts, change rails, clocks or power domains. */
	const struct { uint64_t base; uint32_t offset; } gpu_state[] = {
		{PROBE_GPU_SPM,0x16c},{PROBE_GPU_SPM,0x170},
		{PROBE_GPU_SPM,0x308},{PROBE_GPU_SPM,0x30c},
		{PROBE_GPU_SPM,0x310},{PROBE_GPU_SPM,0x314},
		{PROBE_GPU_INFRA,0x220},{PROBE_GPU_INFRA,0x228},
		{PROBE_GPU_INFRA,0x250},{PROBE_GPU_INFRA,0x258},
		{PROBE_GPU_INFRA,0x710},{PROBE_GPU_INFRA,0x724},
		{PROBE_GPU_PLL,0x268},{PROBE_GPU_PLL,0x26c},
		{PROBE_GPU_PLL,0x270},{PROBE_GPU_PLL,0x274}
	};
	for (unsigned i=0;i<sizeof(gpu_state)/sizeof(gpu_state[0]);i++) {
		puts("GPU power snapshot: base=");hex(gpu_state[i].base);
		puts(" offset=");hex(gpu_state[i].offset);puts(" value=");
		hex(*(volatile uint32_t *)(gpu_state[i].base+gpu_state[i].offset));putc('\n');
	}
	puts("GPU power read-only snapshot complete\n");
#endif
#if defined(PROBE_GPU_PMIC)
    kg_snapshot_rails();
#endif
#if defined(PROBE_WIFI_STATE)
    kw_snapshot();
#endif
#if defined(PROBE_WIFI_SUPPLIES) && !defined(PROBE_WIFI_XNU_HANDOFF)
    if (!kws_native_cycle()) {puts("WiFi supply restoration incomplete; declining XNU\n");android();}
#endif
#if defined(PROBE_GPU_POWER_CYCLE)
    if (!kg_identify_cycle()) {puts("GPU restoration incomplete; declining XNU\n");android();}
#endif
#if defined(PROBE_OVL0)
	/* Configuration registers only: never acknowledge IRQs or modify display state. */
	const uint64_t overlays[] = {PROBE_OVL0, PROBE_OVL1};
	const uint32_t offsets[] = {0x0c,0x20,0x2c,0x30,0x38,0x3c,0x44,0xf40,
	    0x50,0x58,0x5c,0x64,0xf60};
	for (unsigned b = 0; b < 2; b++) {
		for (unsigned r = 0; r < sizeof(offsets) / sizeof(offsets[0]); r++) {
			puts("DISPLAY base="); hex(overlays[b]); puts(" offset="); hex(offsets[r]);
			puts(" value="); hex(*(volatile uint32_t *)(overlays[b] + offsets[r])); putc('\n');
		}
	}
#endif
#if defined(PROBE_UFS_BASE)
	/* UFSHCI state only. Avoid UIC error-code registers with read side effects.
	 * No doorbell, list-base, controller-enable, IRQ or storage writes. */
	const uint32_t ufs_offsets[] = {0x00,0x08,0x10,0x14,0x18,0x20,0x24,
	    0x30,0x34,0x4c,0x50,0x54,0x58,0x60,0x70,0x74,0x78,0x80};
	for (unsigned r = 0; r < sizeof(ufs_offsets) / sizeof(ufs_offsets[0]); r++) {
		puts("UFS base="); hex(PROBE_UFS_BASE); puts(" offset="); hex(ufs_offsets[r]);
		puts(" value="); hex(*(volatile uint32_t *)(PROBE_UFS_BASE + ufs_offsets[r])); putc('\n');
	}
	puts("UFS read-only register snapshot complete\n");
#if defined(PROBE_UFS_UIC_DIAGNOSTIC)
	/* Separate diagnostic: these reads consume hardware error reports. Do not
	 * clear IS, issue a request, or claim error-register state is restored. */
	for (unsigned off=0x38;off<=0x48;off+=4) {
		puts("UFS UIC diagnostic: offset=");hex(off);puts(" value=");
		hex(*(volatile uint32_t *)(PROBE_UFS_BASE+off));putc('\n');
	}
	puts("UFS UIC diagnostic: status_after=");
	hex(*(volatile uint32_t *)(PROBE_UFS_BASE+0x20));putc('\n');
#endif
#endif
#if defined(PROBE_UFS_READ) || defined(PROBE_UFS_COLD_READ)
	probe_ufs_read();
#if defined(PROBE_UFS_BULK_DEST)
	if(!ufs_bulk_ready){puts("UFS APFS image invalid; returning to Android\n");android();}
#endif
#endif
	if (slot[0] != 0x545352444c554e58ULL) { puts("XNU return slot rejected\n"); android(); }
#if PROBE_CHECKPOINT >= 21
	__asm__ volatile("mrs %0, icc_sre_el1" : "=r"(saved_sre));
	/* Do not change an unavailable interface or wake a sleeping boot redistributor. */
	saved_waker = *(volatile uint32_t *)(PROBE_GICR + 0x14);
	if (!(saved_sre & 1) || (saved_waker & 6)) {
		puts("GIC initial state rejected\n");
		__asm__ volatile("msr vbar_el1, %0; isb" : : "r"(saved_vbar) : "memory");
		android();
	}
	__asm__ volatile("mrs %0, icc_pmr_el1; mrs %1, icc_bpr1_el1; mrs %2, icc_igrpen1_el1; mrs %3, icc_ap1r0_el1"
	    : "=r"(saved_pmr), "=r"(saved_bpr), "=r"(saved_grpen), "=r"(saved_ap1));
	saved_gicd_ctl = *(volatile uint32_t *)(PROBE_GICD + 0);
	saved_group = *(volatile uint32_t *)(PROBE_GICR + 0x10080);
	saved_mod = *(volatile uint32_t *)(PROBE_GICR + 0x10d00);
	saved_enable = *(volatile uint32_t *)(PROBE_GICR + 0x10100);
	saved_pending = *(volatile uint32_t *)(PROBE_GICR + 0x10200);
	saved_priority = *(volatile uint8_t *)(PROBE_GICR + 0x1041b);
#if PROBE_CHECKPOINT >= 27
	/* The polled event test owns an initially inactive, nonpending timer only. */
	if ((saved_pending & TIMER_BIT) || saved_ap1 ||
	    (*(volatile uint32_t *)(PROBE_GICR + 0x10300) & TIMER_BIT)) {
		puts("GIC initial state rejected: pending/active timer or priority\n");
		android();
	}
#endif
	gic_saved = 1;
#endif
	slot[1] = (uint64_t)probe_return;
	slot[2] = PROBE_CHECKPOINT;
	slot[3] = XNU_PHYS_BASE - XNU_VIRT_BASE;
#if defined(PROBE_XNU_FB)
	if(!probe_framebuffer_save()) {puts("Framebuffer state changed; XNU display declined\n");android();}
	ucr_watchdog_pet();
#endif
	puts("Entering real XNU at "); hex(XNU_ENTRY); putc('\n');
#if defined(PROBE_WIFI_XNU_HANDOFF)
    bool clean=kws_native_cycle();
    if(!clean)puts("WiFi return: incomplete restoration\n");
    if(!kk9_returned)kk9_finish(0,0,2,0,0,0);
    kk9_finish(kk9_return_values[0],kk9_return_values[1],kk9_return_values[2],
        kk9_return_values[3],kk9_return_values[4],kk9_return_values[5]);
#else
	probe_enter(XNU_ENTRY, XNU_BOOT_ARGS);
#endif
}
