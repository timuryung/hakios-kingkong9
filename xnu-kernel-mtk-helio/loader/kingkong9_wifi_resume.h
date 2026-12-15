/* Preserve the nested loader power-cycle scope across XNU. The existing
 * probe_return path first flushes caches, disables translation, masks IRQs
 * and selects the clean loader stack. We rejoin the suspended C invocation
 * BEFORE its caller's activation records can be overwritten. */
#ifndef KINGKONG9_WIFI_RESUME_H
#define KINGKONG9_WIFI_RESUME_H
#include <stdint.h>
extern void kk9_enter(uint64_t entry,uint64_t args);
extern volatile uint64_t kk9_return_values[6];
extern void kk9_finish(uint64_t,uint64_t,uint64_t,uint64_t,uint64_t,uint64_t)
    __attribute__((noreturn));
/* Loader is compiled -mgeneral-regs-only. Save x18 too, even though Linux
 * AAPCS does not require it. Only the physical loader owns this context. */
__asm__(
    ".pushsection .bss, \"aw\", %nobits\n"
    ".balign 16\n"
    "kk9_saved_sp: .skip 16\n"
    ".global kk9_return_values\n"
    "kk9_return_values: .skip 48\n"
    ".popsection\n"
    ".pushsection .text, \"ax\"\n"
    ".balign 4\n"
    ".global kk9_enter\n"
    "kk9_enter:\n"
    "sub sp,sp,#112\n"
    "stp x18,x19,[sp,#0]\n"
    "stp x20,x21,[sp,#16]\n"
    "stp x22,x23,[sp,#32]\n"
    "stp x24,x25,[sp,#48]\n"
    "stp x26,x27,[sp,#64]\n"
    "stp x28,x29,[sp,#80]\n"
    "str x30,[sp,#96]\n"
    "adr x9,kk9_saved_sp\n"
    "mov x10,sp\n"
    "mvn x11,x10\n"
    "stp x10,x11,[x9]\n"
    "dsb sy\n"
    "b probe_enter\n"
    ".global probe_returned\n"
    "probe_returned:\n"
    "adr x9,kk9_saved_sp\n"
    "ldp x10,x11,[x9]\n"
    "cbz x10,kk9_finish\n"
    "mvn x11,x11\n"
    "cmp x10,x11\n"
    "b.ne kk9_bad_context\n"
    "tst x10,#15\n"
    "b.ne kk9_bad_context\n"
    "adr x11,__main_stack_bottom\n"
    "cmp x10,x11\n"
    "b.lo kk9_bad_context\n"
    "adr x11,__main_stack_top\n"
    "sub x11,x11,#112\n"
    "cmp x10,x11\n"
    "b.hi kk9_bad_context\n"
    "stp xzr,xzr,[x9]\n"
    "adr x9,kk9_return_values\n"
    "stp x0,x1,[x9]\n"
    "stp x2,x3,[x9,#16]\n"
    "stp x4,x5,[x9,#32]\n"
    "mov sp,x10\n"
    "ldp x18,x19,[sp,#0]\n"
    "ldp x20,x21,[sp,#16]\n"
    "ldp x22,x23,[sp,#32]\n"
    "ldp x24,x25,[sp,#48]\n"
    "ldp x26,x27,[sp,#64]\n"
    "ldp x28,x29,[sp,#80]\n"
    "ldr x30,[sp,#96]\n"
    "add sp,sp,#112\n"
    "ret\n"
    /* An invalid loader stack cannot be used to unwind active DMA. */
    "kk9_bad_context: wfe\n"
    "b kk9_bad_context\n"
    ".popsection\n");
#endif
