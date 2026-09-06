#include "kenr/dognit.h"
#include "lib/dogkprint.h"

void dogmain(unsigned long dtb, unsigned long el) {
    if (dognit_all() != 0) {
        /* Console might not be bound; halt silently. */
        for (;;) __asm__ volatile("wfe");
    }

    dogkprint("\ni like dogs\n");
}
