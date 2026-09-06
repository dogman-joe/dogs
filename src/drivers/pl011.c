#include "drivers/pl011.h"
#include "lib/dogkprint.h"

#define UARTDR      0x00
#define UARTFR      0x18
#define UARTFR_TXFF (1u << 5)

/* Milestone 1: a single PL011 in the kernel-console role, so the driver
 * keeps its bound instance in a file-local static. Later this becomes
 * per-instance state indexed by owner/role.
 */
static volatile uint8_t *g_base;

static inline uint32_t rd(uint32_t off) {
    return *(volatile uint32_t *)(g_base + off);
}
static inline void wr(uint32_t off, uint32_t v) {
    *(volatile uint32_t *)(g_base + off) = v;
}

int pl011_probe(const device_instance_t *inst) {
    if (!inst || !inst->res.base) return -1;
    g_base = (volatile uint8_t *)inst->res.base;
    /* QEMU virt hands us a PL011 already programmed by firmware; we skip
     * baud/line-control setup for now. clock_hz is carried in the descriptor
     * for when we do program the divisor.
     */
    (void)inst->clock_hz;

    /* If this instance was assigned the kernel-console role in the config,
     * hand the byte sink to dogkprint. Kenr never names pl011 directly. */
    if (inst->role == ROLE_KERNEL_CONSOLE) {
        dogkprint_bind_writer(pl011_putc);
    }
    return 0;
}

void pl011_putc(char c) {
    while (rd(UARTFR) & UARTFR_TXFF) { /* spin */ }
    wr(UARTDR, (uint32_t)(unsigned char)c);
}

void pl011_puts(const char *s) {
    while (*s) {
        if (*s == '\n') pl011_putc('\r');
        pl011_putc(*s++);
    }
}
