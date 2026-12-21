# v86-android-arm64

An experiment: run Android (AArch64) in the browser, on top of the ARM64 port of [v86](https://github.com/copy/v86).

**Status: early and experimental. Nothing boots Android yet.** This repo is the starting point, a kernel config and a tool for finding CPU gaps, not a working emulator.

This is a fork of [retrocpugeek/v86](https://github.com/retrocpugeek/v86) (`ports` branch), which adds an AArch64 machine and a RISC-V machine to upstream v86. The AArch64 core is the base here.

## Why this base

From reading the AArch64 core (`src/a64`):

- ARMv8.0-A, Cortex-A53 profile, with AES/PMULL, SHA1/SHA2 and CRC32. No LSE atomics.
- QEMU `virt`-style machine: GICv2, PL011, virtio-mmio (blk, net, console, 9p, input), simple-framebuffer display.
- Mainline Linux 6.18 via Buildroot, which already has binder. Android 12+ uses memfd instead of ashmem.
- A lockstep harness against QEMU, for verifying any instruction we add.

## Known gaps

| Area | State |
|---|---|
| NEON / FP | Covers what the reference Buildroot system runs plus common scalar FP. Anything else is UNDEFINED. Android userspace (ART, Skia, libjpeg-turbo, BoringSSL) will hit gaps. |
| AArch32 | Not implemented, but `ID_AA64PFR0_EL1` still advertises it. Use a 64-bit-only Android build. |
| CPUs | Uniprocessor GIC, so one core. |
| RAM | Sites use 128-512 MB. Android wants 1-2 GB. wasm32 caps it below 4 GB. |
| Graphics | No GPU device. Software rendering only. Plan: `DRM_SIMPLEDRM` first, 2D virtio-gpu later. |
| Kernel config | Binder, cgroups, namespaces and DRM were not enabled. |

## What this fork adds

- `tools/a64-site/android/linux.config`: kernel fragment with binder, binderfs, dma-buf heaps, namespaces, cgroups, PSI, zram, SELinux and `DRM_SIMPLEDRM`. Not yet built or verified. After a build, check for options the kernel dropped.
- `tools/a64-site/android/build.sh` and `android_defconfig`: the x11 image setup pointed at the new fragment.
- `tools/a64-ref/undef-tally.py`: runs a guest workload under the native `a64run` and tallies the unimplemented instructions it hits, by encoding and group. The browser build can't do this because it sets `log_undef = false`.

## Roadmap

- [ ] Build the Android kernel and confirm it boots on the ARM64 site
- [ ] Boot a heavier arm64 userland (ffmpeg, libjpeg-turbo, Python) and tally undefined instructions
- [ ] Implement the missing NEON/FP instructions, checked against QEMU in lockstep
- [ ] Run Android in a container on that Linux guest (Waydroid-style), software rendering
- [ ] 2D virtio-gpu device
- [ ] Full AOSP boot with a 64-bit-only arm64 image

## Building

The core and sites build as described in `src/a64/README.md`. For the native runner:

```sh
cd src/a64 && cargo build --release
```

For the kernel image, see `tools/a64-site/android/build.sh` (needs a Buildroot checkout; it is a heavy build).

Example tally run:

```sh
tools/a64-ref/undef-tally.py -- Image virt.dtb rootfs.ext4 "ffmpeg -version"
```

## About v86 and the ports (summary)

The full original README is kept in [`docs/upstream-readme.md`](docs/upstream-readme.md).

**v86** emulates an x86 PC in the browser. It translates machine code to WebAssembly at runtime to get decent speed. The CPU is roughly Pentium 4 level with SSE3 and a software-precise FPU. It is 32-bit only, with no multicore. The emulated hardware includes VGA, IDE, floppy, PS/2, a PCI bus, an NE2000 network card, virtio devices (filesystem, network, balloon), a SoundBlaster 16 and a dial-up modem. Linux (32-bit), Windows 1.01 through 2000, DOS, the BSDs, Haiku, KolibriOS, ReactOS and Android-x86 up to 4.4 run on it. Demos are at [copy.sh/v86](https://copy.sh/v86/).

**The ARM64 port** (`src/a64`) is a 64-bit ARM computer modeled on QEMU's `virt` machine, with its own wasm JIT. It boots Buildroot Linux, OpenWrt with the LuCI web interface, U-Boot, and an X11 desktop. The same fork adds a Cortex-M core that runs PebbleOS watches and the card10 badge.

**The RISC-V port** (`src/rv64`) covers RV64GC and RV32GC with machine, supervisor and user modes, plus a JIT. It boots Linux and runs several CH32V microcontroller programs. It passes the riscv-tests suites and is checked instruction by instruction against QEMU.

Both ports run entirely client-side. Live demos: [landing page](https://v86-ports.turret13.workers.dev), [ARM64](https://v86-arm.turret13.workers.dev), [RISC-V](https://v86-riscv.turret13.workers.dev). Both also have an image running [gdb-wui](https://github.com/retrocpugeek/gdb-wui), a web debugger for the guest.

**Building v86 itself** needs `make`, Rust with the `wasm32-unknown-unknown` target, a matching clang, Java (only for the optimized build) and a recent Node. `make` builds the debug build (`debug.html`), `make all` builds the optimized one (`index.html`), and `make run` serves them locally. To embed v86 in a page, use `libv86.js` or the `v86` npm package. See `docs/` for guides on networking, filesystems and guest setup.

## AI assistance

This fork is AI-assisted. The changes here were written with Claude. The AArch64 and RISC-V ports it builds on are AI-assisted too (written with Claude Opus 5.5 in Claude Code, per retrocpugeek's README). The original x86 v86 is the work of its upstream authors.

## Credits and license

- [copy/v86](https://github.com/copy/v86) by Fabian and contributors: the x86 emulator and the project this all grows from.
- [retrocpugeek/v86](https://github.com/retrocpugeek/v86): the AArch64 and RISC-V ports, which this fork is based on.

Everything is BSD-2-Clause like upstream (see `LICENSE`). Some third-party components keep their own licenses: see `LICENSE.MIT` and the license section of `docs/upstream-readme.md`.
