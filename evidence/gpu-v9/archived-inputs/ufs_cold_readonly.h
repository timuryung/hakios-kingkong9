/* Experimental MT6789 host/link reinitialization, NOP, one GPT READ(10).
 * Only the stock Android UFS device-reset SMC; no power-control SMC,
 * storage-write opcode or partition write. The only modifying query sets
 * the volatile fDeviceInit initialization flag (never attributes/descriptors).
 * Linux UFSHCI/MediaTek definitions and NativeMtkUfs (yunluo) were consulted.
 * The final handoff deliberately disables HCE, proving DMA is stopped, so
 * Android's driver initializes the controller. It is NOT exact state restore.
 */
#ifndef HAKIOS_UFS_COLD_READONLY_H
#define HAKIOS_UFS_COLD_READONLY_H
#include <stdint.h>
struct ucr_result {
	uint32_t status, handoff_safe, reads, nops, stage, opcode, uic_result, ocs;
	uint32_t errors[5], interrupt_status;
	uint64_t hash;
	uint32_t attempts;
	uint64_t reset_assert_result, reset_release_result;
	uint32_t queries, init_flag, response[16];
	uint32_t unit_attention_retries, unit_attention_response[16];
	uint32_t bulk_status, bulk_reads;
	uint64_t bulk_bytes, bulk_hash, bulk_ticks;
	uint64_t bulk_prepare_ticks, bulk_wait_ticks, bulk_hash_ticks, timer_frequency;
	uint32_t hs_status, hs_mode, hs_upmcrs, hs_attribute;
	uint32_t hs_rx_max, hs_peer_rx_max, hs_rx_lanes, hs_tx_lanes;
	uint32_t system_status, system_reads;
	uint64_t system_bytes, system_hash, system_ticks, system_hash_ticks;
	uint32_t watchdog_mode, watchdog_length, watchdog_status, watchdog_pets, watchdog_preserved;
};
static uint32_t ucr_ld(uint64_t p) { return *(volatile uint32_t *)(uintptr_t)p; }
static void ucr_st(uint64_t p,uint32_t v) { *(volatile uint32_t *)(uintptr_t)p=v; }
#ifndef URO_PROGRESS
#define URO_PROGRESS(phase,done,total) ((void)0)
#endif
#if defined(PROBE_WATCHDOG_BASE)
static uint32_t ucr_watchdog_pets;
static void ucr_watchdog_pet(void) {
	/* Linux mtk_wdt_ping, DT-compatible mt6589 block: reload only.
	 * Never disable the watchdog or change its mode/timeout. Feed only
	 * at bounded progress points, so a stalled loader still resets. */
	ucr_st(PROBE_WATCHDOG_BASE+8,0x1971);URO_BARRIER();ucr_watchdog_pets++;
}
#else
static void ucr_watchdog_pet(void) {}
#endif
__attribute__((noinline,used)) static uint64_t ucr_hash(uint64_t address,uint64_t bytes) {
	/* Aligned images are multiples of eight. One uncached RAM load per
	 * eight bytes, retaining exactly the byte-order FNV-1a checksum. */
	uint64_t hash=0xcbf29ce484222325ULL;
	for(uint64_t i=0;i<bytes;i+=8) {
		if((i&((16ULL<<20)-1))==0){ucr_watchdog_pet();URO_PROGRESS(2,i,bytes);}
		uint64_t word=*(volatile uint64_t *)(uintptr_t)(address+i);
		for(unsigned j=0;j<8;j++){hash=(hash^(uint8_t)word)*0x100000001b3ULL;word>>=8;}
	}
	return hash;
}
static uint32_t ucr_be(uint64_t p) {
	volatile uint8_t *b=(volatile uint8_t *)(uintptr_t)p;
	return (uint32_t)b[0]<<24|(uint32_t)b[1]<<16|(uint32_t)b[2]<<8|b[3];
}
static int ucr_wait(uint32_t off,uint32_t mask,uint32_t value,uint32_t ms) {
	uint64_t start=URO_TICKS(),limit=URO_FREQ()*ms/1000;
	for(unsigned i=0;i<4000000;i++) {
		if((URO_RD(off)&mask)==value)return 1;
		if(URO_TICKS()-start>=limit)break;
	}
	return 0;
}
static void ucr_delay(uint32_t us) {
	uint64_t start=URO_TICKS(),limit=URO_FREQ()*us/1000000;
	while(URO_TICKS()-start<limit) __asm__ volatile("yield");
}
static void ucr_host_reset(void) {
	/* Dedicated SET/CLR registers, verified against the phone's live DT.
	 * These are local HCI/crypto/UniPro resets, not the storage device reset.
	 * Linux MediaTek HCE PRE uses this order and a 100 us assertion pulse. */
	ucr_st(PROBE_UFS_RESET_HCI_ASSERT,PROBE_UFS_RESET_HCI_MASK);
	ucr_st(PROBE_UFS_RESET_CRYPTO_ASSERT,PROBE_UFS_RESET_CRYPTO_MASK);
	ucr_st(PROBE_UFS_RESET_UNIPRO_ASSERT,PROBE_UFS_RESET_UNIPRO_MASK);
	URO_BARRIER();ucr_delay(100);
	ucr_st(PROBE_UFS_RESET_UNIPRO_RELEASE,PROBE_UFS_RESET_UNIPRO_MASK);
	ucr_st(PROBE_UFS_RESET_CRYPTO_RELEASE,PROBE_UFS_RESET_CRYPTO_MASK);
	ucr_st(PROBE_UFS_RESET_HCI_RELEASE,PROBE_UFS_RESET_HCI_MASK);
	URO_BARRIER();
}
__attribute__((noinline,used)) static uint64_t ucr_device_reset(uint64_t high) {
	/* Verified in this phone's official ufs-mediatek-mod.ko reset routine.
	 * SMCCC: function 0xc2000276, operation BIT(1), active-low reset value. */
	register uint64_t x0 __asm__("x0")=PROBE_UFS_RESET_SMC;
	register uint64_t x1 __asm__("x1")=2;
	register uint64_t x2 __asm__("x2")=high;
	register uint64_t x3 __asm__("x3")=0,x4 __asm__("x4")=0,x5 __asm__("x5")=0;
	register uint64_t x6 __asm__("x6")=0,x7 __asm__("x7")=0;
	__asm__ volatile(".global ucr_device_reset_smc\nucr_device_reset_smc:\nsmc #0"
		: "+r"(x0),"+r"(x1),"+r"(x2),"+r"(x3),"+r"(x4),"+r"(x5),"+r"(x6),"+r"(x7)
		: : "x8","x9","x10","x11","x12","x13","x14","x15","x16","x17","memory","cc");
	return x0;
}
static void ucr_errors(struct ucr_result *r) {
	r->interrupt_status|=URO_RD(0x20);
	for(unsigned i=0;i<5;i++)r->errors[i]|=URO_RD(0x38+i*4);
}
static int ucr_uic(struct ucr_result *r,uint32_t opcode,uint32_t attr,uint32_t value,uint32_t *out) {
	r->opcode=opcode;r->uic_result=0xffffffffu;
	if(!ucr_wait(0x30,8,8,100))return 0;
	/* Acknowledge only completion/error reports, after recording them. */
	ucr_errors(r);URO_WR(0x20,URO_RD(0x20)&0x404);
	URO_WR(0x94,attr<<16);URO_WR(0x98,0);URO_WR(0x9c,value);
	URO_BARRIER();URO_WR(0x90,opcode);URO_BARRIER();
	if(!ucr_wait(0x20,0x400,0x400,500)) { ucr_errors(r);return 0; }
	r->uic_result=URO_RD(0x98)&255;
	if(out)*out=URO_RD(0x9c);
	ucr_errors(r);URO_WR(0x20,URO_RD(0x20)&0x404);
	return r->uic_result==0;
}
static void ucr_put_be(uint64_t p,uint32_t v) {
	volatile uint8_t *b=(volatile uint8_t *)(uintptr_t)p;
	for(unsigned i=0;i<4;i++)b[i]=(uint8_t)(v>>(24-8*i));
}
#if defined(PROBE_UFS_HS_G1)
static int ucr_hs_g1(struct ucr_result *r) {
	/* Linux ufshcd_dme_change_power_mode: HS-G1, one lane, series A.
	 * UIC command completion alone is not sufficient. After UIC_POWER_MODE,
	 * host-initiated success is PWR_LOCAL (1), followed by attribute readback.
	 * No PHY clock changes, storage writes, or device power-control SMC. */
	r->hs_status=2;
	const uint32_t caps[]={0x1581,0x1561,0x1587,0x1587};
	uint32_t *values[]={&r->hs_rx_lanes,&r->hs_tx_lanes,&r->hs_rx_max,&r->hs_peer_rx_max};
	if(URO_RD(0x58) || URO_RD(0x78))return 0;
	for(unsigned i=0;i<4;i++) {
		r->hs_attribute=caps[i];
		if(!ucr_uic(r,i==3?3:1,caps[i],0,values[i]) || !*values[i])return 0;
	}
	if(r->hs_rx_lanes>2 || r->hs_tx_lanes>2)return 0;
	r->hs_status=3;
	const uint32_t attrs[][2]={{0x1583,1},{0x1580,1},{0x1584,1},
		{0x1568,1},{0x1560,1},{0x1569,1},{0x156a,1},
		{0x15b0,8191},{0x15b1,65535},{0x15b2,32767},
		{0x15b3,8191},{0x15b4,65535},{0x15b5,32767},
		{0xd041,8191},{0xd042,65535},{0xd043,32767}};
	for(unsigned i=0;i<sizeof(attrs)/sizeof(attrs[0]);i++) {
		r->hs_attribute=attrs[i][0];
		if(!ucr_uic(r,2,attrs[i][0],attrs[i][1],0))return 0;
	}
	r->hs_status=4;r->hs_attribute=0x1571;
	URO_WR(0x20,URO_RD(0x20)&0x10);
	if(!ucr_uic(r,2,0x1571,0x11,0) || !ucr_wait(0x20,0x10,0x10,500))return 0;
	r->hs_upmcrs=(URO_RD(0x30)>>8)&7;
	ucr_errors(r);URO_WR(0x20,URO_RD(0x20)&0x10);
	if(r->hs_upmcrs!=1 || (URO_RD(0x20)&0x71880))return 0;
	r->hs_status=5;
	const uint32_t check[][2]={{0x1571,0x11},{0x1583,1},{0x1568,1},{0x1580,1},{0x1560,1},{0x156a,1}};
	for(unsigned i=0;i<sizeof(check)/sizeof(check[0]);i++) {
		uint32_t value=0;r->hs_attribute=check[i][0];
		if(!ucr_uic(r,1,check[i][0],0,&value))return 0;
		if(!i)r->hs_mode=value;
		if(value!=check[i][1])return 0;
	}
	r->hs_status=0;return 1;
}
#endif
static int ucr_request(struct ucr_result *r,unsigned kind,uint32_t lba,uint32_t blocks,uint64_t data) {
	const int read=kind==1,query=kind>=2;
	const uint64_t area=PROBE_UFS_AREA,ucd=area+4096;
	int bulk=0;
	if(kind>3)return 0;
	if(read) {
		int allowed=lba==1 && blocks==1 && data==area+8192;
#if defined(PROBE_UFS_BULK_DEST)
		if(blocks && blocks<=16 && lba>=PROBE_UFS_BULK_LBA &&
		   (uint64_t)lba+blocks<=PROBE_UFS_BULK_LBA+PROBE_UFS_BULK_BYTES/4096 &&
		   data==PROBE_UFS_BULK_DEST+((uint64_t)lba-PROBE_UFS_BULK_LBA)*4096)allowed=bulk=1;
#endif
#if defined(PROBE_UFS_SYSTEM_DEST)
		if(blocks && blocks<=16 && lba>=PROBE_UFS_SYSTEM_LBA &&
		   (uint64_t)lba+blocks<=PROBE_UFS_SYSTEM_LBA+PROBE_UFS_SYSTEM_BYTES/4096 &&
		   data==PROBE_UFS_SYSTEM_DEST+((uint64_t)lba-PROBE_UFS_SYSTEM_LBA)*4096)allowed=bulk=1;
#endif
		if(!allowed)return 0;
	} else if(lba || blocks || data)return 0;
	uint64_t prepare_start=bulk?URO_TICKS():0;
	const uint32_t bytes=blocks*4096;
	for(unsigned i=0;i<4096;i+=4)ucr_st(ucd+i,0);
	if(read) {
		for(unsigned i=0;i<bytes;i+=8)*(volatile uint64_t *)(uintptr_t)(data+i)=0;
		ucr_st(ucd,0x00024001);ucr_put_be(ucd+12,bytes);
		ucr_st(ucd+16,0x28);ucr_put_be(ucd+18,lba);
		*(volatile uint8_t *)(uintptr_t)(ucd+23)=(uint8_t)(blocks>>8);
		*(volatile uint8_t *)(uintptr_t)(ucd+24)=(uint8_t)blocks;
		ucr_st(ucd+1024,(uint32_t)data);ucr_st(ucd+1028,(uint32_t)(data>>32));
		ucr_st(ucd+1036,bytes-1);
	}
	if(query) {
		/* SET_FLAG(6)/READ_FLAG(5), fDeviceInit(1), index/selector/value 0. */
		ucr_st(ucd,0x16);ucr_st(ucd+4,kind==2?0x8100:0x100);
		ucr_st(ucd+12,kind==2?0x106:0x105);
	}
	ucr_st(area,read?0x15000000:0x11000000);ucr_st(area+4,0);ucr_st(area+8,15);ucr_st(area+12,0);
	ucr_st(area+16,(uint32_t)ucd);ucr_st(area+20,(uint32_t)(ucd>>32));
	ucr_st(area+24,0x00800080);ucr_st(area+28,read?0x01000001:0x01000000);
	if(URO_RD(0x58) || URO_RD(0x78))return 0;
	URO_WR(0x20,URO_RD(0x20)&1);URO_BARRIER();
	if(bulk)r->bulk_prepare_ticks+=URO_TICKS()-prepare_start;
	if(bulk)r->bulk_reads++;else if(read)r->reads++;else if(query)r->queries++;else r->nops++;
	URO_WR(0x58,1);URO_BARRIER();
	uint64_t start=URO_TICKS(),limit=URO_FREQ()/2;
	for(unsigned i=0;i<4000000;i++) {
		if((ucr_ld(area+8)&15)!=15)break;
		if(URO_TICKS()-start>=limit)break;
	}
	if(bulk)r->bulk_wait_ticks+=URO_TICKS()-start;
	URO_BARRIER();r->ocs=ucr_ld(area+8)&15;
	for(unsigned i=0;i<16;i++)r->response[i]=ucr_be(ucd+512+i*4);
	ucr_errors(r);
	if(r->ocs || URO_RD(0x58) || (URO_RD(0x20)&0x71880))return 0;
	if(read) {
		if(ucr_be(ucd+512)!=0x21000200 || ucr_be(ucd+516) || ucr_be(ucd+520) || ucr_be(ucd+524))return 0;
	} else if(query) {
		if(r->response[0]!=0x36000000 || (r->response[1]&0xff00ffff) || r->response[2] ||
		   r->response[3]!=(kind==2?0x06010000:0x05010000) || r->response[4] || r->response[5]>1)return 0;
		r->init_flag=r->response[5];
	} else if(ucr_be(ucd+512)!=0x20000000 || ucr_be(ucd+516) || ucr_be(ucd+520))return 0;
	URO_WR(0x20,URO_RD(0x20)&1);
	return 1;
}
static int ucr_transfer(struct ucr_result *r,unsigned kind) {
	return ucr_request(r,kind,kind==1?1:0,kind==1?1:0,kind==1?PROBE_UFS_AREA+8192:0);
}
#if defined(PROBE_UFS_BULK_DEST)
__attribute__((noinline,used)) static void ucr_load_image(struct ucr_result *r,uint64_t dest,uint64_t bytes,uint32_t lba,uint64_t expected) {
	r->bulk_status=2;
	ucr_watchdog_pet();URO_PROGRESS(1,0,bytes);
	uint64_t start=URO_TICKS();
	while(r->bulk_bytes<bytes) {
		uint64_t left=bytes-r->bulk_bytes;
		uint32_t blocks=left>65536?16:(uint32_t)(left/4096);
		if(!ucr_request(r,1,lba+(uint32_t)(r->bulk_bytes/4096),blocks,dest+r->bulk_bytes))return;
		r->bulk_bytes+=(uint64_t)blocks*4096;
		if((r->bulk_bytes&((16ULL<<20)-1))==0){ucr_watchdog_pet();URO_PROGRESS(1,r->bulk_bytes,bytes);}
		if(URO_TICKS()-start>URO_FREQ()*120)return;
	}
	r->bulk_ticks=URO_TICKS()-start;
	uint64_t hash_start=URO_TICKS();r->bulk_hash=ucr_hash(dest,bytes);
	r->bulk_hash_ticks=URO_TICKS()-hash_start;
	uint64_t count=(uint64_t)ucr_ld(dest+40)|((uint64_t)ucr_ld(dest+44)<<32);
	r->bulk_status=(r->bulk_hash==expected && ucr_ld(dest+32)==0x4253584e &&
	    ucr_ld(dest+36)==4096 && count==bytes/4096)?0:3;
}
#endif
static int ucr_reset_attention(const struct ucr_result *r) {
	/* Exact phone-observed response: CHECK CONDITION, fixed sense 6/29/02
	 * (UNIT ATTENTION / SCSI bus reset). No generic retry or error masking. */
	const uint32_t expected[16]={0x21000200,0x102,0x14,0,0,0,0,0,
		0x00127000,0x06000000,0x000a0000,0x00002902,0,0,0,0};
	if(r->ocs || r->reads!=1 || URO_RD(0x58) || (URO_RD(0x20)&0x71880))return 0;
	for(unsigned i=1;i<5;i++)if(r->errors[i])return 0;
	for(unsigned i=0;i<16;i++)if(r->response[i]!=expected[i])return 0;
	return 1;
}
static struct ucr_result ucr_probe(void) {
	struct ucr_result r;
	for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&r)[i]=0;
	r.status=1;r.handoff_safe=1;
	r.bulk_status=1;
	r.hs_status=1;
	r.system_status=1;
	r.timer_frequency=URO_FREQ();
	if(URO_FREQ()==0 || URO_RD(0)!=PROBE_UFS_CAP || URO_RD(8)!=0x200 ||
	   URO_RD(0x34)!=1 || URO_RD(0x58) || URO_RD(0x78))return r;
#if defined(PROBE_WATCHDOG_BASE)
	ucr_watchdog_pets=0;
	r.watchdog_mode=ucr_ld(PROBE_WATCHDOG_BASE);r.watchdog_length=ucr_ld(PROBE_WATCHDOG_BASE+4);
	r.watchdog_status=ucr_ld(PROBE_WATCHDOG_BASE+12);
	ucr_watchdog_pet();URO_PROGRESS(0,r.watchdog_mode,r.watchdog_length);
#endif
	/* These registers are preserved; no original queue bytes are touched. */
	const uint32_t offsets[]={0x24,0x18,0x4c,0x50,0x54,0x70,0x74,0x140};
	uint32_t saved[8];for(unsigned i=0;i<8;i++)saved[i]=URO_RD(offsets[i]);
	uint32_t savepower=0;
	r.handoff_safe=0;r.stage=1;r.status=2;
	URO_WR(0x24,0);URO_WR(0x60,0);URO_WR(0x80,0);URO_WR(0x34,0);
	if(!ucr_wait(0x34,1,0,100))goto finish;
	/* No DMA buffer is reused before the controller acknowledges disable. */
	for(unsigned i=0;i<12288;i+=4)ucr_st(PROBE_UFS_AREA+i,0);
	ucr_errors(&r);URO_WR(0x20,URO_RD(0x20));
	int linked=0;
	/* Linux ufshcd_link_startup resets the local host before retrying a
	 * failed DME_LINKSTARTUP. Bound this probe to three attempts total. */
	for(unsigned attempt=0;attempt<3;attempt++) {
		r.attempts=attempt+1;
		if(attempt) {
			URO_WR(0x34,0);if(!ucr_wait(0x34,1,0,100))goto finish;
			ucr_errors(&r);URO_WR(0x20,URO_RD(0x20));
		}
		r.stage=9;
		r.reset_assert_result=ucr_device_reset(0);ucr_delay(10);
		/* Always release, even if assertion reports an error. */
		r.reset_release_result=ucr_device_reset(1);ucr_delay(10000);
		if(r.reset_assert_result || r.reset_release_result)goto finish;
		ucr_host_reset();
		URO_WR(0x24,0);URO_WR(0x18,0);URO_WR(0x4c,0);URO_WR(0x140,saved[7]|0x80);
		r.stage=2;URO_WR(0x34,1);ucr_delay(600);
		if(!ucr_wait(0x34,1,1,100) || !ucr_wait(0x30,8,8,100))goto finish;
		r.stage=3;
		if(!ucr_uic(&r,2,0xd0a8,0,0) || !ucr_uic(&r,2,0x155e,0,0) ||
		   !ucr_uic(&r,1,0xd0a6,0,&savepower) || !ucr_uic(&r,2,0xd0a6,savepower&~64u,0))goto finish;
		r.stage=4;
		if(ucr_uic(&r,0x16,0,0,0) && ucr_wait(0x30,15,15,100)) { linked=1;break; }
	}
	if(!linked)goto finish;
	/* Initialize and verify GPT at the default PWM rate before optional HS. */
	r.stage=5;
	URO_WR(0x50,(uint32_t)PROBE_UFS_AREA);URO_WR(0x54,(uint32_t)(PROBE_UFS_AREA>>32));
	URO_WR(0x70,(uint32_t)(PROBE_UFS_AREA+1024));URO_WR(0x74,(uint32_t)((PROBE_UFS_AREA+1024)>>32));
	URO_BARRIER();URO_WR(0x80,1);URO_WR(0x60,1);
	if(!ucr_wait(0x60,1,1,100))goto finish;
	r.stage=6;if(!ucr_transfer(&r,0))goto finish;
	r.stage=10;if(!ucr_transfer(&r,2))goto finish;
	uint64_t init_start=URO_TICKS();
	for(unsigned i=0;i<150;i++) {
		if(!ucr_transfer(&r,3))goto finish;
		if(!r.init_flag)break;
		if(URO_TICKS()-init_start>=URO_FREQ()*3/2)goto finish;
		ucr_delay(10000);
	}
	if(r.init_flag)goto finish;
	r.stage=7;
	if(!ucr_transfer(&r,1)) {
		if(!ucr_reset_attention(&r))goto finish;
		for(unsigned i=0;i<16;i++)r.unit_attention_response[i]=r.response[i];
		r.unit_attention_retries=1;
		if(!ucr_transfer(&r,1))goto finish;
	}
	r.hash=ucr_hash(PROBE_UFS_AREA+8192,4096);
	r.status=r.hash==PROBE_UFS_GPT_HASH?0:3;r.stage=8;
#if defined(PROBE_UFS_BULK_DEST)
	if(r.status)goto finish;
#if defined(PROBE_UFS_HS_G1)
	r.stage=13;r.bulk_status=4;
	if(!ucr_hs_g1(&r))goto finish;
#endif
	r.stage=11;
	ucr_load_image(&r,PROBE_UFS_BULK_DEST,PROBE_UFS_BULK_BYTES,PROBE_UFS_BULK_LBA,PROBE_UFS_BULK_HASH);
	r.stage=12;
#if defined(PROBE_UFS_SYSTEM_DEST)
	if(r.bulk_status)goto finish;
	r.stage=14;
	struct ucr_result sr;for(unsigned i=0;i<sizeof(sr);i++)((volatile uint8_t *)&sr)[i]=0;
	ucr_load_image(&sr,PROBE_UFS_SYSTEM_DEST,PROBE_UFS_SYSTEM_BYTES,PROBE_UFS_SYSTEM_LBA,PROBE_UFS_SYSTEM_HASH);
	r.system_status=sr.bulk_status;r.system_reads=sr.bulk_reads;r.system_bytes=sr.bulk_bytes;
	r.system_hash=sr.bulk_hash;r.system_ticks=sr.bulk_ticks;r.system_hash_ticks=sr.bulk_hash_ticks;
	r.ocs=sr.ocs;r.interrupt_status|=sr.interrupt_status;
	for(unsigned i=0;i<5;i++)r.errors[i]|=sr.errors[i];
	for(unsigned i=0;i<16;i++)r.response[i]=sr.response[i];
	r.stage=15;
#endif
#endif
finish:
#if defined(PROBE_WATCHDOG_BASE)
	ucr_watchdog_pet();r.watchdog_pets=ucr_watchdog_pets;
	r.watchdog_preserved=ucr_ld(PROBE_WATCHDOG_BASE)==r.watchdog_mode && ucr_ld(PROBE_WATCHDOG_BASE+4)==r.watchdog_length;
#endif
	/* Always quiesce, including timeout/error paths. HCE=0 is the handoff
	 * contract: Android must initialize its controller, never resume ours. */
	ucr_errors(&r);URO_WR(0x24,0);URO_WR(0x60,0);URO_WR(0x80,0);URO_WR(0x34,0);
	if(!ucr_wait(0x34,1,0,100) || URO_RD(0x58) || URO_RD(0x78)) { r.status=100;return r; }
	for(unsigned i=1;i<8;i++)URO_WR(offsets[i],saved[i]);
	URO_WR(0x20,URO_RD(0x20));URO_BARRIER();
	r.handoff_safe=URO_RD(0x34)==0 && URO_RD(0x24)==0 && URO_RD(0x60)==0 && URO_RD(0x80)==0;
	for(unsigned i=1;i<8;i++)if(URO_RD(offsets[i])!=saved[i])r.handoff_safe=0;
	if(r.reset_release_result)r.handoff_safe=0;
	if(!r.handoff_safe)r.status=100;
	return r;
}
#endif
