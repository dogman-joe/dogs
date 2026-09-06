"""`poppy mkimage` — compile kernel sources + descriptor header into kernel.bin.

Public entry point: `run(src, header, build_dir, out)`.

No dependency tracking: this always rebuilds everything. The kernel is small and
the win from correctness (nothing stale after a resolve) is worth more than the
few extra seconds of compile time.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


CROSS_DEFAULT = "aarch64-linux-gnu-"

CFLAGS = [
    "-ffreestanding", "-nostdlib", "-mgeneral-regs-only",
    "-Wall", "-Wextra", "-O2",
]


def _die(msg: str) -> "None":
    print(f"poppy: error: {msg}", file=sys.stderr)
    sys.exit(1)


def _tools() -> tuple[str, str, str]:
    cross = os.environ.get("CROSS", CROSS_DEFAULT)
    return cross + "gcc", cross + "ld", cross + "objcopy"


def _run(argv: list[str]) -> None:
    print("poppy: $ " + " ".join(argv), file=sys.stderr)
    try:
        subprocess.run(argv, check=True)
    except FileNotFoundError:
        _die(f"tool not found: {argv[0]}  (set $CROSS or install cross-toolchain)")
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)


def _sources(src: Path) -> tuple[list[Path], list[Path]]:
    """Walk `src` recursively for .c and .S files (kenr/, plat/, arch/…)."""
    c_srcs = sorted(src.rglob("*.c"))
    s_srcs = sorted(src.rglob("*.S"))
    if not c_srcs and not s_srcs:
        _die(f"no .c or .S sources under {src}")
    return c_srcs, s_srcs


def _find_linker_script(src: Path) -> Path:
    hits = sorted(src.rglob("linker.ld"))
    if not hits:
        _die(f"no linker.ld found under {src}")
    if len(hits) > 1:
        _die(f"multiple linker.ld under {src}: {[str(h) for h in hits]}")
    return hits[0]


def run(src: Path, header: Path, build_dir: Path, out: Path) -> None:
    src, header, build_dir, out = Path(src), Path(header), Path(build_dir), Path(out)

    if not src.is_dir():
        _die(f"--src {src} is not a directory")
    if not header.is_file():
        _die(f"--header {header} not found; run `poppy resolve` first")
    if header.name != "device_descriptors.h":
        # The kernel source #include's this exact basename. Enforce it so
        # -I <header.parent> resolves. Custom --out paths on `poppy resolve`
        # can still change the directory, just not the filename.
        _die(f"--header basename must be 'device_descriptors.h' (got {header.name!r})")

    cc, ld, objcopy = _tools()
    linker_script = _find_linker_script(src)

    build_dir.mkdir(parents=True, exist_ok=True)

    # -I paths: the src root, so headers include as `"kenr/foo.h"` etc, and the
    # dir holding the generated header, so it's found by basename alone.
    incs = ["-I", str(src), "-I", str(header.parent)]

    c_srcs, s_srcs = _sources(src)
    objs: list[Path] = []

    def obj_for(source: Path) -> Path:
        # Encode the source's relative path in the .o name so files with the
        # same basename in different subdirs don't collide.
        rel = source.relative_to(src)
        return build_dir / (str(rel.with_suffix(".o")).replace("/", "__"))

    for s in s_srcs:
        obj = obj_for(s)
        _run([cc, *CFLAGS, *incs, "-c", str(s), "-o", str(obj)])
        objs.append(obj)

    for c in c_srcs:
        obj = obj_for(c)
        _run([cc, *CFLAGS, *incs, "-c", str(c), "-o", str(obj)])
        objs.append(obj)

    elf = build_dir / (out.stem + ".elf")
    _run([ld, "-T", str(linker_script), *[str(o) for o in objs], "-o", str(elf)])
    _run([objcopy, "-O", "binary", str(elf), str(out)])

    print(f"poppy: wrote {out}", file=sys.stderr)
