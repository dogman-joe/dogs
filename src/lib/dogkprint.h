#ifndef DOGS_DOGKPRINT_H
#define DOGS_DOGKPRINT_H

/* Basic kernel print — printf-shaped, byte-at-a-time through a writer bound
 * at instantiation.
 *
 * Conversions:  %s  %c  %d  %u  %x  %X  %p  %%
 * Length:       %l{d,u,x,X}  (long)
 *
 * No width/precision, no floating point.  If no writer is bound, output is
 * silently dropped (safe to call during early boot).
 */

#include <stdarg.h>

void dogkprint(const char *fmt, ...);
void dogkvprint(const char *fmt, va_list ap);

/* Bind the sink dogkprint writes each byte to.  A driver claiming the
 * kernel-console role (see device_role_t) calls this from its probe().
 */
typedef void (*dogkprint_putc_fn)(char);
void dogkprint_bind_writer(dogkprint_putc_fn putc);

#endif
