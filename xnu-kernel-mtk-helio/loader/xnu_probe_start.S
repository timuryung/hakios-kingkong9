/* Early XNU checkpoints only. All addresses come from a checked host package.
 * Android's kernel and the appended relocation stub stay intact throughout.
 * The return path cleans data caches before disabling the MMU/data cache.
 */
.section .text.boot
.global _start, probe_return, probe_enter, probe_chain, probe_vectors
_start:
    b entry
    .word 0
    .quad TEXT_OFFSET
    .quad 0
    .quad 0x0a
    .quad 0
    .quad 0
    .quad 0
    .ascii "ARM\x64"
    .word 0
entry:
    msr daifset, #0xf
    mov x19, x0
    ldr x0, =__main_stack_top
    mov sp, x0
    ldr x0, =__bss_start
    ldr x1, =__bss_end
1:  cmp x0, x1
    b.hs 2f
    str xzr, [x0], #8
    b 1b
2:  mov x0, x19
    bl probe_main
3:  wfe
    b 3b

/* The probe only enters XNU from EL1. EL2 is reported and chains Android. */
probe_enter:
    mov x16, x0
    mov x0, x1
    adrp x9, probe_vectors
    add x9, x9, :lo12:probe_vectors
    msr vbar_el1, x9
    dsb sy
    ic iallu
    dsb sy
    isb
    br x16

probe_return:
    msr daifset, #0xf
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, x4
    mov x24, x5
    /* No stack or memory accesses until dirty XNU state is written back. */
    bl probe_clean_all
    mrs x9, sctlr_el1
    bic x9, x9, #1
    bic x9, x9, #4
    bic x9, x9, #0x1000
    msr sctlr_el1, x9
    isb
    ic iallu
    tlbi vmalle1
    dsb sy
    isb
    ldr x9, =__main_stack_top
    mov sp, x9
    mov x0, x19
    mov x1, x20
    mov x2, x21
    mov x3, x22
    mov x4, x23
    mov x5, x24
    bl probe_returned
3:  wfe
    b 3b

/* x0=DTB, x1=dst, x2=src, x3=copy bytes, x4=Android entry, x5=stub. */
probe_chain:
    dsb sy
    ic iallu
    dsb sy
    isb
    br x5

/* ARMv8 set/way clean+invalidate, as used by the existing loader/start.S.
 * MT6789 Cortex-A55/A76 use the legacy CCSIDR field layout.
 */
probe_clean_all:
    mrs x12, csselr_el1
    mrs x0, clidr_el1
    and w3, w0, #0x07000000
    lsr w3, w3, #23
    cbz w3, 5f
    mov w10, #0
1:  add w2, w10, w10, lsr #1
    lsr w1, w0, w2
    and w1, w1, #7
    cmp w1, #2
    b.lt 4f
    msr csselr_el1, x10
    isb
    mrs x1, ccsidr_el1
    and w2, w1, #7
    add w2, w2, #4
    ubfx w4, w1, #3, #10
    clz w5, w4
    ubfx w7, w1, #13, #15
2:  mov w9, w4
3:  lsl w6, w9, w5
    orr w11, w10, w6
    lsl w6, w7, w2
    orr w11, w11, w6
    dc cisw, x11
    subs w9, w9, #1
    b.ge 3b
    subs w7, w7, #1
    b.ge 2b
4:  add w10, w10, #2
    cmp w3, w10
    b.gt 1b
5:  msr csselr_el1, x12
    dsb sy
    isb
    ret

.macro vector
    .balign 0x80
    b probe_fault
.endm
.balign 0x800
probe_vectors:
    .rept 16
    vector
    .endr
probe_fault:
    mov x0, #0
    mov x1, #0
    mov x2, #1
    mrs x3, esr_el1
    mrs x4, elr_el1
    mrs x5, far_el1
    b probe_return
