/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Link script for the Cortex-M7 loop build (foc_loop.cpp): the same
 * sections as Klipper's src/generic/armcm_link.lds.S, at addresses only
 * the emulator (count_cycles.py) uses. It refuses static constructors:
 * Klipper's start-up doesn't run .init_array
 * (docs/creator5/simplefoc.md, "Static constructors"). */
OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(foc_m7_init)

MEMORY
{
  rom (rx) : ORIGIN = 0x08000000, LENGTH = 1M
  ram (rwx) : ORIGIN = 0x20000000, LENGTH = 256K
}

SECTIONS
{
    .text : {
        *(.text .text.*)
        *(.rodata .rodata*)
    } > rom

    .init_array : {
        KEEP(*(.init_array .init_array.* .ctors .ctors.*))
    } > rom

    . = ALIGN(4);
    _data_flash = .;

    .data : AT (_data_flash)
    {
        . = ALIGN(4);
        *(.data .data.*);
        . = ALIGN(4);
    } > ram

    .bss (NOLOAD) :
    {
        . = ALIGN(4);
        *(.bss .bss.*)
        *(COMMON)
        . = ALIGN(4);
    } > ram

    /DISCARD/ : {
        *(.init)
        *(.fini)
        *(.ARM.extab)
        *(.ARM.exidx)
    }
}

ASSERT(SIZEOF(.init_array) == 0, "static constructors: Klipper's start-up does not run .init_array")
