/* Bootloader framebuffer diagnostic; no display-register writes.
 * Only enabled by a package built from this phone's captured overlay registers.
 * Runs after XNU returns, with the MMU off. Saves/restores every touched pixel.
 */
#include "checkpoint_font.h"
static uint32_t screen_x, screen_y;
static void screen_character(char c)
{
	if (c == '\r') return;
	if (c == '\n' || screen_x + 16 > PROBE_FB_WIDTH - 32) {
		screen_x = 32; screen_y += 32;
		if (c == '\n') return;
	}
	if (screen_y + 32 > PROBE_FB_ROWS - 32) return;
	if ((unsigned char)c < 32 || (unsigned char)c > 126) c = '?';
	for (unsigned y = 0; y < 32; y++) {
		uint8_t row = checkpoint_font[(unsigned char)c - 32][y / 2];
		volatile uint32_t *dst = (volatile uint32_t *)(PROBE_FB_BASE +
		    (screen_y + y) * PROBE_FB_PITCH + screen_x * 4);
		for (unsigned x = 0; x < 16; x++) dst[x] = (row & (0x80u >> (x / 2))) ? 0xffffffffu : 0xff000000u;
	}
	screen_x += 16;
}
static void screen_string(const char *s) { while (*s) screen_character(*s++); }

void probe_console_wait(void) __attribute__((noinline));
void probe_console_wait(void)
{
	uint64_t start, now, frequency;
	__asm__ volatile("mrs %0, cntfrq_el0; isb; mrs %1, cntpct_el0" : "=r"(frequency), "=r"(start));
	if (!frequency || frequency > 1000000000ULL) return;
	do {
		__asm__ volatile("yield; isb; mrs %0, cntpct_el0" : "=r"(now));
	} while (now - start < frequency * 5);
}

static int probe_framebuffer_matches(void)
{
	const uint64_t ovl = PROBE_FB_OVL;
	/* Exact runtime checks: a stale address, format, pitch or routing declines drawing. */
	if (*(volatile uint32_t *)(ovl + 0x0c) != PROBE_FB_ENABLE ||
	    *(volatile uint32_t *)(ovl + 0x2c) != PROBE_FB_LAYERS ||
	    *(volatile uint32_t *)(ovl + 0x20) != PROBE_FB_SIZE_REG ||
	    *(volatile uint32_t *)(ovl + 0x50) != PROBE_FB_FORMAT ||
	    *(volatile uint32_t *)(ovl + 0x58) != PROBE_FB_SIZE_REG ||
	    *(volatile uint32_t *)(ovl + 0x5c) != 0 ||
	    *(volatile uint32_t *)(ovl + 0x64) != PROBE_FB_PITCH ||
	    *(volatile uint32_t *)(ovl + 0xf60) != PROBE_FB_BASE) {
		return 0;
	}
	return 1;
}

#if defined(PROBE_XNU_FB)
static uint64_t xnu_fb_hash;
static uint8_t xnu_fb_saved;
static uint64_t probe_fb_hash(volatile uint32_t *p)
{
	uint64_t h=0xcbf29ce484222325ULL;
	for(uint64_t i=0;i<PROBE_XNU_FB_BYTES/4;i++) h=(h^p[i])*0x100000001b3ULL;
	return h;
}
static int probe_framebuffer_save(void)
{
	if(!probe_framebuffer_matches()) return 0;
	volatile uint32_t *fb=(volatile uint32_t *)PROBE_FB_BASE;
	volatile uint32_t *save=(volatile uint32_t *)PROBE_XNU_FB_BACKUP;
	for(uint64_t i=0;i<PROBE_XNU_FB_BYTES/4;i++) save[i]=fb[i];
	__asm__ volatile("dsb sy" ::: "memory");
	xnu_fb_hash=probe_fb_hash(save);xnu_fb_saved=1;
	puts("Full framebuffer backed up for XNU\n");
	return 1;
}
static void probe_framebuffer_restore(void)
{
	if(!xnu_fb_saved)return;
	volatile uint32_t *fb=(volatile uint32_t *)PROBE_FB_BASE;
	volatile uint32_t *save=(volatile uint32_t *)PROBE_XNU_FB_BACKUP;
	if(probe_fb_hash(save)!=xnu_fb_hash){puts("Full framebuffer backup CORRUPT\n");return;}
	puts(probe_fb_hash(fb)!=xnu_fb_hash ? "XNU framebuffer pixels changed\n" : "XNU framebuffer pixels unchanged\n");
	/* A small RGB565 sample goes into pstore before restoration. It is actual
	 * scanout memory, not a synthesized screen or a claim about touch support. */
	puts("XNU_SCREEN_RGB565_BEGIN 90 201 step12\n");
	for(unsigned y=0;y<201;y++){
		for(unsigned x=0;x<90;x++){
			uint32_t p=fb[y*12*(PROBE_FB_PITCH/4)+x*12];
			uint32_t c=((p>>8)&0xf800)|((p>>5)&0x7e0)|((p>>3)&31);
			for(int shift=12;shift>=0;shift-=4)putc("0123456789abcdef"[(c>>shift)&15]);
		}
		putc('\n');
	}
	puts("XNU_SCREEN_RGB565_END\n");
	for(uint64_t i=0;i<PROBE_XNU_FB_BYTES/4;i++) fb[i]=save[i];
	__asm__ volatile("dsb sy" ::: "memory");
	puts(probe_fb_hash(fb)==xnu_fb_hash ? "Full framebuffer restored and verified\n" : "Full framebuffer restore MISMATCH\n");
}
#endif

static int probe_console_show(uint64_t log, uint64_t length, uint64_t reason, uint64_t code)
{
	if(!probe_framebuffer_matches()){
		puts("Framebuffer state changed; console declined\n");return 0;
	}
	volatile uint32_t *fb = (volatile uint32_t *)PROBE_FB_BASE;
	volatile uint32_t *save = (volatile uint32_t *)PROBE_FB_BACKUP;
	const uint64_t words = PROBE_FB_PITCH * PROBE_FB_ROWS / 4;
	for (uint64_t i = 0; i < words; i++) save[i] = fb[i];
	for (uint64_t i = 0; i < words; i++) fb[i] = 0xff000000u;
	screen_x = 32; screen_y = 32;
	screen_string("CUBOT KINGKONG 9 - XNU BOOT LOG\n\n");
	if (reason == 0) screen_string("Timed system test completed.\n");
	else if (reason == 2 && code == PROBE_CHECKPOINT) screen_string("Kernel checkpoint reached.\n");
	else screen_string("Kernel returned with an error.\n");
	screen_string("Android returns automatically after this test.\n");
	screen_string("This screen shows the saved startup log.\n\n");
	for (uint64_t i = 0; i < length; i++) screen_character(((const volatile char *)log)[i]);
	__asm__ volatile("dsb sy" : : : "memory");
	puts("Framebuffer console drawn; holding 5 seconds\n");
	probe_console_wait();
	for (uint64_t i = 0; i < words; i++) fb[i] = save[i];
	__asm__ volatile("dsb sy" : : : "memory");
	for (uint64_t i = 0; i < words; i++) {
		if (fb[i] != save[i]) { puts("Framebuffer restore MISMATCH\n"); return 0; }
	}
	puts("Framebuffer pixels restored and verified\n");
	return 1;
}
