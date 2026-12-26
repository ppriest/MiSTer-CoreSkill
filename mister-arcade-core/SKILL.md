---
name: mister-arcade-core
description: Build a new MiSTer FPGA arcade core (DE10-nano, Quartus 17.0) from the MiSTer-devel Template, reusing tested open-source cores and using MAME as the reference for set names, memory maps, graphics chips and CPUs. Use this whenever the user wants to start, port, bring up, debug or finish an arcade core for MiSTer, mentions a Quartus .qpf/.sv core, an .mra, JT* or TG68K/T80 cores, ISSP probes, MAME Lua tracing against an FPGA core, or asks to add the standard feature set (DIPs, inputs, CRT Adjust, hiscore, DDR ROM loading, HDMI scaling and rotation, flip screen, audio mix) to an Arcade-*_MiSTer repository, even if they do not say "skill".
---

# MiSTer arcade core

One core per repository, `Arcade-<Name>_MiSTer` under the cores root, from `Template_MiSTer`.
MAME is the reference for everything the hardware does; open-source RTL is reused
wherever a tested module of the same chip exists. Sibling `Arcade-*_MiSTer` cores beside it
are the worked examples; their cost is distilled in `references/LESSONS_LEARNED.md`.

## Platform

Developed and used on Windows: the scripts call `.exe` tools, hide console windows, sweep
stray simulator processes with PowerShell, clean with `clean.bat`, and get Verilator from
MSYS2. On Linux the tool lookups, those Windows-only helpers and `capture.lua`'s `mkdir`
need changing; nothing else is Windows-specific by design.

## Settings

Nothing here hardcodes a machine. Every path and name is read from the environment first,
then the core's own keys in the per-machine `~/.mister-core.env` (`<core>.<KEY>=value`, e.g.
`Gaelco3D.MAME_DIR=...`; `<core>` is the repository name without `Arcade-` and `_MiSTer`), then
the rest of that file (`MISTER_CORE_ENV` to move it; template: `mister-core.env.example`), then a
probed default. With the MCP server connected, `core_settings` shows what a core resolves and
where each value comes from, and `core_settings_set` writes its keys.

| Setting | What | Default |
|---|---|---|
| `MISTER_CORES_ROOT` | where cores are cloned | the skill repository's parent |
| `MISTER_CORE_OWNER` | GitHub account that owns new core repos | the signed-in `gh` account |
| `QUARTUS_BIN`, `MODELSIM_BIN` | Quartus 17.0 Lite and ModelSim | the standard install, probed |
| `MSYS2_ROOT` | MSYS2 MinGW64: Verilator, g++, make, perl | probed (`C:/msys64`, ...) |
| `MAME_DIR`, `MAME_EXE` | the MAME binary to drive: a build of **MAME master**, never a release, built from the `MAME_SRC` checkout at the commit it is at. `mame_version` checks both before any capture is trusted | none; required for MAME work |
| `MAME_SRC` | the **driver `.cpp`** this core follows, inside a checkout of `github.com/mamedev/mame` **master**, pulled and rebuilt as master moves (local driver work is a branch rebased onto master) — that is what `extract_dips.py`, `extract_romstart.py` and `validate_mra.py` open. `git -C <its directory> log -1` gives the commit a finding cites | none; required for research |
| `MAME_ROMPATH` | extra ROM directories | `<core>/roms`, `<MAME_DIR>/roms` |
| `MISTER_HOST`, `MISTER_USER`, `MISTER_PASSWORD` | the MiSTer on the LAN | none; required to deploy |

## Upstream requirements

Read once before starting, and check the repository against them before a release:

- **Contributing a Core to MiSTer FPGA** (https://github.com/MiSTer-devel/Wiki_MiSTer/wiki/Contributing-a-Core-to-MiSTer-FPGA): repository layout, licence, release and `.mra`
  rules, the AI-generated-code expectation, and how a core is submitted.
- **Compiling a core** (https://mister-devel.github.io/MkDocs_MiSTer/developer/mistercompile/): Quartus **17.0.2** is what almost every core uses; open the
  `.qpf` and build. Linux and WSL2 have their own dependency and PATH caveats; Apple Silicon needs
  a devcontainer.

`gh` is found on `PATH`, else the standard per-user install. `python scripts/coretools.py` in a
core prints what it resolved.

## The `mister` MCP server

One server for the machine (`mcp/` in this skill's repository; `http://127.0.0.1:8770/mcp`,
tools `mcp__mister__*`; install and internals in `mcp/README.md`, every argument in
`mcp/TOOLS.md`). **Builds, probes, MAME runs and everything on the MiSTer go through its tools.**
No `plink`, `pscp`, `ssh` or script of your own against the board: the server holds the one SSH
connection. The scripts the tools run are the server's (`mcp/mister_mcp/scripts/`), not copies in
the core; what differs per core is in the core's `scripts/core.json` (`.mra` folder, held-back
sets, blocks and macros the build must keep, stage copies, default probe instance) and
`scripts/issp_fields.tcl` (probe field tables), and optionally `scripts/issp_hooks.tcl` (the core's
own `probe_issp` commands). **After any change to one of them, call
`core_register`**: the server validates them and keeps the registered copy, and the build,
deploy, probe and STA tools run from it and refuse while the files differ from it. An older core
that still has its own copy of one of those scripts runs that copy until its values are moved
into those two files and the copy deleted.

| Task | Tool |
|---|---|
| build a revision, a seed (each seed its own stage, so seeds can build together); a seed sweep; a standalone harness project | `build_start`; `build_sweep`; `build_project` |
| timing, utilisation, worst paths, floorplan | `build_report`, `build_worst_paths`, `build_floorplan` |
| ModelSim / Verilator bench; stray simulators | `sim_list`, `sim_run`, `sim_compare_boot`; `sim_sweep` |
| MAME version check, frame capture, traces, video-write sweep, Lua | `mame_version`, `mame_capture`, `mame_boot_trace`, `mame_sys_trace`, `mame_write_timing`, `mame_run_lua`, `mame_listxml` |
| deploy, check an `.mra`, launch, screenshot | `mister_deploy`, `mister_check_mra`, `mister_launch`, `mister_screenshot` |
| board state, files, memory, reboot | `mister_state`, `mister_playing`, `mister_osd`, `mister_ls`, `mister_get`, `mister_put`, `mister_devmem`, `mister_memdump` (DDR3 ranges to a file), `mister_shell` (any command, as root), `mister_install_main` (an alternate Main, `/media/fat/MiSTer_<name>`), `mister_reboot` |
| ISSP probes | `probe_read`, `probe_issp`, `probe_sequence` |
| take the shared board before using it, queue for it, give it back | `board_lock`, `board_extend`, `board_reserve`, `board_release` |
| who holds the board, JTAG and Quartus/ModelSim state | `locks_status` |
| a core's tool paths | `core_settings`, `core_settings_set` |
| a core's parameters (`core.json`, `issp_fields.tcl`) | `core_register`, `core_config` |
| jobs and the call log | `jobs_list`, `jobs_status`, `jobs_log`, `jobs_stream_url`, `jobs_cancel`, `calls_log` |

- **Long runs are jobs.** Builds, simulations, MAME runs, STA and probe reads wait up to `wait_s`
  (at most 240 s), then return a job id. Follow it with `jobs_status`, or stream its log:
  `jobs_stream_url` gives a WebSocket URL for the Monitor tool (`Monitor(ws={url})`), one event
  per log line (filter with `grep`) and an `END` line with the state. Do not poll with sleeps. A
  job outlives the session that started it and a server restart.
- **Status page: `http://127.0.0.1:8770/`**, for the user and for checking by eye. It shows every
  core with its path, branch and MAME settings (a path that does not exist is struck through),
  who holds the JTAG cable and who is queued for it, Quartus/ModelSim processes, active and recent
  jobs, deploys and recent calls from every session. Click a job for its log, live while it runs;
  job logs, the call log, the server log and the deploy log download from it. `/api/state` is
  the same as JSON.
- **What the MiSTer is running:** the server reads it every 10 s on one held SSH connection, and
  `mister_state` returns that reading (with `age_s`) at no cost to the board; ask it rather than
  reading `/tmp/RBFNAME` yourself. `live=true` reads now.
- **When the server lacks something you need, or a tool fails, do not edit `mcp/` from a core
  session, and do not work around it.** Send the MCP server session (ListAgents names it) what
  you needed, with the arguments, and the tool's output if one failed.

## Phases

Each phase ends with a commit. Do not start hardware work before the roadmap is approved.

### 0. Bootstrap

```
python <skill>/scripts/new_core.py <Name> [--owner <user>] [--root <dir>]
```

Creates a private GitHub repo from the template (`--public` to override), clones it under the
cores root as `Arcade-<Name>_MiSTer`, renames
`Template.*` to `<Name>.*`, adds the `<Name>_stp` instrumented revision, deletes the
Quartus 13 project, copies `assets/core/` (scripts: the shared library, the sim harness,
`core.json` and `issp_fields.tcl` to fill in; docs templates, `.gitignore`,
`CLAUDE.md`, `docs/LESSONS_LEARNED.md`), commits. `sys/` is untouched, now and always. If the
Set the core's `MAME_SRC` (the driver `.cpp` it follows) with `core_settings_set`, and its
`MAME_DIR` and `MAME_EXE` too if it drives a MAME build other than the machine's (a branch with
local driver work, rebased onto master). Move the session into the new repo.

### 1. Research

Output: `docs/HARDWARE_NOTES.md` (from its template) and the component reuse map in the roadmap.
The whole order of work, from these inputs to release, is `references/core_roadmap.md`.
The decisions that shape the design, and the evidence each is made on, are
`references/core_design.md`.

- **Ask the user, don't guess:** which MAME files describe the board (the driver `.cpp`, `_v.cpp`,
  `.h`, and every device file it uses), and whether the game must fit a 32 MB SDRAM module or may
  use more SDRAM or DDR3 during play. Both shape everything after.
- **MAME gives the certain facts**: CPUs and clocks, the memory map, how many layers, the RAM
  areas, the registers. It does not say how the chips fetched or what bandwidth they had; that
  comes from schematics, decaps, PCB footage, or a generic design.

- MAME driver (`src/mame/<maker>/<driver>.cpp`, `_v.cpp`, device files): CPUs and clocks,
  memory map, video chips and their register maps, sound chips, `screen.set_raw()`
  params, DIP and input ports, `MACHINE_*` flags, kludges and FIXMEs. `mame -listxml
  <set>` for set names, ROM regions and sizes; `extract_dips.py`/`extract_romstart.py`
  in `scripts/`.
- Existing RTL for each chip: jotego's JT* cores, MiSTer-devel and the five prior cores.
  Read `references/cpus_and_vendored.md` for what has already been vendored, from where,
  and the porting notes. A vendored module is copied with a `PROVENANCE.md` and never
  edited silently.
- Where no RTL exists, the chip is written from the MAME model; say so in the roadmap.
- ROM size per set against the SDRAM module (up to 128 MB) and the DDR3 window (256 MB at
  `0x30000000`). Compare region CRCs in `-listxml` first: byte-identical copies need storing
  once.
- **Feasibility, when the board is large** (a 32/64-bit CPU at high clock, 3D, ROM beyond
  SDRAM, several chips with no RTL): write a feasibility section in `HARDWARE_NOTES.md`
  before the roadmap. Name each blocking unknown and the measurement that closes it, compare
  against an existing MiSTer core of similar size where one exists, and take it to the user.
  A roadmap for a board that may not fit is scoped by the user, not by default.
- **Plan the clocks before any RTL** (`references/clocks.md`). **Default to ~48 MHz** for
  `clk_sys` and the SDRAM, not doubled (the nearest value giving an exact pixel clock); higher
  only for a measured shortfall, taken to the user. `clk_sys` is the video clock, an integer
  multiple (4x or more) of the pixel clock, at least as fast as every board clock, with the
  SDRAM clock an integer multiple of it (1 by default) and every component driven by fractional clock
  enables. A pixel clock that is not an exact, steady division breaks direct video into a
  scaler, and more subtly the analog output. Record the plan in the roadmap's Clocks section.
- Fill in `scripts/mame/regions.json` from the driver's address map: the MAME scripts need
  it before the first capture or trace.
- Optional: `references/pcb_video_reference.md` for original-PCB footage.

### 2. Roadmap: stop for approval

Write `docs/ROADMAP.md` from the template (phases, exit criteria, reuse map, standing
rules including "follow MAME, including where MAME is wrong, and log it"). Present it to
the user and wait for approval before executing any phase. Revise it as phases land; it
is the status file, `LESSONS_LEARNED.md` is not.

### 3. Build

Per roadmap phase, typically CPU + ROM path, then video, then sound, then integration.

- Every subsystem gets a testbench before it goes on hardware. Stimulus comes from MAME
  captures (`mame_capture`, with the core's `scripts/mame/regions.json`); expected output is MAME's
  frame or trace. Verilator for pixel/frame comparison, ModelSim for bus-level and
  vendored VHDL. `references/tools.md` has the invocations and layout.
- **Render per scanline, from buffered sprite RAM. A frame buffer needs hardware evidence.**
  The boards drew a line at a time from a list latched once a frame, so that is the default
  shape: sprite RAM buffered at the snapshot point the sweep identifies, a per-frame candidate
  list, a per-scanline engine, a double-buffered line buffer. A whole-frame buffer is correct
  only where the board itself has one, shown in the driver (a frame-buffer RAM region, a
  hardware copy, a 3D renderer's buffers); cite it in the roadmap. Reaching for one because the
  per-line budget looks tight is a rewrite later: Psikyo built one, found it tore mid-scanout,
  and went back to the line path. If the arithmetic says per-line does not fit, bring the numbers
  to the user rather than changing the shape.
- **Tiles and sprites start from a standard engine, not from MAME's drawing loop.** Unless
  certified hardware RTL exists for the chip (a decap, a netlist), use a tile scroller and
  jotego's sprite drawing (`jtframe_objdraw`, `jtframe_obj_buffer`, vendored in KonamiGX) with
  the board's features added. The usual failure is transcribing MAME's serial sprite routine into
  a state machine, then finding it cannot wait for SDRAM and rewriting it as a pipeline. The
  model is M92's GA22: the chip's measured object cadence is the schedule, the fetch is issued
  one slot ahead, and the memory system is sized to meet it (`references/wickerwaka_irem.md`).
- Before wiring line buffers, double buffers or vblank-latched copies, run the video-write
  sweep (`references/video_write_sweep.md`): a per-scanline histogram, relative to vblank, of
  every write to sprite RAM (by field), tilemap VRAM, scroll and zoom RAM, and the video
  registers. It decides the snapshot and latch points; do not guess them.
  **Sweep in play, not only attract**, and over a long run: coin up, press Start and keep
  playing (`mame_write_timing` with `coin`), 1800 frames or more, every set. Attract is a demo loop and need not write
  the way the game does, and a set has been measured writing sprite codes in a different part
  of the frame in play than in attract. Where the two disagree, the play run wins. Record both
  in `docs/write_timing_mame.txt`.
- Read the routing table at the top of `references/LESSONS_LEARNED.md` before starting each
  subsystem, not after it misbehaves.
- Standard features, each with its guide in `references/`: DIPs and inputs, with MAME's default
  keyboard keys alongside the pads (`dips_inputs.md`, `rtl/mame_keys.sv`), CRT Adjust, rmonic79's `crt_adjust.sv`: H/V position and size, with v-size if BRAM allows (`crt_adjust.md`),
  `Hiscore.v` (`hiscore.md`), fast DDR ROM loading, at load time only (`ddr_rom_loading.md`; DDR3 during play needs a
  stated reason in the memory plan), HDMI scaling
  and crop, HDMI rotation, flip screen, mono/stereo mix (`video_audio_options.md`). HDMI-only
  options are hidden under direct video. Memory maps are documented per `sdram_ddr_maps.md`.
- **Display aspect is 4:3 (3:4 rotated) regardless of the pixel resolution**: the monitors were
  4:3 and the pixels non-square. A different aspect needs evidence from the driver
  (`video_audio_options.md`, "Aspect and rotation").
- Flip screen is one implementation in the core's video logic, serving HDMI and analog, driven
  by the main-OSD option or the game's DIP (a fake DIP where the game has none). What each
  layer needs flipped or offset is a per-core exercise, verified against the unflipped frame
  rotated 180 degrees (`video_audio_options.md`, last section). If it cannot be made right,
  say so in `docs/HACKS.md` and the README.
- **Every `.mra` carries `<mameversion>`** (e.g. `0289`), written by the generator from the MAME
  it ran against (a master build reports the last release it is past), never typed; the validator fails a missing tag or one newer than the installed
  MAME.
- **Button names in the `.mra` are the game's own**, from the manual or other sources ("Shot",
  "Bomb"), per game, never "Button 1". **Every DIP line fits the OSD's 28 columns** (name plus
  the longest setting plus two); a longer line wraps and the value disappears. `validate_mra.py`
  fails both (`dips_inputs.md`, section 5).
- Controls include a fake **Pause** input (a `J1` slot) that suspends the main CPU by clock
  enable, shared with the OSD pause and hiscore's pause (`dips_inputs.md`, checklist).
- The OSD shows only what applies: CRT Adjust parameters hidden until "CRT Adjust" is on,
  HDMI-only options hidden under direct video, and every peripheral group (light gun, rotary,
  trackball) hidden unless the running set has it, from the `.mra` mod byte. Rotary games
  clone the Ikari Warriors core's controls and settings; light-gun games support the mouse and
  a synthetic crosshair (`osd_and_peripherals.md`).
- Optional but desirable: savestates and cheats. Shipping them comes late, but **design for state
  capture from the first RTL** (`savestates.md`): every RAM reachable through a borrowable port,
  a running `docs/STATE.md` inventory, a vendored module with a state port preferred, and a chip
  written from MAME keeping its state in an addressable register file rather than circulating shift
  registers. The state dump earns its keep before any savestate ships: one self-describing file,
  dumped from hardware and loaded into ModelSim or Verilator, turns a bug seen on the board into a
  deterministic bench at the frame it went wrong. Say in the README which parts are done.

### 4. Hardware

Through the MCP server (above).

- Build with `build_start` (snapshot of HEAD in a worktree, refuses a dirty tree, gates on slack
  and on `scripts/core.json`'s `required_instances` and `required_macros`). Never compile in the
  tree.
- `board_lock` before anything that launches, uploads, deploys, presses keys or uses JTAG (purpose,
  realistic minutes, the same `owner` in every call), for the whole of a timing measurement;
  `board_release` when done. If refused, `board_reserve`; never work round it (`references/tools.md`).
- `mister_deploy` to the MiSTer; `mister_launch`, `mister_screenshot` to run a game and see it.
- ISSP probes only in the `_stp` revision, read with `probe_read`, `probe_issp` or
  `probe_sequence`, which take `hwlock.py`: JTAG during a Quartus compile has bugchecked the
  machine. Fields decode with `scripts/issp_fields.tcl`. Every reading is prefixed
  `<core>|<build>|<set>|` from the device and the deploy log, because the core answering may be
  another session's; quote readings with that prefix.
- Simulation passes and hardware fails: `LESSONS_LEARNED.md`, "When simulation passes and
  hardware fails", before touching the RTL.

### 5. Finish

- Check the repository against the contribution guidelines (https://github.com/MiSTer-devel/Wiki_MiSTer/wiki/Contributing-a-Core-to-MiSTer-FPGA): layout, licence, one
  primary `.mra` per game in `releases/` with alternatives under `releases/_alternatives/_<game>/`,
  every game fully playable, and the AI-attestation expectation the README covers.
- `README.md` from the template: sets, status, features, controls, third-party credits.
- `docs/HACKS.md`: every approximation, workaround or "good enough" in the core, with
  what would make it correct. `docs/MAME_KLUDGES.md`: MAME's own kludges reproduced on
  purpose. Both are kept current, not written at the end.
- Release per `docs/RELEASE_PROCESS.md`; `.mra` files in `releases/`.
- **Floorplan, every release:** after the release build, `build_floorplan` with `rev` for each
  release revision (no compile: it reads `build/`'s post-fit database). Keep
  `scripts/floorplan.json` naming the core's blocks (`list_depth=3` shows the tree; start
  from `floorplan.example.json`, same colours per kind of block as the other cores). Copy
  `debug/floorplan/<rev>.png` and `<rev>_groups.md` to `docs/floorplan/`, and keep the README's
  Hardware section's "Floorplan" subsection (after Video timing, in the template) showing one
  image per release revision with its fit date. Commit them with the release.
- **Update the database, every release:** once the release (`.rbf` + `.mra` set) is pushed to the core
  repository, update the owner's Downloader database, `ppriest/MiSTer_ppriest`: run its "Update
  database" workflow (Actions tab, or `workflow_dispatch`; otherwise the daily run picks it up) and
  check that `cores.md` on its `db` branch lists the new build date and MRA count. The database
  only reads the pushed `releases/` folder (it ignores `unsupported/` and `_dev/`), so a release
  that is not pushed is not in it.
- Add genuinely new lessons to the core's `docs/LESSONS_LEARNED.md`, and copy the general ones
  back into this skill's `references/LESSONS_LEARNED.md` as that file's header says: under the
  matching section, merged into the bullet that already states the rule, no core names.

## Standing rules

- Comments say what the code cannot; delete them when they go stale. No dates unless
  load-bearing, no invented durations, no narrative.
- `docs/` holds ROADMAP, HARDWARE_NOTES, WORKFLOW, HACKS, MAME_KLUDGES, LESSONS_LEARNED,
  RELEASE_PROCESS, memory maps, screenshots. `references/CONVENTIONS.md` has the full list.
- `roms/` is never committed. `releases/*.rbf` only when verified on
  hardware, added with `git add -f`.
- Report hardware results with evidence: a screenshot path, a probe readout, a log line.
- **Sharing the machine:** a build or simulation anywhere blocks JTAG everywhere, and **JTAG has
  priority** — a session waiting for the Blaster reserves it, and while that reservation stands no
  new build or simulation starts, including yours (`locks_status` or the status page shows the
  queue).
  Announce long compiles and their end; deploying to the MiSTer needs no coordination, but
  launching or resetting takes the board and is done only when asked; ask before killing another
  session's simulator (`references/WORKFLOW.md`, sections 2 and 2a).
- **Git:** commit to `develop` as work lands, without being asked; never push `develop`; squash
  onto `master` only when the user asks; revert the commit of a build the user rejects.
- **Published .mra files go out only with their core.** Every core runs
  `scripts/check_release_mras.py` from a pre-push hook (`git config core.hooksPath scripts/hooks`;
  `new_core.py` sets it, set it by hand in an older clone) and in CI. It refuses a push that puts
  an .mra in `releases/` or `releases/_alternatives/` naming an `<rbf>` with no released
  `releases/Arcade-<rbf>_YYYYMMDD.rbf`, or that changes an .mra's ROM layout (an added control or
  mod byte, interleave, offsets), button-slot count or DIP bit positions without adding a new
  release `.rbf` in the same push. Work in progress lives in `releases/_dev/`; never
  `git push --no-verify` past it.
- **Verification:** MAME is not the oracle for sound timing — deploy and judge by ear. A
  screenshot that looks wrong may be the wrong frame before it is a bug. Check a fix on every
  affected set, both players, and a d-pad-only gamepad as well as analogue sticks.

## References

| Read | When |
|---|---|
| `references/LESSONS_LEARNED.md` | routing table before each subsystem; the named section when stuck |
| `references/WORKFLOW.md` | once at bootstrap; it is copied into the core as `docs/WORKFLOW.md` |
| `references/CONVENTIONS.md` | naming, layout, what goes where |
| `references/tools.md` | MAME Lua, ISSP, MiSTer API, Verilator, ModelSim invocations |
| `references/video_write_sweep.md` | before any video buffering decision |
| `references/cpus_and_vendored.md` | before vendoring or porting a CPU/sound/video module |
| `references/cpu_from_mame.md` | before writing a CPU core from MAME's interpreter: verification order, the conformance suite, structure that synthesizes |
| `references/dips_inputs.md`, `crt_adjust.md`, `hiscore.md`, `ddr_rom_loading.md`, `video_audio_options.md`, `osd_and_peripherals.md`, `sdram_ddr_maps.md` | the matching feature |
| `references/core_roadmap.md` | the order of work from inputs to release, as one diagram |
| `references/core_design.md` | the design decisions: BRAM / SDRAM / DDR3, clock, snapshot, aids, timing against features |
| `references/hybrid_cores.md` | before putting a subsystem on the HPS (the shared sound server, `arcsnd`) |
| `references/rom_encryption.md` | an encrypted or scrambled ROM, or a security chip: the model, the proof against MAME, where the transform goes |
| `references/symptoms.md` | what is seen on the board or in a bench, the cause met before, the check |
| `references/sim_cheatsheet.md` | the commands: MAME references, ModelSim, Verilator, STA, deploy, board, JTAG |
| `references/wickerwaka_irem.md` | the Irem M72/M92/M107 cores as the worked example: cadence-driven sprites, ROM cache, pause by replay, savestate bus, headless simulator |
| `references/rbf_pipeline.md` | the build, deploy and release flow as one diagram |
| `references/clocks.md` | before the first RTL: the clock plan |
| `references/savestates.md` | before the first RAM is written, and again when savestates are planned |
| `references/cheats.md` | the cheat engine, its wiring, and converting MAME's cheats |
| `references/pcb_video_reference.md` | when a PCB comparison is wanted |
| `references/SCRIPTS_NOTES.md` | what each `scripts/` tool does and which constants are per-core |
