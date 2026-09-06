# dogs

A small aarch64 kernel built around the device-model design in
[`design/dogs1.md`](design/dogs1.md): device topology is resolved at build time
from a board DTB plus a system manifest, and the kernel consumes a static
descriptor table — no runtime DT parsing, no runtime device allocation.

## Repository layout

```
poppy/                    build tool
bin/poppy                 wrapper to run poppy from anywhere on PATH
.poppy/                   workspace marker (`poppy` discovers this dir)
src/kenr/                 kernel layer
src/lib/                  kernel-space libraries (dogkprint, …)
src/drivers/              driver layer (PL011, …) + *.driver.toml manifests
src/arch/<arch>/          arch bootstrap (start.S, linker.ld)
example_configs/          example system manifests
boards/<board>/           per-board directory; DTB + U-Boot
design/                   design docs
```

Sources are compiled with `-I src`, so every include is layer-qualified:
`#include "kenr/device.h"`, `#include "drivers/pl011.h"`, etc.

## Prerequisites

- `python3` >= 3.11 (for `tomllib`)
- `aarch64-linux-gnu-gcc`, `aarch64-linux-gnu-ld`, `aarch64-linux-gnu-objcopy`
- `dtc` (device-tree compiler)
- `qemu-system-aarch64` (for producing the virt board DTB the first time)

On Debian/Ubuntu:

```
sudo apt install gcc-aarch64-linux-gnu device-tree-compiler qemu-system-arm
```

Override the cross-compiler prefix with `CROSS=`.

## Put `poppy` on PATH

Add the wrapper once:

```
export PATH="$PWD/bin:$PATH"
```

(Add that line to `~/.bashrc` to make it permanent.) From then on you can run
`poppy …` from anywhere; it finds the workspace by walking up from cwd for a
`.poppy/` marker directory. `POPPY_TOPDIR` overrides.

The workspace marker is already checked into this repo, so a fresh clone is
ready to use.

## One-time: get the board DTB

The board directory needs a `.dtb`. For QEMU virt, dump one from qemu:

```
qemu-system-aarch64 -M virt -cpu cortex-a53 -nographic \
    -machine dumpdtb=boards/virt/virt.dtb
```

`poppy resolve` will look for `boards/<name>/<name>.dtb`.

## Build a hello-world kernel

First time — name the board and config:

```
poppy e2e -b virt -c hello_world_kern
```

Poppy remembers those (in `.poppy/state.json`), so the next call is just:

```
poppy e2e
```

Output: `build/kernel.bin` — a raw aarch64 image with a Linux arm64 image
header, loaded by U-Boot via `booti`.

## Poppy subcommands

Poppy has three commands.

### `poppy resolve`

Reads the system config and the board DTB, matches each declared component to
a device tree node, extracts its resource facts, and emits a `const`
descriptor table into a C header.

```
poppy resolve \
    --config example_configs/hello_world_kern.toml \
    --board  boards/virt \
    --out    build/gen/device_descriptors.h
```

If a required component finds no matching node, the resolver exits nonzero
with a message naming the component — the build fails fast, and the kernel is
never produced with an inconsistent topology.

### `poppy mkimage`

Cross-compiles `src/kern` plus the generated header into a kernel image. It
compiles every `*.c` and `*.S` in the src dir, links against `linker.ld`
inside that dir, and objcopies to a flat binary.

```
poppy mkimage \
    --src        src \
    --header     build/gen/device_descriptors.h \
    --build-dir  build \
    --out        build/kernel.bin
```

`--src` is a *root* — mkimage walks recursively for `*.c`, `*.S`, and a
single `linker.ld`.

The header basename must be `device_descriptors.h` (the kernel source
`#include`s that name).

### `poppy e2e`

Runs `resolve` then `mkimage`, using the workspace defaults for src, build
dir, and output. Accepts `-b`/`-c` as either short names (`virt`,
`hello_world_kern`) or literal paths. Caches the last-used pair in
`.poppy/state.json`, so subsequent `poppy e2e` with no args reuses them.

```
poppy e2e -b virt -c hello_world_kern
poppy e2e                                # reuses cached -b/-c
```

## Anatomy of the hello-world config

[`example_configs/hello_world_kern.toml`](example_configs/hello_world_kern.toml):

```toml
name = "hello world kern"

[[component]]
name    = "console"
class   = "arm,pl011"
owner   = "kernel"
role    = "kernel-console"
select  = "stdout-path"
```

One component. `class` says "any node whose `compatible` contains
`arm,pl011`". `select = "stdout-path"` picks the specific instance named by
`/chosen/stdout-path` — for QEMU virt, `/pl011@9000000`. `owner = "kernel"`
and `role = "kernel-console"` are recorded in the descriptor and read by the
runtime at instantiation.

The generated header (`build/gen/device_descriptors.h`) contains a single
`device_instance_t` with base, size, and clock-frequency filled in from the
DTB. `src/kenr/instantiate.c` walks that table calling each descriptor's
`probe` pointer directly — bound at build time by poppy against a
`*.driver.toml` manifest under `src/drivers/`. `src/drivers/pl011.c`'s
`pl011_probe` runs; because the descriptor's role is `ROLE_KERNEL_CONSOLE`,
probe hands `pl011_putc` to `dogkprint_bind_writer`. `src/kenr/dogmain.c`
then calls `dogkprint("…")` (printf-shaped) with no direct reference to any
driver symbol.

## Adding a new board

1. Create `boards/<name>/`.
2. Put `<name>.dtb` inside it (or any `*.dtb`; poppy prefers `<name>.dtb`).
3. Use `-b <name>` (or the full path) with `poppy resolve` / `poppy e2e`.

The kernel is board-agnostic: swapping boards means swapping the DTB, not
editing drivers.

## Running the built image

The kernel boots from U-Boot. `boards/virt/u-boot.bin` is a prebuilt U-Boot
configured to auto-run

```
booti 0x40200000 - $fdtcontroladdr
```

with `CONFIG_BOOTDELAY=0` — no key press, no menu. QEMU preloads the kernel
into memory at `0x40200000` via `-device loader`:

```
qemu-system-aarch64 \
    -machine virt -cpu cortex-a57 -m 128M -nographic \
    -bios boards/virt/u-boot.bin \
    -device loader,file=build/kernel.bin,addr=0x40200000
```

Expected output:

```
U-Boot 2025.01-dirty (…)
DRAM:  128 MiB
…
Hit any key to stop autoboot:  0
Moving Image from 0x40200000 to 0x40000000, end=0x…
Starting kernel …

=== dogs milestone 1 — kernel console via descriptor ===
current EL: 1
dtb pointer (unused at runtime): 0x…

i like dogs
```

Quit qemu with `Ctrl-A x`.

### How `boards/virt/u-boot.bin` was built

From the u-boot source tree at `../qemu/u-boot/`:

```
make CROSS_COMPILE=aarch64-linux-gnu- qemu_arm64_defconfig
# then set:
#   CONFIG_BOOTCOMMAND="booti 0x40200000 - $fdtcontroladdr"
#   CONFIG_BOOTDELAY=0
make CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
make CROSS_COMPILE=aarch64-linux-gnu- -j$(nproc) u-boot.bin
cp u-boot.bin ../../dogs/boards/virt/u-boot.bin
```

Rebuild if you need a different bootcmd or auto-boot address.
