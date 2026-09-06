#ifndef DOGS_DEVICE_H
#define DOGS_DEVICE_H

#include <stdint.h>
#include <stddef.h>

/* §8: resource layer (kernel-retained, driver-agnostic — the future
 * "capability" that will be granted to a driver task).
 */
typedef struct {
    uintptr_t base;
    size_t    size;
    /* interrupt(s), register stride: added when interrupt-driven. */
} device_resource_t;

/* Ownership — today only the kernel exists. */
typedef enum {
    OWNER_KERNEL = 0,
} device_owner_t;

/* Role — distinguishes kernel-console from user-console per §9. */
typedef enum {
    ROLE_KERNEL_CONSOLE = 0,
    ROLE_USER_CONSOLE   = 1,
} device_role_t;

/* §8: driver/device layer.
 *
 * Driver binding is resolved at *build time* by poppy: the descriptor
 * carries a direct probe function pointer, not a compatible string to be
 * looked up at boot. `compatible` is retained as an informational label
 * (useful for panic/debug output); it is not consulted by the runtime.
 */
typedef struct device_instance device_instance_t;
typedef int (*device_probe_fn)(const device_instance_t *);

struct device_instance {
    const char       *name;         /* config-declared component name */
    const char       *compatible;   /* label; not used at runtime */
    device_probe_fn   probe;        /* bound at build time */
    device_owner_t    owner;
    device_role_t     role;
    device_resource_t res;
    uint32_t          clock_hz;
};

#endif
