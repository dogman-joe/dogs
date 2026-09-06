ENTRY(_start)

SECTIONS
{
    . = 0;

    .text   : { KEEP(*(.text.boot)) *(.text*) }
    .rodata : { *(.rodata*) }
    .data   : { *(.data*) }

    . = ALIGN(8);
    _bss_start = .;
    .bss : { *(.bss*) *(COMMON) }
    _bss_end = .;

    . = ALIGN(16);
    . = . + 0x4000;              /* 16 KiB stack */
    _stack_top = .;

    _image_size = . ;
}
