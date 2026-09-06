"""Workspace discovery and named-board/config resolution.

Poppy operates on a "workspace" — a directory containing a `.poppy/` marker,
mirroring how `west` uses `.west/`. Discovery walks up from cwd; the env var
`POPPY_TOPDIR` overrides.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


MARKER = ".poppy"
STATE_FILE = "state.json"


def _die(msg: str) -> "None":
    print(f"poppy: error: {msg}", file=sys.stderr)
    sys.exit(1)


def find_topdir(start: Path | None = None) -> Path:
    """Locate the workspace root. Errors out if none is found."""
    env = os.environ.get("POPPY_TOPDIR")
    if env:
        p = Path(env).resolve()
        if not (p / MARKER).is_dir():
            _die(f"POPPY_TOPDIR={env}: no {MARKER}/ directory there")
        return p

    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / MARKER).is_dir():
            return candidate
    _die(
        f"no {MARKER}/ workspace marker found walking up from {cur}. "
        f"Run `poppy init` at the repo root, or set POPPY_TOPDIR."
    )


# --- named boards / configs --------------------------------------------------

def resolve_board(name_or_path: str, topdir: Path) -> Path:
    """Accept a board name (dir under <topdir>/boards/) or a literal path."""
    p = Path(name_or_path)
    if p.is_absolute() or "/" in name_or_path or p.exists():
        if not p.is_dir():
            _die(f"board {name_or_path!r} is not a directory")
        return p.resolve()
    p = topdir / "boards" / name_or_path
    if not p.is_dir():
        avail = ", ".join(sorted(b.name for b in (topdir / "boards").iterdir()
                                 if b.is_dir())) or "(none)"
        _die(f"unknown board {name_or_path!r}. Available: {avail}")
    return p


def resolve_config(name_or_path: str, topdir: Path) -> Path:
    """Accept a config name (stem under example_configs/) or a literal path."""
    p = Path(name_or_path)
    if p.is_absolute() or "/" in name_or_path or p.exists():
        if not p.is_file():
            _die(f"config {name_or_path!r} not found")
        return p.resolve()
    stem = name_or_path.removesuffix(".toml")
    p = topdir / "example_configs" / f"{stem}.toml"
    if not p.is_file():
        avail = ", ".join(sorted(c.stem for c in (topdir / "example_configs").glob("*.toml"))) \
            or "(none)"
        _die(f"unknown config {name_or_path!r}. Available: {avail}")
    return p


def list_boards(topdir: Path) -> list[Path]:
    d = topdir / "boards"
    return sorted([b for b in d.iterdir() if b.is_dir()]) if d.is_dir() else []


def list_configs(topdir: Path) -> list[Path]:
    d = topdir / "example_configs"
    return sorted(d.glob("*.toml")) if d.is_dir() else []


# --- persistent state (last used board/config) -------------------------------

def _state_path(topdir: Path) -> Path:
    return topdir / MARKER / STATE_FILE


def load_state(topdir: Path) -> dict:
    p = _state_path(topdir)
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return {}


def save_state(topdir: Path, state: dict) -> None:
    p = _state_path(topdir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=2) + "\n")
