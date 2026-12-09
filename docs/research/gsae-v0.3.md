# GSAE V0.3 — exact body and interprocedural analysis

Continues PR #6 and the V0.2 baseline. No changes to original game assets.

- Ghidra exporter now emits exact recovered function address ranges, native call/jump references and unresolved indirect callsites (including functions whose decompilation fails), plus HighParam slot indices for SSA varnodes.
- semantic.py evaluates bounded finite constant sets through COPY, CAST, zero extension, pointer arithmetic and MULTIEQUAL; maps candidate destinations to known function entries. Loads, unsupported ops, cycles and missing inputs remain unresolved. It maps actual argument slots to exported formal input varnodes; this is a decompiler-inferred candidate, not a proven ABI or dynamic call.
- aggregate.py verifies all eight partition entry lists and status counts for an edition; joins actual/formal slots across partitions; emits exact-body direct call graph plus explicitly marked tail/indirect candidates, and trainer dispatch/setter reverse traversal.
- Full workflow uses baseline run 42771375134's verified SQLite and Ghidra archives; two editions x eight disjoint partitions, at most four parallel jobs. Each partition records every attempted entry status and output digests. Source artifacts expire December 10 2026; reruns after expiration require restoring checked-in split files or a fresh baseline.
- Artifacts contain derived analysis only, not original game binaries. Upload can fail if quota is exhausted. No complete export claim until all partitions and coverage are verified.

## Full run
Workflow: .github/workflows/gsae-full.yml. Push of that workflow on the feature branch starts the matrix; manual dispatch available once workflow is registered on default branch. The current run uses the commit containing the workflow, not later commits.

After downloading all partition artifacts into distinct directories named GSAE-sword-0 ... GSAE-shield-7:

    python tools/gsae/aggregate.py --root artifacts/gsae-download --game sword --out artifacts/gsae/sword-global
    python tools/gsae/aggregate.py --root artifacts/gsae-download --game shield --out artifacts/gsae/shield-global

The aggregate stage currently runs locally after downloading artifacts; it is not part of the launched matrix. Run synthetic tests separately with:
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

## Remaining limitations
Native instruction ownership is exact relative to the recovered Ghidra body, not original source ground truth. Full indirect call target completeness, relocation-aware immutable memory, virtual table/object provenance, return propagation, Memory SSA, actual path feasibility, UI callback binding and AMX Native mapping remain unresolved. Trainer generation screen and persistence remain UNKNOWN.
