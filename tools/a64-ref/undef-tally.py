#!/usr/bin/env python3
"""Tally the aarch64 core's "undefined insn" log lines by encoding.

The core logs every instruction it doesn't implement (src/a64/src/cpu.rs),
but only in the native runner: the wasm build sets log_undef = false
(src/a64/src/wasm.rs). So run the guest workload natively:

    undef-tally.py -- Image virt.dtb rootfs.ext4 "ffmpeg -version" "python3 -c 'import ssl'"
    undef-tally.py --log run.log            # tally a saved stderr log
    a64run ... 2>&1 >/dev/null | undef-tally.py --log -

Everything after "--" goes to tools/a64-ref/smoke.py (kernel, dtb, disk,
then commands to run in the guest). Output: one line per distinct encoding,
most frequent first, with a rough instruction group and (if
aarch64-linux-gnu-objdump or llvm-objdump is installed) the disassembly.
The group is a coarse mask match, so trust the disassembly over it.
"""
import argparse, collections, os, re, shutil, struct, subprocess, sys, tempfile

INSN = re.compile(r"a64: undefined insn ([0-9a-f]{8}) at (0x[0-9a-f]+) \(EL(\d)\)")
SYS = re.compile(r"a64: unknown (SYS op1=.*?|sysreg .*?) at (0x[0-9a-f]+)")

# (mask, value, name), checked in order. Approximate, from the Arm ARM
# "Data Processing -- Scalar Floating-Point and Advanced SIMD" encodings.
SIMD = [
    (0xBF208C00, 0x0E000000, "AdvSIMD table lookup (TBL/TBX)"),
    (0xBF208C00, 0x0E000800, "AdvSIMD permute (ZIP/UZP/TRN)"),
    (0xBF208400, 0x2E000000, "AdvSIMD extract (EXT)"),
    (0x9FE08400, 0x0E000400, "AdvSIMD copy (DUP/INS/UMOV)"),
    (0x9F200400, 0x0E200400, "AdvSIMD three same"),
    (0x9F200C00, 0x0E200000, "AdvSIMD three different (long/wide/narrow)"),
    (0x9F3E0C00, 0x0E200800, "AdvSIMD two-reg misc"),
    (0x9F3E0C00, 0x0E300800, "AdvSIMD across lanes"),
    (0x9FF80400, 0x0F000400, "AdvSIMD modified immediate"),
    (0x9F800400, 0x0F000400, "AdvSIMD shift by immediate"),
    (0x9F000400, 0x0F000000, "AdvSIMD vector x indexed element"),
    (0xDF200400, 0x5E200400, "AdvSIMD scalar three same"),
    (0xDF3E0C00, 0x5E200800, "AdvSIMD scalar two-reg misc"),
    (0xDF000400, 0x5F000000, "AdvSIMD scalar x indexed element"),
    (0xBE000000, 0x0C000000, "AdvSIMD structure load/store (LD1-4/ST1-4)"),
    (0x5F000000, 0x1E000000, "scalar FP / FP<->int convert"),
    (0x5F000000, 0x1F000000, "scalar FP fused multiply-add"),
]

# EL0 reads of ID registers (MRS x?, MIDR_EL1 etc.). glibc does this in every
# process at startup; the guest kernel emulates it, so it is noise, not a gap.
BENIGN = [(0xFFFFFFE0, 0xD5380000, "MRS xN, MIDR_EL1 (glibc startup, kernel emulates it)")]

def benign(w):
    for m, v, n in BENIGN:
        if w & m == v:
            return n
    return None

def group(w):
    op0 = (w >> 25) & 0xF
    if op0 in (0x7, 0xF):
        for m, v, n in SIMD:
            if w & m == v:
                return n
        return "SIMD/FP (unclassified)"
    return {0x8: "DP immediate", 0x9: "DP immediate", 0xA: "branch/system",
            0xB: "branch/system", 0x5: "DP register", 0xD: "DP register"}.get(
            op0, "load/store" if op0 in (0x4, 0x6, 0xC, 0xE) else "reserved/other")

def disasm(words):
    tool = next((t for t in ("aarch64-linux-gnu-objdump", "llvm-objdump", "objdump")
                 if shutil.which(t)), None)
    if not tool:
        return {}
    out = {}
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"".join(struct.pack("<I", w) for w in words))
        path = f.name
    try:
        r = subprocess.run([tool, "-D", "-b", "binary", "-m", "aarch64", path],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            m = re.match(r"\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)", line)
            if m:
                out[int(m.group(2), 16)] = m.group(3).strip()
    finally:
        os.unlink(path)
    return out

def main():
    argv = sys.argv[1:]
    smoke = []
    if "--" in argv:
        i = argv.index("--")
        argv, smoke = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--log", help="saved stderr log to tally ('-' for stdin)")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--all", action="store_true",
                    help="include benign events (EL0 ID-register reads) in the tables")
    a = ap.parse_args(argv)

    if a.log:
        text = sys.stdin.read() if a.log == "-" else open(a.log, errors="replace").read()
    elif smoke:
        here = os.path.dirname(os.path.abspath(__file__))
        r = subprocess.run([sys.executable, os.path.join(here, "smoke.py")] + smoke,
                           stderr=subprocess.PIPE, text=True, errors="replace")
        text = r.stderr
    else:
        ap.error("give --log FILE or -- <smoke.py args>")

    counts, first = collections.Counter(), {}
    for m in INSN.finditer(text):
        w = int(m.group(1), 16)
        counts[w] += 1
        first.setdefault(w, (m.group(2), m.group(3)))
    sysregs = collections.Counter(m.group(1) for m in SYS.finditer(text))

    ignored = collections.Counter()
    if not a.all:
        for w in [w for w in counts if benign(w)]:
            ignored[benign(w)] += counts.pop(w)
    total = sum(counts.values())
    print(f"{total} undefined-instruction events, {len(counts)} distinct encodings")
    for n, c in ignored.items():
        print(f"(ignored {c} benign events: {n}; use --all to include)")
    dis = disasm(list(counts)) if counts else {}
    bygroup = collections.Counter()
    for w, n in counts.items():
        bygroup[group(w)] += n
    if bygroup:
        print("\nBy group (events):")
        for g, n in bygroup.most_common():
            print(f"  {n:8d}  {g}")
    if counts:
        print(f"\nTop {a.top} encodings:")
        print("  count  insn      first pc            EL  group / disassembly")
        for w, n in counts.most_common(a.top):
            pc, el = first[w]
            print(f"  {n:5d}  {w:08x}  {pc:<18}  {el}   {group(w)}"
                  + (f"  |  {dis[w]}" if w in dis else ""))
    if sysregs:
        print("\nUnknown system registers / SYS ops:")
        for s, n in sysregs.most_common(20):
            print(f"  {n:5d}  {s}")
    if not counts and not sysregs:
        print("Nothing logged. (If this was a wasm/browser run, logging is off.)")

if __name__ == "__main__":
    main()
