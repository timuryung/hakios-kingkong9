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
};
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
	struct uro_result r={.status=1,.restored=1};
	const uint64_t list=PROBE_UFS_AREA, ucd=list+4096, data=list+8192;
	uint32_t cap=URO_RD(0), version=URO_RD(8), is=URO_RD(0x20), ie=URO_RD(0x24);
	uint32_t hcs=URO_RD(0x30), hce=URO_RD(0x34), lo=URO_RD(0x50), hi=URO_RD(0x54);
	uint32_t run=URO_RD(0x60), tmrun=URO_RD(0x80);
	uint64_t old_list=lo|((uint64_t)hi<<32);
	/* Only the state actually measured on this phone is eligible. */
	if (cap!=PROBE_UFS_CAP || version!=0x200 || !(cap&(1u<<24)) ||
	    hce!=1 || (hcs&7)!=7 || run!=1 || URO_RD(0x58) || URO_RD(0x78) ||
	    URO_RD(0x18) || URO_RD(0x4c) || URO_RD(0x70) || URO_RD(0x74) || is || URO_FREQ()==0 ||
	    old_list!=PROBE_UFS_OLD_LIST || (old_list&1023)) return r;
	r.status=2;
	if (!uro_old_ram(old_list,32)) return r;
	r.old_dw0=uro_le32(old_list);r.old_ucd=uro_pair(old_list+16);
	if (!uro_old_ram(r.old_ucd,32) || (r.old_ucd&127)) return r;
	r.old_upiu0=uro_be32(r.old_ucd);r.old_cdb0=uro_be32(r.old_ucd+16);
	/* If hardware ignored a new list base, its old slot must also be a plain
	 * read into isolated firmware scratch RAM, never a stale flash command. */
	if ((r.old_dw0&0x07800000)!=0x04000000 || (r.old_upiu0>>8)!=0x014002 ||
	    ((r.old_cdb0>>24)!=0x28 && (r.old_cdb0>>24)!=0x88)) return r;
	uint32_t prd=uro_le32(old_list+28), count=prd&65535;
	uint64_t prds=r.old_ucd+((uint64_t)(prd>>16)*4), total=0;
	if (!count || count>128 || !uro_old_ram(prds,(uint64_t)count*16)) return r;
	for (uint32_t i=0; i<count; i++) {
		uint64_t p=prds+i*16, target=uro_pair(p), size=(uint64_t)uro_le32(p+12)+1;
		if (uro_le32(p+8) || size>262144 || !uro_old_ram(target,size)) return r;
		total+=size;
	}
	if (!total || total!=uro_be32(r.old_ucd+12)) return r;
	/* This scratch area is disjoint from firmware buffers and every retained
	 * Android/XNU image. The host checks its physical RAM reservation. */
	for (uint32_t i=0; i<12288; i+=4) uro_put32(list+i,0);
	uro_put32(ucd,0x00024001); /* command=1, read=0x40, LUN=2, tag=0 */
	uro_put32(ucd+12,0x00100000); /* big-endian 4096 */
	uro_put32(ucd+16,0x00000028); /* READ(10) */
	uro_put32(ucd+20,0x00000100); /* LBA=1 in CDB bytes 2..5 */
	uro_put32(ucd+24,0x00000001); /* transfer length=1 in CDB bytes 7..8 */
	uro_put32(ucd+1024,(uint32_t)data);uro_put32(ucd+1028,(uint32_t)(data>>32));
	uro_put32(ucd+1036,4095);
	uro_put32(list,0x14000000); /* UFS command, device-to-host, no interrupt/crypto */
	uro_put32(list+8,15);uro_put32(list+16,(uint32_t)ucd);uro_put32(list+20,(uint32_t)(ucd>>32));
	uro_put32(list+24,0x00800080);uro_put32(list+28,0x01000001);
	URO_BARRIER();
	r.status=3;r.restored=0;
	URO_WR(0x24,0); /* prevent our completion from changing GIC pending state */
	URO_WR(0x60,0);
	if (!uro_wait(0x60,1,0)) goto restore;
	URO_WR(0x50,(uint32_t)list);URO_WR(0x54,(uint32_t)(list>>32));URO_BARRIER();
	if (URO_RD(0x50)!=(uint32_t)list || URO_RD(0x54)!=(uint32_t)(list>>32)) goto restore;
	URO_WR(0x60,1);
	if (!uro_wait(0x60,1,1) || !uro_wait(0x30,2,2)) goto restore;
	/* Recheck command bytes and every DMA pointer before ringing the doorbell. */
	r.status=4;
	if (uro_le32(list)!=0x14000000 || uro_pair(list+16)!=ucd ||
	    uro_le32(list+24)!=0x00800080 || uro_le32(list+28)!=0x01000001 ||
	    uro_be32(ucd)!=0x01400200 || uro_be32(ucd+12)!=4096 ||
	    uro_be32(ucd+16)!=0x28000000 || uro_be32(ucd+20)!=0x00010000 ||
	    uro_be32(ucd+24)!=0x01000000 || uro_pair(ucd+1024)!=data ||
	    uro_le32(ucd+1032) || uro_le32(ucd+1036)!=4095 || URO_RD(0x58)) goto restore;
	URO_BARRIER();URO_WR(0x58,1);r.commands=1;
	r.status=5;
	if (!uro_wait(0x58,1,0)) {
		/* UTRLCLR clears the selected bit when written as zero. */
		URO_WR(0x5c,0xfffffffeu);
		if (!uro_wait(0x58,1,0)) { r.status=100;return r; }
		goto restore;
	}
	URO_BARRIER();r.ocs=uro_le32(list+8)&15;
	for (unsigned i=0;i<4;i++) r.response[i]=uro_be32(ucd+512+i*4);
	r.status=6;
	if (r.ocs || uro_be32(ucd+512)!=0x21000200 ||
	    uro_be32(ucd+516) || uro_be32(ucd+520) || uro_be32(ucd+524)) goto restore;
	r.hash=0xcbf29ce484222325ULL;
	for (uint32_t i=0;i<4096;i++) r.hash=(r.hash^*(volatile uint8_t *)(uintptr_t)(data+i))*0x100000001b3ULL;
	r.status=r.hash==PROBE_UFS_GPT_HASH ? 0 : 7;
restore:
	/* Never hand control to Android while our DMA remains active. */
	if (URO_RD(0x58) || URO_RD(0x78)) { r.status=100;return r; }
	URO_WR(0x60,0);
	if (!uro_wait(0x60,1,0)) { r.status=100;return r; }
	URO_WR(0x50,lo);URO_WR(0x54,hi);URO_BARRIER();URO_WR(0x60,run);
	if (!uro_wait(0x60,1,run)) { r.status=100;return r; }
	/* Own only completion bit 0. Unexpected error/status bits require reset. */
	if (URO_RD(0x20)&~1u) { r.status=100;return r; }
	if (URO_RD(0x20)&1) URO_WR(0x20,1);
	URO_WR(0x24,ie);URO_BARRIER();
	r.restored=URO_RD(0x50)==lo && URO_RD(0x54)==hi && URO_RD(0x60)==run &&
	    URO_RD(0x24)==ie && URO_RD(0x20)==is && URO_RD(0x34)==hce &&
	    URO_RD(0x30)==hcs && URO_RD(0x80)==tmrun && URO_RD(0x70)==0 && URO_RD(0x74)==0 &&
	    URO_RD(0x18)==0 && URO_RD(0x4c)==0;
	if (!r.restored) r.status=100;
	return r;
}
#endif
