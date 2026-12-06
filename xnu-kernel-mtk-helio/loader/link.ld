ENTRY(_start)
/* Preserve existing boards unless they specify the offset from their stock Image. */
PROVIDE(TEXT_OFFSET = 0x80000);

SECTIONS
{
    . = KERNEL_LOAD;       /* --defsym: the board file's [loader] kernel_load */

    .text : {
        *(.text.boot)
        *(.text .text.*)
    }

    .rodata : {
        *(.rodata .rodata.*)
    }

    .data : {
        *(.data .data.*)
    }

    .bss (NOLOAD) : ALIGN(16) {
        __bss_start = .;
        *(.bss .bss.*)
        *(COMMON)
        . = ALIGN(16);
        __bss_end = .;
    }

    /* Not part of BSS: startup clears BSS after selecting the primary stack. */
    .stacks (NOLOAD) : ALIGN(16) {
        __main_stack_bottom = .;
        . += 0x8000;
        __main_stack_top = .;
        __fault_stack_bottom = .;
        . += 0x8000;
        __fault_stack_top = .;
        __watcher_stack_bottom = .;
        . += 0x8000;
        __watcher_stack_top = .;
    }

    . = ALIGN(16);
    __loader_end = .;
    ASSERT(__loader_end <= KERNEL_LOAD + 0x40000,
           "loader code, BSS and stacks overlap Android at CHAIN_OFFSET")
    ASSERT(KERNEL_LOAD >= TEXT_OFFSET && ((KERNEL_LOAD - TEXT_OFFSET) % 0x200000) == 0,
           "kernel_load minus text_offset must be 2 MiB aligned")
}
