# GSAE V0.10 — dispatcher xrefs and asynchronous load-result source

## Prior result correction
Directly downloaded Sword V0.9 artifact 16043591069, inspected audit/trainer_state_constraints.json. Its five incoming references to Ghidra VA 00d87d80 are:
| Ghidra VA | Main RVA | Reference type | is_call | is_data |
|---|---|---|---|---|
| 00d86cb8 | c86cb8 | UNCONDITIONAL_CALL | 1 | 0 |
| 00d86e7c | c86e7c | UNCONDITIONAL_CALL | 1 | 0 |
| 00d87194 | c87194 | UNCONDITIONAL_CALL | 1 | 0 |
| 022275e4 | 21275e4 | INDIRECTION | 0 | 0 |
| 024122c0 | 23122c0 | DATA | 0 | 1 |

This contradicts the previous graph's zero direct caller count. Raw reference classification alone does not establish BL instruction bytes or exact body ownership; audit these independently. Do not interpret zero graph result as no caller. Native registration candidate pairs from same artifact include SoundPostEvent 015745b0, EvCameraStart 0157e910, EvCameraEnd 0157e940, EvCameraMove 0157e9d0, EnableFieldObjectLookAtFieldObject_ 01589350; no generator path proven.

## Actual Sword source evidence
Original Ghidra 12.2 run 42771375134, SHA unchanged. All addresses below Ghidra VA.
- FUN_0153d5a0 calls FUN_0153d060; if result bit0 zero returns 0; otherwise manages task +0x138 under manager mutex +0x158, starts/waits for matching request, retrieves result with FUN_015607c0. If task disappears or request mismatches at result retrieval, returns 0. After completion cleanup clears task. This is a load result, not a proven UI enum.
- FUN_0153d060 allocates 0x10-byte wrapper via allocator virtual slot +0x10; wrapper stored in manager+0x138. FUN_01560720 writes request at wrapper+0 and worker pointer at +8.
- FUN_01560d50 allocates 0x380 bytes with alignment 8; worker+0x2fc=request; sets three pointers from PTR_DAT_0272aeb0 +0x10/+0x70/+0xa0; worker+0x350 initialized to 1, mutex +0x358, +0x378 initialized zero.
- FUN_01560780 invokes FUN_006d0560 with thread name "load process"; FUN_006d0560 clears worker+0x2f8/2f9/2fa and calls nn::os::CreateThread/StartThread using PTR_LAB_02715310.
- FUN_015607a0 reads worker+0x2fa bit0; FUN_015607c0 reads worker+0x350 with mutex. Worker return paths and actual result writes require further audit.
- State 0: explicitly produced on task setup failure or task/request mismatch (also default result getter when worker null); not a unique business meaning. State 1: worker initial result, final meaning not yet known. 2/3: existing-profile branch; 4: auxiliary callbacks then generator branch. Do not label 2/3 load success or 4 corrupt save without worker evidence.

## Implementation
state_audit.py verifies ELF, SQLite and all eight source partitions; records raw xrefs, exact recovered body owners, instruction windows and defined-data preview; checks raw pointer literal hits; attempts resolve worker table pointer and extracts focused C, candidate field writes; enumerates every checked-in Sword AMX file with explicit decoder errors and maps candidate registry name/function pairs against all imported identifiers. Shield uses same Sword script resources; worker anchors only Sword until independent matching.
Workflow [47789609665](https://github.com/969981/SWSH_Resources/actions/runs/47789609665) executes both editions; actual results pending at initial commit. No complete symbolic VM execution, indirect call proof or save serialization proof. User-facing screen timing remains UNKNOWN. No original files changed. 
