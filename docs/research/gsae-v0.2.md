# GSAE V0.1–V0.2 — Game Semantic Analysis Engine

Scope: Sword/Shield v1.3.2 trainer identity lifecycle; read-only static evidence.
Baseline Ghidra run 42771375134; existing exporter SWSHExportPcodeSSA.java (Ghidra 12.2).
Do not modify or publish original game binaries or large generated analysis artifacts.

## Implemented
- Full discovered nonexternal function entry inventory, deterministic hashed shards.
- Bidirectional direct-call/reference graph, candidate tail edges, bounded traversal with truncation marker.
- Function-scoped SSA def-use backward slice; caller-side argument extraction at actual call sites.
- UI message-table 64-bit little-endian literal scan with source SHA and file offsets. Literal hits are candidates only.
- Sequential full P-code/CFG/SSA export driver with per-shard status and coverage audit.
- Synthetic unit tests.

## Reproduce locally
Restore the existing native project and SQLite via tools/ghidra/swsh_restore_split.py (see swsh-ghidra-full-analysis.md). Use separate restored paths for Sword and Shield.

```bash
python tools/gsae/gsae.py --db /tmp/sword/sword.sqlite --out artifacts/gsae/sword-plan plan --shard-size 500
python tools/gsae/export_all.py --headless /opt/ghidra/support/analyzeHeadless --project-dir /tmp/sword/project --project SWSH_sword --game sword --plan artifacts/gsae/sword-plan --out artifacts/gsae/sword-pcode
python tools/gsae/gsae.py --db /tmp/sword/sword.sqlite --out artifacts/gsae/sword-case case --game sword --elf v1.3.2/0/sword_main.elf --resource Unpack/v1.3.2/parsed/bin/message/Simp_Chinese/common/player_select.tbl.json --resource Unpack/v1.3.2/parsed/bin/message/Simp_Chinese/common/language_select.tbl.json
python -m unittest discover -s tests -p test_gsae.py -v
```

For SSA evidence append repeated --pcode <shard/sword_pcode_ops.tsv> options to the case command; include all relevant shards. Use a new output directory for each invocation. For Shield replace sword with shield and use the matching independent restored database/project/ELF.

## Trainer lifecycle evidence gates
| Gate | Evidence | Status at implementation |
|---|---|---|
| ID32 write | Sword 01524cf0, Shield 01524d20 Ghidra VA | existing static evidence |
| RNG generator | Sword 01006f50, Shield 01006f80 | existing static evidence |
| Dispatch | 00d87d80 both | existing static evidence |
| Caller graph | exact reference PCs, candidate containing functions | tool implemented, actual run pending |
| Full SSA | all planned entries represented by status rows; failures visible | export driver implemented, full run pending |
| Argument data flow | local SSA and caller argument evidence | partial, formal binding unresolved |
| UI | message Hash file offsets | candidate only |
| AMX native registration / callback and save serialization | exact control and memory data flow | unknown |
| First creation screen and persistence | static proof or runtime trace | unknown |

The envelope of a Ghidra function can include gaps; ownership is not confirmed by interval containment. Indirect calls, parameter/return bindings, Memory SSA, AMX Native registration and path feasibility remain future work. No complete lifecycle claim may be based on call reachability or a raw hash match alone.

Acceptance: every discovered internal entry attempted; explicit per-function status, output hashes and failures; reverse and forward edges preserve reference PCs; no guessed UI-to-function links. Full runtime behavior remains unobserved. Synthetic tests are separate from game-data validation.
