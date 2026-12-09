# GSAE V0.6 — interprocedural effects, allocation wrappers, lifetime and relocation

Continues PR #6. Immutable ELF, NSO and RomFS are unchanged.
V0.3 run 47773593186: all 16 partition jobs succeeded.
V0.5 run 47776198275: both editions completed successfully, Sword 47980/47983 and Shield 47981/47984 decompiled; both 84 allocation-site candidates, 3 named allocator candidates, zero raw-readonly vptr/constructor links. Each edition has 1374 bounded field-analysis functions. These figures are from the respective completed job logs, not inferred coverage.

## Implementation
- relocated_elf.py reads ELF64/AArch64 program headers, SHT_RELA and PT_DYNAMIC DT_RELA/PLT RELA; supports R_AARCH64_RELATIVE, ABS64, GLOB_DAT and JUMP_SLOT for locally defined symbols, with unresolved/conflicting relocations left unknown. Includes PT_GNU_RELRO and relocation-backed writable slot candidates. Converts ELF VA using the known 0x100000 Ghidra image shift. Scans consecutive known function-pointer runs and links STORE of candidate table address to object field. These are not proven C++ virtual tables, and RELR/packed formats, external imports and runtime modifications remain unsupported.
- interproc.py summarizes formal-root/global reads and writes; maps callee slots to caller arguments, iterates up to 12 rounds, caps effects per function at 128 and marks unknown on missing calls, unsupported origins or nonconvergence. Emits call MemoryUse/MemoryDef candidates and unknown clobbers. This is a context-insensitive may-effect layer, not exact path-sensitive interprocedural MemorySSA.
- Allocation wrapper candidates require all recovered RETURN expressions to refer to a direct call result of an identified allocator/wrapper. No claim about unrecovered exits or allocator semantics. Fixed-point depth is bounded.
- Lifetime evidence records allocation, initialization, call/store/return escape and named free candidates keyed by symbolic allocation site. No ordering proof, dominance proof, escape disambiguation, constructor/destructor distinction or multiple-instance strong update.
- lifecycle_analysis.py uses all eight verified partitions and exact baseline SQLite digest for each edition; builds pointer tables, object candidates, wrapper summaries, interprocedural effects and lifecycle event reports. Focuses on trainer dispatch, RNG generator and setter anchors.

## Reproduce
    python tools/gsae/lifecycle_analysis.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --db /tmp/sword/sword.sqlite --out artifacts/gsae/sword-lifecycle
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

Workflow: .github/workflows/gsae-lifecycle.yml. Two edition jobs, using V0.3 partitions and original baseline SQLite. Derived artifacts only, seven-day retention. Baseline source artifacts expire Dec 10; future reruns need restored checked-in split DB or renewed baseline. Output summary reports candidate counts, relocation statistics, convergence and unknown functions.

Outputs: pointer_tables.json, vptr_candidates.jsonl.gz, allocator_wrappers.json, memory_effects.jsonl.gz, call_memory_edges.jsonl.gz, lifetimes.jsonl.gz, trainer_interproc.json, summary.json.

## Acceptance
Synthetic tests cover RELATIVE relocations in writable RELRO, formal offset binding, unresolved calls, bounded nonconvergence, wrapper all-return condition and escape evidence. Actual dual-edition counts pending run 47778547787. No verified gameplay screen, full object lifetime, or persisted trainer identity proof yet. PR remains unmerged.
