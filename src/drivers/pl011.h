#ifndef DOGS_PL011_H
#define DOGS_PL011_H

#include "kenr/device.h"

/* Bind a PL011 instance from its descriptor. Stores private state internally.
 * Milestone 1 is polled, so no IRQ wiring.
 */
int  pl011_probe(const device_instance_t *inst);
void pl011_putc(char c);
void pl011_puts(const char *s);

#endif
