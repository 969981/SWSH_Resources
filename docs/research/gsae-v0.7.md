# GSAE V0.7 — joint SSA, heap fields and trainer identity evidence

Continues PR #6; immutable game assets remain unchanged. V0.6 run 47778547787 completed both editions: each parsed 116551 relocations, 4258 unresolved and 3711 consecutive relocation-backed pointer runs. No store-linked vptr tables or allocator wrapper candidates; summary solve did not converge at 12 rounds, so every function summary is marked unknown. V0.7 deliberately does not claim to have fixed these gaps.

## Implementation
- Function-scoped SSA nodes, actual/formal and return bindings, callsite context labels, explicit unknown call nodes.
- Local STORE/LOAD value/address edges and reaching-definition candidates from V0.5 field analysis, retaining unknown memory definitions. Distinguish pointer addition from dereference in symbolic member paths, bounded to eight steps.
- Direct heap actual/formal field binding and candidate STORE-to-LOAD edges for matching allocation site, byte offset and width; cap per-cell Cartesian products and count truncation. No temporal ordering or concrete object identity guarantee.
- SQLite graph index and bounded bidirectional slices of trainer setter, setter input parameter and getter return. Focus report includes dispatch/generator/setter/getter/display getter fields. Does not establish setter/getter runtime alias identity, save serialization or UI timing. Callsite context labels retained but traversal is not balanced-call context-sensitive.
- Optional SHA-verified V0.6 wrapper metadata; baseline ELF and SQLite hashes, all eight source partition hashes and inventories checked for each edition.

## Reproduce
    python tools/gsae/joint_analysis.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --db /tmp/sword/sword.sqlite --out artifacts/gsae/sword-joint
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

Use --v06 <verified lifecycle output directory> optionally. Workflow gsae-joint.yml runs both editions using baseline artifacts and V0.3 partitions; source artifacts have finite retention. Outputs: semantic_graph.sqlite (gzip in workflow), fields.jsonl.gz, heap_memory.jsonl.gz, heap_members.json, trainer_joint.json, summary.json. Derived output only, seven-day retention.

## Acceptance
Synthetic cases cover ADD/DEREF, actual/formal/return edges, local memory reaching definitions, graph traversal and direct caller-to-heap-cell binding. Real run 47779671535 queued at submission. Trainer allocation/initialization, exact profile identity, serialization and UI remain unknown. Next stage should audit actual slices, fix Ghidra address-valued varnode interpretation and vptr store linkage, implement balanced callsite slicing and path-sensitive heap memory versions rather than treating candidate edges as proof.
