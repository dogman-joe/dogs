"""`poppy resolve` — DTB + config → static device descriptor header.

Public entry point: `run(config, board, out)`.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

from .dts import (
    Node,
    parse_dts,
    prop_cells,
    prop_strings,
    prop_string,
    reg_base_size,
    find_by_phandle,
)


class ResolveError(RuntimeError):
    pass


def _die(msg: str) -> "None":
    print(f"poppy: error: {msg}", file=sys.stderr)
    sys.exit(1)


# --- board dir ---------------------------------------------------------------

def _find_dtb(board_dir: Path) -> Path:
    """Look for <board>.dtb, then any *.dtb in the board dir."""
    candidate = board_dir / f"{board_dir.name}.dtb"
    if candidate.exists():
        return candidate
    hits = sorted(board_dir.glob("*.dtb"))
    if not hits:
        _die(
            f"no .dtb in {board_dir}. "
            f"For qemu virt, dump one with:\n"
            f"  qemu-system-aarch64 -M virt -cpu cortex-a53 -nographic "
            f"-machine dumpdtb={board_dir}/virt.dtb"
        )
    return hits[0]


def _dtb_to_dts(dtb_path: Path) -> str:
    try:
        out = subprocess.run(
            ["dtc", "-I", "dtb", "-O", "dts", str(dtb_path)],
            check=True, capture_output=True, text=True,
        )
    except FileNotFoundError:
        _die("`dtc` not found on PATH (install device-tree-compiler)")
    except subprocess.CalledProcessError as e:
        _die(f"dtc failed on {dtb_path}: {e.stderr.strip()}")
    return out.stdout


# --- config ------------------------------------------------------------------

def _load_config(path: Path) -> tuple[str, list[dict]]:
    with open(path, "rb") as f:
        data = tomllib.load(f)
    comps = data.get("component") or []
    if not comps:
        _die(f"{path}: no [[component]] entries")
    return data.get("name", path.stem), comps


# --- matching ----------------------------------------------------------------

def _match_by_class(root: Node, class_id: str) -> list[Node]:
    return [
        n for n in root.walk()
        if class_id in (prop_strings(n, "compatible") or [])
    ]


def _select(root: Node, comp: dict) -> Node:
    class_id = comp["class"]
    rule = comp.get("select", "stdout-path")
    candidates = _match_by_class(root, class_id)
    if not candidates:
        raise ResolveError(
            f"component {comp['name']!r} requires class {class_id!r}, "
            f"but no node in the DTB has that compatible string"
        )
    if rule == "stdout-path":
        chosen = root.find("/chosen")
        sp = prop_string(chosen, "stdout-path") if chosen else None
        if not sp:
            raise ResolveError(
                f"component {comp['name']!r} selects via stdout-path, "
                f"but /chosen/stdout-path is missing"
            )
        target = sp.split(":", 1)[0]
        if not target.startswith("/"):
            aliases = root.find("/aliases")
            if aliases is None or target not in aliases.props:
                raise ResolveError(f"stdout-path alias {target!r} not resolvable")
            target = prop_string(aliases, target) or ""
        node = root.find(target)
        if node is None:
            raise ResolveError(f"stdout-path {sp!r} points at nonexistent node")
        if node not in candidates:
            raise ResolveError(
                f"stdout-path node {node.path!r} is not compatible with class "
                f"{class_id!r} required by component {comp['name']!r}"
            )
        return node
    raise ResolveError(f"unknown select rule {rule!r}")


def _resolve_clock_hz(root: Node, node: Node) -> int:
    cells = prop_cells(node, "clocks")
    if not cells:
        direct = prop_cells(node, "clock-frequency")
        if direct:
            return direct[0]
        raise ResolveError(f"node {node.path} has no clocks and no clock-frequency")
    phandle = cells[0]
    clk = find_by_phandle(root, phandle)
    if clk is None:
        raise ResolveError(f"clocks phandle 0x{phandle:x} on {node.path} unresolved")
    freq = prop_cells(clk, "clock-frequency")
    if not freq:
        raise ResolveError(
            f"clock provider {clk.path} has no clock-frequency "
            f"(clock trees beyond fixed-clock aren't supported yet)"
        )
    return freq[0]


# --- driver manifest scanning ------------------------------------------------

def _scan_drivers(drivers_dir: Path) -> dict[str, tuple[str, Path]]:
    """Walk drivers_dir for *.driver.toml. Return compatible -> (probe_sym, path)."""
    if not drivers_dir.is_dir():
        _die(f"--drivers {drivers_dir} is not a directory")
    mapping: dict[str, tuple[str, Path]] = {}
    for m_path in sorted(drivers_dir.rglob("*.driver.toml")):
        m = tomllib.load(open(m_path, "rb"))
        compats = m.get("compatible")
        probe = m.get("probe")
        if not isinstance(compats, list) or not compats:
            _die(f"{m_path}: 'compatible' must be a non-empty list of strings")
        if not isinstance(probe, str) or not probe:
            _die(f"{m_path}: 'probe' must be a non-empty string")
        for c in compats:
            if c in mapping:
                _die(f"compatible {c!r} claimed by both {mapping[c][1]} and {m_path}")
            mapping[c] = (probe, m_path)
    return mapping


# --- descriptor emission -----------------------------------------------------

_HEADER_TMPL = """\
/* GENERATED by poppy — DO NOT EDIT.
 * System: {sys_name}
 * Source: {dtb_path} + {cfg_path}
 */
#ifndef GEN_DEVICE_DESCRIPTORS_H
#define GEN_DEVICE_DESCRIPTORS_H

#include "kenr/device.h"

/* Driver probes — bound at build time from *.driver.toml manifests. */
{externs}
static const device_instance_t device_instances[] = {{
{entries}}};

static const unsigned int device_instances_count =
    sizeof(device_instances) / sizeof(device_instances[0]);

#endif /* GEN_DEVICE_DESCRIPTORS_H */
"""

_ENTRY_TMPL = """\
    {{
        .name       = "{name}",
        .compatible = "{compatible}",
        .probe      = {probe},
        .owner      = OWNER_{owner_upper},
        .role       = ROLE_{role_upper},
        .res = {{
            .base = 0x{base:016x}UL,
            .size = 0x{size:x}UL,
        }},
        .clock_hz   = {clock_hz}U,
    }},
"""

_EXTERN_TMPL = "extern int {probe}(const device_instance_t *);\n"


def _c_enum(s: str) -> str:
    return s.replace("-", "_").upper()


def _emit_header(sys_name: str, instances: list[dict], dtb_path: Path, cfg_path: Path) -> str:
    seen: set[str] = set()
    externs = ""
    for inst in instances:
        p = inst["probe"]
        if p not in seen:
            externs += _EXTERN_TMPL.format(probe=p)
            seen.add(p)
    entries = "".join(
        _ENTRY_TMPL.format(
            name=inst["name"],
            compatible=inst["compatible"],
            probe=inst["probe"],
            owner_upper=_c_enum(inst["owner"]),
            role_upper=_c_enum(inst["role"]),
            base=inst["base"],
            size=inst["size"],
            clock_hz=inst["clock_hz"],
        )
        for inst in instances
    )
    return _HEADER_TMPL.format(
        sys_name=sys_name, externs=externs, entries=entries,
        dtb_path=dtb_path, cfg_path=cfg_path,
    )


# --- public entry point ------------------------------------------------------

def run(config: Path, board: Path, drivers: Path, out: Path) -> None:
    config, board, drivers, out = Path(config), Path(board), Path(drivers), Path(out)

    if not board.is_dir():
        _die(f"--board {board} is not a directory")
    if not config.is_file():
        _die(f"--config {config} not found")

    dtb_path = _find_dtb(board)
    dts_text = _dtb_to_dts(dtb_path)
    root = parse_dts(dts_text)

    driver_map = _scan_drivers(drivers)
    print(f"poppy: found {len(driver_map)} driver claim(s) in {drivers}", file=sys.stderr)

    sys_name, comps = _load_config(config)
    print(f"poppy: resolving system {sys_name!r} against {dtb_path}", file=sys.stderr)

    instances = []
    for comp in comps:
        try:
            node = _select(root, comp)
            base, size = reg_base_size(node)
            clock_hz = _resolve_clock_hz(root, node)
        except ResolveError as e:
            _die(str(e))

        klass = comp["class"]
        if klass not in driver_map:
            _die(
                f"component {comp['name']!r} requires class {klass!r}, "
                f"but no driver in {drivers}/**/*.driver.toml claims it. "
                f"Add a driver manifest that lists {klass!r} in `compatible`."
            )
        probe_sym, drv_path = driver_map[klass]

        instances.append({
            "name":       comp["name"],
            "compatible": klass,
            "probe":      probe_sym,
            "owner":      comp["owner"],
            "role":       comp["role"],
            "base":       base,
            "size":       size,
            "clock_hz":   clock_hz,
        })
        print(
            f"poppy: {comp['name']:>12s}  {klass:<20s}  @ {node.path}  "
            f"base=0x{base:x} size=0x{size:x} clk={clock_hz}  "
            f"probe={probe_sym} (from {drv_path.name})",
            file=sys.stderr,
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_emit_header(sys_name, instances, dtb_path, config))
    print(f"poppy: wrote {out} ({len(instances)} instance(s))", file=sys.stderr)
