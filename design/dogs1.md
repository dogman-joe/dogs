# Device Model & Build-Time Resolution — Design Doc

**Status:** Draft / planning
**Scope:** The build-time pipeline that turns a board's device tree plus a system configuration into a static set of device instance descriptors, and the runtime contract that consumes them. First milestone: a single kernel UART console.

---

## 1. Purpose

Define how the OS learns *what hardware exists*, *who is allowed to use it*, and *which driver owns it* — resolved at **build time**, emitted as **static descriptors**, and consumed at **system instantiation**. This is the mechanism that keeps the device topology as *data* rather than hardcoded code, while staying compatible with a static microkernel model (fixed, known-in-advance resource set; minimal driver knowledge in the kernel).

## 2. Goals / Non-goals

**Goals**
- Board portability: swapping boards means swapping a DTB, not editing drivers.
- Build-time resolution: the set of devices is fixed and known before the system runs. No runtime device-tree parser in the kernel, no runtime allocation of device objects.
- Fail fast: if the configuration requires a device the board does not provide, the **build** fails with a clear error — never a boot-time surprise.
- Least privilege by construction: only devices named by the configuration become accessible. Unclaimed hardware gets no descriptor.
- A clean seam between the *resource* layer (kernel-retained, capability-like) and the *driver/device* layer (which can later move to userspace).

**Non-goals (for now)**
- Hotplug, dynamic driver registration, runtime bus enumeration.
- Runtime device-tree parsing.
- Capability enforcement machinery (there are no tasks yet) — but the descriptor is shaped so it can hang there later.
- A full clock tree / power model.

## 3. Guiding principles (from prior design discussion)

- **Static:** device objects are statically allocated, compiled in. The topology is a `const` table in the image.
- **Microkernel-oriented:** the kernel holds as little driver knowledge as possible. The resource layer (base, size, IRQ) is the part that will one day become "the capability the kernel grants to a driver task." Keep PL011-specific knowledge out of it.
- **Topology is data:** build-time board table, build-time DT-generation, and (hypothetical) runtime parsing all differ only in *when/where descriptors are populated*. Everything downstream binds against the same descriptor shape.

## 4. Terminology

- **Board DTB** — flattened device tree describing the physical hardware. The authoritative source of per-instance facts (base address, clock, IRQ).
- **System config (manifest)** — declares the *shape* of the system: the actors that exist and the device functionality each requires. Policy, not hardware facts.
- **Component / driver component** — a unit in the config that requires a device of some class (e.g. "a PL011 console").
- **Actor** — an entity in the system that owns resources (today: the kernel itself; later: userspace servers/tasks).
- **Resolution** — the build step that matches each config component to a DT node and extracts its facts.
- **Device instance descriptor** — the static output record: identity + resource facts + ownership/role. Consumed at instantiation.
- **System instantiation** — the runtime step that reads descriptors, binds drivers, runs probe, and hands devices to their owners.

## 5. Architecture overview

```
   board.dtb ─┐
              ├─►  resolver (build-time tool)  ─►  device instance descriptors  ─►  system image
 system.cfg ──┘         │                              (static, compiled in)             │
                        │                                                                 ▼
                        └─ fails the build if a required component has no DT match   instantiation (runtime):
                                                                                     bind driver → probe → hand to owner
```

The resolver has four clean stages so each input can evolve independently:

1. **Parse DTB** → a set of device nodes (compatible strings, reg, clocks, interrupts, status).
2. **Parse config** → a list of required components, each with a device requirement and an owner/role.
3. **Match & extract** → for each component, find the DT node that satisfies it and pull its facts.
4. **Emit** → write descriptors as static data for the runtime.

## 6. Inputs

### 6.1 Board DTB
Provides, per device node:
- `compatible` — device class identity (e.g. `"arm,pl011"`, `"arm,primecell"`).
- `reg` — MMIO base + size (encoding depends on parent address/size cells).
- `clocks` — usually a *phandle* to a clock provider, not a literal frequency. Resolving the actual input frequency may require chasing the phandle to a `fixed-clock`'s `clock-frequency`. **(Complication — see Open Decisions.)**
- `interrupts` — encoding depends on the interrupt controller (`#interrupt-cells`). Not needed for a *polled* console; needed once interrupt-driven.
- `/chosen/stdout-path` and `/aliases` — the standard DT way to name the console and give UARTs stable names (`serial0`, …). Strong candidate for how the console component selects its instance.

### 6.2 System config
Declares the shape of the system. For each component: what device class/functionality it needs, how to select the instance if ambiguous, who owns it, and what role it plays. Everything declared is **required** for now (no optional components yet). The config is effectively an **allowlist**: the DTB is the menu, the config chooses from it, and anything unchosen is left inaccessible.

## 7. Resolution & matching

The core question: **how does a config component find its DT node?** Proposed layered strategy:

1. **Class match** by `compatible` string (component says "I need `arm,pl011`").
2. **Disambiguation** when more than one node matches a class. Options (to be chosen — see Open Decisions):
   - explicit DT path or alias in the config,
   - selection via `/chosen/stdout-path` for the console specifically,
   - an index into the matching set.
3. **Extraction** of resource facts (base, size, clock, IRQ) from the chosen node.

**Error semantics:** a required component with no satisfying node → **hard build error** naming the component and the class it wanted. This is the fail-fast property and it matches the static philosophy: a declared-but-missing device means the built system is not the system that was specified.

## 8. Device instance descriptor

The output record. Deliberately split into two conceptual layers so the microkernel boundary falls cleanly later:

**Resource layer (kernel-retained, driver-agnostic — the future "capability")**
- physical base address
- region size
- interrupt number(s) *(later)*
- register stride / access quirks *(as needed)*

**Driver/device layer (the binding)**
- class identity (`compatible`) / which driver owns it
- input clock frequency (derived from DT, feeds baud math)
- owner (which actor holds this instance)
- role (see §9)

The resource layer knows nothing about PL011. The driver layer is where PL011 knowledge lives. At instantiation, the runtime binds the owning driver, calls `probe` (description → live hardware + private state), and makes the device available to its owner.

## 9. Kernel console vs. user console

This is **not** a hardware difference — it's about *ownership* and *which side of the kernel boundary the driver lives on*:

- **Kernel console** — owned by the kernel itself. Used for panic/debug output. Must exist before userspace and IPC do, so it is served by a minimal in-kernel driver path. Even pure microkernels special-case this.
- **User console** — owned by a userspace driver server, reached over IPC. The "real" device-model client.

The descriptor carries a **role/owner** field distinguishing these. Open question (see below): are they the *same* physical UART handed off, or *distinct* instances (e.g. `serial0` = kernel debug, `serial1` = user console)? On QEMU virt there is a single PL011, so the first milestone necessarily uses one instance in the kernel-console role.

## 10. First milestone

**Config:** exactly one component — a PL011 console in the **kernel-console** role, owned by the kernel, selected via `/chosen/stdout-path` on the virt DTB. It is the only actor in the system.

**Success criteria:**
- Resolver matches the console component to the virt PL011 node and extracts base + clock.
- Resolver emits a single descriptor.
- Removing/renaming the node in the DTB makes the **build** fail (proves fail-fast).
- At instantiation the kernel binds the PL011 driver, probes it, and prints through it.

## 11. Open decisions

1. **Config file format** — custom DSL vs. an existing format (JSON/TOML/YAML) vs. DT-overlay-style. Leaning toward a plain, inert data format so a generator could emit it later.
2. **Instance disambiguation** — path/alias vs. `stdout-path` vs. index, when a class matches multiple nodes. Console likely uses `stdout-path`; general components need a rule.
3. **Clock resolution depth** — fully resolve the `clocks` phandle chain, or (for the milestone) read a `clock-frequency` / hardcode virt's value and defer a real clock model.
4. **Build-time vs. runtime binding** — resolve driver↔device binding entirely at build time (more static/deterministic), or keep a runtime match step over the static table (cleaner driver/device separation). Prior lean: keep a runtime match even over a fixed table.
5. **Kernel vs. user console: same instance or distinct** — one UART handed off, or separate instances per role.
6. **Descriptor emission form** — generated C source/header that becomes a `const` table, vs. a binary blob the runtime walks. Static microkernel favors generated source.

## 12. Evolution path

- The `owner` field is trivially "kernel" today; it becomes a task/capability reference when userspace exists.
- The resource layer becomes the thing the kernel grants to a userspace driver — the microkernel split falls along the §8 boundary with no descriptor reshape.
- Adding a user console = adding a component + owner to the config, no driver change.
- Swapping the build-time board table for build-time DT-generation, or even runtime parsing, only changes stage 1–2 of the resolver; descriptors and the runtime are untouched.
