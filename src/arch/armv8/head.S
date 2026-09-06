/* Boot shim: arm64 Linux image header, then a small trampoline that sets up
 * SP, zeroes BSS, and calls dogmain(dtb, el).
 */

.section ".text.boot"
.global _start

_start:
    b       _entry              // code0
    .long   0                   // code1
    .quad   0                   // text_offset
    .quad   _image_size         // image_size
    .quad   0                   // flags
    .quad   0                   // res2
    .quad   0                   // res3
    .quad   0                   // res4
    .ascii  "ARM\x64"           // magic
    .long   0                   // res5

_entry:
    mov     x19, x0             // save DTB pointer

    mrs     x20, CurrentEL
    lsr     x20, x20, #2        // x20 = EL number

    adrp    x0, _stack_top
    add     x0, x0, :lo12:_stack_top
    mov     sp, x0

    adrp    x1, _bss_start
    add     x1, x1, :lo12:_bss_start
    adrp    x2, _bss_end
    add     x2, x2, :lo12:_bss_end
1:  cmp     x1, x2
    b.hs    2f
    str     xzr, [x1], #8
    b       1b
2:
    mov     x0, x19
    mov     x1, x20
    bl      dogmain

halt:
    wfe
    b       halt
