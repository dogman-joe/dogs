#include "lib/dogkprint.h"

static dogkprint_putc_fn g_putc;

void dogkprint_bind_writer(dogkprint_putc_fn putc) {
    g_putc = putc;
}

/* Translate \n → \r\n so terminals in raw mode still render newlines. */
static void out(char c) {
    if (!g_putc) return;
    if (c == '\n') g_putc('\r');
    g_putc(c);
}

static void out_str(const char *s) {
    if (!s) s = "(null)";
    while (*s) out(*s++);
}

static void out_uint(unsigned long v, unsigned base, int upper) {
    char buf[24];                     /* enough for 64-bit in binary hypothetically */
    int i = 0;
    if (v == 0) {
        buf[i++] = '0';
    } else {
        while (v) {
            unsigned d = (unsigned)(v % base);
            buf[i++] = d < 10 ? (char)('0' + d)
                              : (char)((upper ? 'A' : 'a') + (d - 10));
            v /= base;
        }
    }
    while (i--) out(buf[i]);
}

static void out_int(long v) {
    unsigned long uv;
    if (v < 0) { out('-'); uv = (unsigned long)(-v); }
    else       {           uv = (unsigned long)v;    }
    out_uint(uv, 10, 0);
}

static void out_ptr(void *p) {
    unsigned long v = (unsigned long)p;
    out('0'); out('x');
    for (int shift = 60; shift >= 0; shift -= 4) {
        unsigned d = (unsigned)((v >> shift) & 0xf);
        out(d < 10 ? (char)('0' + d) : (char)('a' + (d - 10)));
    }
}

void dogkvprint(const char *fmt, va_list ap) {
    while (*fmt) {
        if (*fmt != '%') { out(*fmt++); continue; }
        fmt++;
        int is_long = 0;
        if (*fmt == 'l') { is_long = 1; fmt++; }
        switch (*fmt) {
            case 's': out_str(va_arg(ap, const char *));                     break;
            case 'c': out((char)va_arg(ap, int));                            break;
            case 'd':
                out_int(is_long ? va_arg(ap, long) : (long)va_arg(ap, int));
                break;
            case 'u':
                out_uint(is_long ? va_arg(ap, unsigned long)
                                 : (unsigned long)va_arg(ap, unsigned int),
                         10, 0);
                break;
            case 'x':
                out_uint(is_long ? va_arg(ap, unsigned long)
                                 : (unsigned long)va_arg(ap, unsigned int),
                         16, 0);
                break;
            case 'X':
                out_uint(is_long ? va_arg(ap, unsigned long)
                                 : (unsigned long)va_arg(ap, unsigned int),
                         16, 1);
                break;
            case 'p': out_ptr(va_arg(ap, void *));                           break;
            case '%': out('%');                                              break;
            /* Unknown specifier: echo it verbatim so bugs are visible. */
            default:  out('%'); if (is_long) out('l'); out(*fmt);            break;
        }
        if (*fmt) fmt++;
    }
}

void dogkprint(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    dogkvprint(fmt, ap);
    va_end(ap);
}
