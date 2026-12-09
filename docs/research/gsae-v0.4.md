# GSAE V0.4 — object origins, return binding and memory def/use

Continues PR #6. Source is the V0.3 matrix run 47773593186. No original ELF/NSO/RomFS changes.

## Implemented

- Symbolic origins: (kind, base, byte offset), with formal slot, stack-space candidate, constant and call-result site. Pointer arithmetic, COPY/CAST and MULTIEQUAL propagation is bounded; unresolved paths remain UNKNOWN. Call results are not assumed allocations.
- May-alias query by byte range for the same symbolic root; different formal roots may alias. This does not prove two unrelated object identities.
- CFG may-reaching memory definition graph: STORE definitions, unknown CALL/CALLIND/CALLOTHER clobbers, LOAD uses and join/phi candidates; loops iterate to a bounded fixed point. Unknown entry memory and truncation sentinels retained. No strong kills, precise MemorySSA or memory-space/escape disambiguation yet.
- Vtable candidates: only read-only, non-executable file-backed ELF PT_LOAD data, two or more consecutive known function pointers, linked to a STORE of the table address. Ghidra VA is mapped using the known 0x100000 image-base shift. Unapplied relocations, RELRO and unresolved runtime pointers are not handled. Local LOAD/field-offset/LOAD/CALLIND chain can emit a candidate when a matching symbolic vptr store is among may-reaching definitions.
- Return propagation: collect RETURN SSA values across all supplied partitions; one-level substitution of formal-root-plus-offset and constant return expressions into caller actual values. Emit caller output to callee return evidence. Recursion, multi-hop fixed point and ABI verification remain future work.
- Streaming per-function analysis with source artifact hashes, edition/partition coverage and immutable ELF SHA checks. Full input coverage required by default.

## Reproduce
Download the eight V0.3 artifacts per edition in directories GSAE-sword-0 through GSAE-sword-7 (or shield).
Run:
    python tools/gsae/object_analysis.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --out artifacts/gsae/sword-objects
    python tools/gsae/aggregate.py --root artifacts/gsae-download --game sword --out artifacts/gsae/sword-graph
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

Outputs: object_memory.jsonl.gz, return_summaries.json, return_bindings.jsonl.gz, trainer_object_evidence.json, summary.json; existing aggregate writes exact_graph, formal_bindings and trainer_graph.
The V0.4 workflow gsae-objects.yml launches Sword on the feature-branch workflow commit. Shield manual run requires eight complete source artifacts and workflow registration on default branch; rerun before source artifacts expire. Derived artifacts use seven-day retention. No auto-merge or master publication.

## Acceptance boundary
Synthetic fixtures cover formal offsets, one-hop return substitution, alias ranges, memory join/clobber/backedge, raw readonly pointer run and local virtual call chain. Real game analysis is a separate workflow, not proven by synthetic CI. Counts are candidates, not confirmed object types or dynamic call targets. Trainer generation UI, AMX callback relationship and save persistence are still unknown. Next stage: relocation-aware tables, allocation/constructor summaries, escape analysis, region-sensitive memory versions with strong updates and interprocedural return fixed point.
