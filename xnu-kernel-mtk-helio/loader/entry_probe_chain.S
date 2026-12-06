/* Appended after the stock Image, inside the loaded image's declared extent.
 * Executes in place while copying the overlapping Image downward. The host
 * packer verifies length is positive/multiple-of-8 and all ranges are disjoint
 * from DTB, initrd and reserved-memory (apart from the intended ramoops log).
 */
.section .text
.global _start
_start:
1:  ldr x6, [x2], #8
    str x6, [x1], #8
    subs x3, x3, #8
    b.hi 1b
    dsb sy
    ic iallu
    dsb sy
    isb
    mov x1, xzr
    mov x2, xzr
    mov x3, xzr
    br x4
