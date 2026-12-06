/* Bounded UFSHCI 2.0 probe for the measured MT6789 handoff.
 * Original implementation; register/descriptor layout references:
 * Linux include/ufs/ufshci.h and include/ufs/ufs.h.
 * Exactly one READ(10), LUN 2, LBA 1, 4096 bytes. No storage-write opcode,
 * UIC command, reset, power, crypto or task-management operation exists here.
 * The caller supplies uncached RAM, MMIO, barriers and a monotonic counter.
 */
#ifndef HAKIOS_UFS_READONLY_H
#define HAKIOS_UFS_READONLY_H
#include <stdint.h>

struct uro_result {
	uint32_t status, restored, commands, old_dw0, old_upiu0, old_cdb0, ocs, response[4];
	uint64_t old_ucd, hash;
	uint32_t uic[5], initial_is, startup_report_consumed, startup_is_cleared;
	uint32_t vendor[4], failure_stage, failure_regs[8], failure_uic[5];
};
static void uro_failure(struct uro_result *r, uint32_t stage)
{
	const uint32_t offsets[]={0x20,0x30,0x34,0x58,0x60,0x50,0x54,0x24};
	r->status=100;r->restored=0;r->failure_stage=stage;
	for (unsigned i=0;i<8;i++) r->failure_regs[i]=URO_RD(offsets[i]);
	/* Read-to-clear reports are retained in the result before halting. */
	for (unsigned i=0;i<5;i++) r->failure_uic[i]|=URO_RD(0x38+i*4);
}
static uint32_t uro_le32(uint64_t p) { return *(volatile uint32_t *)(uintptr_t)p; }
static void uro_put32(uint64_t p, uint32_t v) { *(volatile uint32_t *)(uintptr_t)p = v; }
static uint32_t uro_be32(uint64_t p)
{
	volatile const uint8_t *b = (volatile const uint8_t *)(uintptr_t)p;
	return ((uint32_t)b[0]<<24)|((uint32_t)b[1]<<16)|((uint32_t)b[2]<<8)|b[3];
}
static uint64_t uro_pair(uint64_t p) { return uro_le32(p)|((uint64_t)uro_le32(p+4)<<32); }
static int uro_old_ram(uint64_t p, uint64_t n)
{
	return p >= PROBE_UFS_OLD_RAM_START && p < PROBE_UFS_OLD_RAM_END &&
	    n <= PROBE_UFS_OLD_RAM_END-p;
}
static int uro_wait(uint32_t off, uint32_t mask, uint32_t value)
{
	uint64_t start=URO_TICKS(), limit=URO_FREQ()/4;
	for (uint32_t i=0; i<1000000; i++) {
		if ((URO_RD(off)&mask)==value) return 1;
		if (URO_TICKS()-start >= limit) break;
	}
	return 0;
}
static struct uro_result uro_probe(void)
{
	struct uro_result r;
	for (unsigned i=0;i<sizeof(r);i++) ((volatile uint8_t *)&r)[i]=0;
	r.status=1;r.restored=1;
	const uint64_t area=PROBE_UFS_AREA, ucd=area+4096, data=area+8192;
	uint32_t cap=URO_RD(0), version=URO_RD(8), is=URO_RD(0x20), ie=URO_RD(0x24);
	uint32_t hcs=URO_RD(0x30), hce=URO_RD(0x34), lo=URO_RD(0x50), hi=URO_RD(0x54);
	uint32_t run=URO_RD(0x60), tmrun=URO_RD(0x80);
	r.initial_is=is;
	uint64_t old_list=lo|((uint64_t)hi<<32);
	uint32_t old_slot[8];int slot_written=0;
	/* Only the state actually measured on this phone is eligible. */
	if (cap!=PROBE_UFS_CAP || version!=0x200 || !(cap&(1u<<24)) ||
	    hce!=1 || (hcs&7)!=7 || run!=1 || URO_RD(0x58) || URO_RD(0x78) ||
	    URO_RD(0x18) || URO_RD(0x4c) || URO_RD(0x70) || URO_RD(0x74) || (is&~4u) || URO_FREQ()==0 ||
	    old_list!=PROBE_UFS_OLD_LIST || (old_list&1023)) return r;
	/* MT6789's legacy MediaTek probe mux: link state [31:28], HCE [4:0].
	 * Only change the debug selector, then restore/read back its exact value.
	 * Reference: Linux ufs_mtk_dbg_sel / ufs_mtk_wait_link_state. */
	r.vendor[0]=URO_RD(0x2240);r.vendor[1]=URO_RD(0x144);
	r.vendor[2]=URO_RD(0x22c0);
	URO_WR(0x22c0,0x20);URO_BARRIER();r.vendor[3]=URO_RD(0x22c8);
	URO_WR(0x22c0,r.vendor[2]);URO_BARRIER();
	if (URO_RD(0x22c0)!=r.vendor[2]) { uro_failure(&r,9);return r; }
	r.status=9;
	if ((r.vendor[3]>>28)!=2 || (r.vendor[3]&31)!=1) return r;
	/* The phone's diagnostic measured only UECPA=0x80000010 (LINERESET).
	 * Linux also consumes this report after link startup. No UIC command is
	 * sent here. Record the read-to-clear reports and admit only that exact
	 * report or all-zero reports. A pending IS error requires the exact
	 * measured report; an unexplained IS bit is never acknowledged. */
	r.status=8;r.startup_report_consumed=1;
	for (unsigned i=0;i<5;i++) r.uic[i]=URO_RD(0x38+i*4);
	if ((r.uic[0] && r.uic[0]!=0x80000010u) || r.uic[1] || r.uic[2] || r.uic[3] || r.uic[4] ||
	    (is==4 && r.uic[0]!=0x80000010u)) return r;
	if (is==4) { URO_WR(0x20,4);r.startup_is_cleared=1; }
	/* No recurrence is accepted before submitting the one read. */
	if (URO_RD(0x20)) return r;
	for (unsigned i=0;i<5;i++) if (URO_RD(0x38+i*4)) return r;
	is=0; /* Queue/configuration restoration excludes the consumed startup report. */
	r.status=2;
	if (!uro_old_ram(old_list,32)) return r;
	for (unsigned i=0;i<8;i++) old_slot[i]=uro_le32(old_list+i*4);
	r.old_dw0=uro_le32(old_list);r.old_ucd=uro_pair(old_list+16);
	if (uro_old_ram(r.old_ucd,32) && !(r.old_ucd&127)) {
		r.old_upiu0=uro_be32(r.old_ucd);r.old_cdb0=uro_be32(r.old_ucd+16);
	}
	/* LK's old descriptor may already be reused memory. Back it up and reuse
	 * its exact slot while stopped. Never ring a stale command or change the
	 * controller's list base; restore the original bytes before returning. */
	/* This scratch area is disjoint from firmware buffers and every retained
	 * Android/XNU image. The host checks its physical RAM reservation. */
	for (uint32_t i=0; i<12288; i+=4) uro_put32(area+i,0);
	uro_put32(ucd,0x00024001); /* command=1, read=0x40, LUN=2, tag=0 */
	uro_put32(ucd+12,0x00100000); /* big-endian 4096 */
	uro_put32(ucd+16,0x00000028); /* READ(10) */
	uro_put32(ucd+20,0x00000100); /* LBA=1 in CDB bytes 2..5 */
	uro_put32(ucd+24,0x00000001); /* transfer length=1 in CDB bytes 7..8 */
	uro_put32(ucd+1024,(uint32_t)data);uro_put32(ucd+1028,(uint32_t)(data>>32));
	uro_put32(ucd+1036,4095);
	uro_put32(area,0x14000000); /* UFS command, device-to-host, no interrupt/crypto */
	uro_put32(area+8,15);uro_put32(area+16,(uint32_t)ucd);uro_put32(area+20,(uint32_t)(ucd>>32));
	uro_put32(area+24,0x00800080);uro_put32(area+28,0x01000001);
	URO_BARRIER();
	r.status=3;r.restored=0;
	URO_WR(0x24,0); /* prevent our completion from changing GIC pending state */
	URO_WR(0x60,0);
	if (!uro_wait(0x60,1,0)) {
		URO_WR(0x24,ie);
		r.restored=URO_RD(0x24)==ie && URO_RD(0x60)==run && URO_RD(0x50)==lo && URO_RD(0x54)==hi;
		if (!r.restored) uro_failure(&r,1);
		return r;
	}
	if (URO_RD(0x50)!=lo || URO_RD(0x54)!=hi || URO_RD(0x58)) goto restore;
	for (unsigned i=0;i<8;i++) uro_put32(old_list+i*4,uro_le32(area+i*4));
	slot_written=1;URO_BARRIER();
	URO_WR(0x60,1);
	if (!uro_wait(0x60,1,1) || !uro_wait(0x30,2,2)) goto restore;
	/* Recheck command bytes and every DMA pointer before ringing the doorbell. */
	r.status=4;
	if (uro_le32(old_list)!=0x14000000 || uro_pair(old_list+16)!=ucd ||
	    uro_le32(old_list+24)!=0x00800080 || uro_le32(old_list+28)!=0x01000001 ||
	    uro_be32(ucd)!=0x01400200 || uro_be32(ucd+12)!=4096 ||
	    uro_be32(ucd+16)!=0x28000000 || uro_be32(ucd+20)!=0x00010000 ||
	    uro_be32(ucd+24)!=0x01000000 || uro_pair(ucd+1024)!=data ||
	    uro_le32(ucd+1032) || uro_le32(ucd+1036)!=4095 || URO_RD(0x58)) goto restore;
	if (URO_RD(0x20)) goto restore;
	URO_BARRIER();URO_WR(0x58,1);r.commands=1;
	r.status=5;
	if (!uro_wait(0x58,1,0)) {
		/* UTRLCLR clears the selected bit when written as zero. */
		URO_WR(0x5c,0xfffffffeu);
		if (!uro_wait(0x58,1,0)) { uro_failure(&r,2);return r; }
		goto restore;
	}
	URO_BARRIER();r.ocs=uro_le32(old_list+8)&15;
	for (unsigned i=0;i<4;i++) r.response[i]=uro_be32(ucd+512+i*4);
	r.status=6;
	if (r.ocs || uro_be32(ucd+512)!=0x21000200 ||
	    uro_be32(ucd+516) || uro_be32(ucd+520) || uro_be32(ucd+524)) goto restore;
	r.hash=0xcbf29ce484222325ULL;
	for (uint32_t i=0;i<4096;i++) r.hash=(r.hash^*(volatile uint8_t *)(uintptr_t)(data+i))*0x100000001b3ULL;
	r.status=r.hash==PROBE_UFS_GPT_HASH ? 0 : 7;
restore:
	/* Never hand control to Android while our DMA remains active. */
	if (URO_RD(0x58) || URO_RD(0x78)) { uro_failure(&r,3);return r; }
	URO_WR(0x60,0);
	if (!uro_wait(0x60,1,0)) { uro_failure(&r,4);return r; }
	if (slot_written) for (unsigned i=0;i<8;i++) uro_put32(old_list+i*4,old_slot[i]);
	URO_BARRIER();URO_WR(0x60,run);
	if (!uro_wait(0x60,1,run)) { uro_failure(&r,5);return r; }
	/* Own only completion bit 0. Unexpected error/status bits require reset. */
	if (URO_RD(0x20)&~1u) { uro_failure(&r,6);return r; }
	for (unsigned i=0;i<5;i++) {
		uint32_t error=URO_RD(0x38+i*4);
		if (error) { r.failure_uic[i]=error;uro_failure(&r,7);return r; }
	}
	if (URO_RD(0x20)&1) URO_WR(0x20,1);
	URO_WR(0x24,ie);URO_BARRIER();
	r.restored=URO_RD(0x50)==lo && URO_RD(0x54)==hi && URO_RD(0x60)==run &&
	    URO_RD(0x24)==ie && URO_RD(0x20)==is && URO_RD(0x34)==hce &&
	    URO_RD(0x30)==hcs && URO_RD(0x80)==tmrun && URO_RD(0x70)==0 && URO_RD(0x74)==0 &&
	    URO_RD(0x18)==0 && URO_RD(0x4c)==0;
	for (unsigned i=0;i<8;i++) if (uro_le32(old_list+i*4)!=old_slot[i]) r.restored=0;
	if (!r.restored) uro_failure(&r,8);
	return r;
}
#endif
