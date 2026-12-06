/* Stackless, headless ARM64 entry test. No peripheral MMIO or external scratch.
 * The packer appends entry_probe_chain.bin after the stock kernel and records
 * its offset at 0x30. The log address comes from the measured board's ramoops
 * console. This is a diagnostic, not an XNU loader.
 */
.section .text
.global _start
_start:
    b entry
    .word 0
    .quad TEXT_OFFSET
    .quad 0                  /* packer supplies covering image_size */
    .quad 0x0a
    .quad 0
    .quad 0                  /* packer supplies stock Image file length */
    .quad 0                  /* packer supplies appended chain stub offset */
    .ascii "ARM\x64"
    .word 0
entry:
    msr daifset, #0xf
    mov x19, x0
    adr x20, _start
    mrs x9, CurrentEL
    cmp x9, #4
    b.eq el1
    cmp x9, #8
    b.ne invalid_state
    mrs x10, sctlr_el2
    b state_check
el1:
    mrs x10, sctlr_el1
state_check:
    /* Linux requires MMU and data cache off on entry. Do not write if violated. */
    tbnz x10, #0, invalid_state
    tbnz x10, #2, invalid_state
    /* Check the actual firmware DTB before relocating anything. */
    tst x19, #7
    b.ne invalid_state
    ldr w26, [x19]
    movz w27, #0x0dd0
    movk w27, #0xedfe, lsl #16
    cmp w26, w27
    b.ne invalid_state
    ldr w26, [x19, #4]
    rev w26, w26
    cmp w26, #40
    b.lo invalid_state
    cmp w26, #0x200, lsl #12
    b.hi invalid_state
    ldr x27, [x20, #0x10]
    add x27, x20, x27
    cmp x19, x27
    b.hs dtb_safe
    add x26, x19, x26
    cmp x26, x20
    b.hi invalid_state
dtb_safe:
    ldr x21, =PROBE_CONSOLE
    adr x22, message
    add x23, x21, #12
    mov w24, #0
copy_message:
    ldrb w25, [x22], #1
    cbz w25, log_header
    strb w25, [x23], #1
    add w24, w24, #1
    b copy_message
log_header:
    str w24, [x21, #4]
    str w24, [x21, #8]
    movz w25, #0x4244
    movk w25, #0x4347, lsl #16
    str w25, [x21]           /* Linux persistent_ram signature, ECC disabled */
    dsb sy
    mov x0, x19              /* retain the firmware's original DTB */
    mov x1, x20              /* Android destination */
    add x2, x20, #0x40, lsl #12
    ldr x3, [x20, #0x28]     /* source is padded to 16 bytes before stub */
    add x3, x3, #7
    and x3, x3, #0xfffffffffffffff8
    mov x4, x20              /* Android entry */
    ldr x5, [x20, #0x30]
    add x5, x20, x5          /* stub is after source Image, never overwritten */
    br x5
invalid_state:
    wfe
    b invalid_state
.balign 8
message:
    .asciz "HAKIOS entry-probe v1: ARM64 entry reached; chaining stock Android\n"
.ltorg
