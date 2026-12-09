# GSAE V0.5 — field-sensitive memory and construction candidates

Continues PR #6. V0.3 source run 47773593186 completed all 16 partition jobs and uploaded each artifact. V0.4 Sword run 47774909027 succeeded and uploaded GSAE-V04-sword. This does not by itself establish that every individual function decompiled successfully; inspect coverage manifests.

## Implemented
- Field cells keyed by symbolic object/root, byte offset and width. CFG reaching definitions are computed for each observed load cell with entry versions, store versions, call clobbers and predecessor-specific merge candidates.
- Strong update when a single formal/constant symbolic root and store byte range covers the read cell. Weak update for possible aliases, ambiguous locations, partial writes and calls. Heap allocation-site summary objects never receive strong updates. These are model-relative updates, not a complete proof of runtime alias identity.
- Exact eight-byte STORE-to-LOAD pointer candidates; second pass refines field addresses while preserving unknown. No converged joint points-to/MemorySSA fixed point.
- Allocator candidates from exact known names in decompiled prototypes and SHA-verified original SQLite function/symbol records. Native BL evidence links directly named allocator calls even if absent from V0.3 internal target set. Return values include heap site and unknown (allocation failure or unverified symbol semantics). Unnamed allocation functions and wrappers remain unknown.
- Candidate initializer/destructor recovery from formal slot 0 vptr writes to raw read-only pointer runs; collect formal-root field writes; link recognized heap sites passed as first actual argument. Constructor/destructor discrimination, RTTI and relocation-aware vtables remain open.
- Global stream processing with per-edition coverage, source digest, explicit bounded truncation and focus report on trainer dispatch/generator/setter.

## Reproduce
    python tools/gsae/field_analysis.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --db /tmp/sword/sword.sqlite --out artifacts/gsae/sword-fields
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

The eight source artifacts for each game must be in GSAE-<game>-<partition> directories. The SQLite DB must match the partition provenance SHA. Workflow gsae-fields.yml runs both editions; Shield first completes V0.4 aggregation, Sword verifies existing V0.4 output hashes. Baseline SQLite artifact expires December 10; later reruns require restored split database or fresh baseline. No proprietary binaries are uploaded by this new workflow.

Outputs: allocator_symbols.json, constructors.jsonl.gz, heap_sites.jsonl.gz, field_memory.jsonl.gz, trainer_fields.json, summary.json. Counts describe candidates/analysis operations, not recovered source classes. Original game files unchanged, no auto merge.

## Remaining gates
Precise interprocedural MemorySSA, memory-space distinction, lifetime/escape analysis, allocator wrappers, relocation/RELRO vtables, fixed-point return/heap summaries and UI event mapping remain unresolved. A complete training ID lifecycle claim requires real evidence for upper callbacks, creation screen, field write and persistence.
