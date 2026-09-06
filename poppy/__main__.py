"""Poppy — build tool for dogs.

Subcommands:
  resolve   Resolve config + board DTB into a static descriptor header.
  mkimage   Compile kernel sources + descriptor header into a kernel image.
  e2e       Resolve then mkimage.

`e2e` accepts short names for board and config (`-b virt`, `-c hello_world_kern`),
resolved against the workspace's `boards/` and `example_configs/`. Literal
paths also work. `-b`/`-c` are cached in `.poppy/state.json` so a subsequent
`poppy e2e` with no args reuses them.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import resolve as resolve_mod
from . import mkimage as mkimage_mod
from . import workspace as ws


def _die(msg: str) -> "None":
    print(f"poppy: error: {msg}", file=sys.stderr)
    sys.exit(1)


def _cached(state: dict, key: str, arg: str | None, flag: str) -> str:
    if arg is not None:
        return arg
    v = state.get(key)
    if v is None:
        _die(f"no {key} specified and none cached in .poppy/state.json — pass {flag}")
    return v


# --- subcommand handlers -----------------------------------------------------

def cmd_resolve(args, topdir: Path):
    resolve_mod.run(config=args.config, board=args.board,
                    drivers=args.drivers, out=args.out)


def cmd_mkimage(args, topdir: Path):
    mkimage_mod.run(src=args.src, header=args.header,
                    build_dir=args.build_dir, out=args.out)


def cmd_e2e(args, topdir: Path):
    state = ws.load_state(topdir)
    board_arg  = _cached(state, "board",  args.board,  "-b")
    config_arg = _cached(state, "config", args.config, "-c")

    board_dir  = ws.resolve_board(board_arg, topdir)
    config_pth = ws.resolve_config(config_arg, topdir)

    build_dir = topdir / "build"
    header    = build_dir / "gen" / "device_descriptors.h"
    out       = build_dir / "kernel.bin"
    src       = topdir / "src"
    drivers   = src / "drivers"

    resolve_mod.run(config=config_pth, board=board_dir, drivers=drivers, out=header)
    mkimage_mod.run(src=src, header=header, build_dir=build_dir, out=out)

    ws.save_state(topdir, {**state, "board": board_arg, "config": config_arg})


# --- CLI ---------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="poppy", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    p = sub.add_parser("resolve",
        help="Resolve config + board DTB + driver manifests into a descriptor header.")
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--board",  required=True, type=Path)
    p.add_argument("--drivers", required=True, type=Path,
        help="drivers dir; scanned for *.driver.toml manifests")
    p.add_argument("--out",    required=True, type=Path)
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("mkimage",
        help="Compile kernel sources + descriptor header into a kernel image.")
    p.add_argument("--src",       required=True, type=Path)
    p.add_argument("--header",    required=True, type=Path)
    p.add_argument("--build-dir", required=True, type=Path)
    p.add_argument("--out",       required=True, type=Path)
    p.set_defaults(func=cmd_mkimage)

    p = sub.add_parser("e2e",
        help="Resolve then mkimage. Caches -b/-c for subsequent runs.")
    p.add_argument("-b", "--board",  help="board name (dir under boards/) or path")
    p.add_argument("-c", "--config", help="config name (stem under example_configs/) or path")
    p.set_defaults(func=cmd_e2e)

    return ap


def main():
    ap = _build_parser()
    args = ap.parse_args()
    topdir = ws.find_topdir()
    args.func(args, topdir)


if __name__ == "__main__":
    main()
