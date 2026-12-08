# GSAE V0.17 — game-clear flag and second identity request

## Verified flag identity
Raw resource v1.3.2/1/bin/flagwork/system_flags.tbl (12,034 bytes, SHA256 31a61ec51bef3b7db66e55d8062c6519bce5a113f2ed9ecc3c72ce5105a73fe5) has the little-endian key at file offset 6235 and ASCII name at 6245. Parsed resource Unpack/v1.3.2/parsed/bin/flagwork/system_flags.tbl.json (SHA256 78e3cf740993a6f937546ea2e2ae7e2ad1c20c532e509fc4b87cceb2451b164f) uniquely identifies record 197 of 380 as FSYS_GAME_CLEAR_RIGHT_AFTER = 7B290BCB4A8185B7. Recomputed independently with GF-style 64-bit FNV-1a: offset basis 0xcbf29ce484222645, prime 0x100000001b3; standard FNV basis 0xcbf29ce484222325 gives a3610ed2e057edd7 instead. Name denotes immediately after game clear; not a direct language/ID completion flag. Exact story-event invocation still requires caller evidence.

## Actual scan
[Run 47976574470](https://github.com/969981/SWSH_Resources/actions/runs/47976574470) both editions success; [59 synthetic tests](https://github.com/969981/SWSH_Resources/actions/runs/47976595271) passed. Downloaded both ZIPs and verified every SHA256SUMS record. Sword/Shield executable words 6554572/6554608, four exact materialization sequences per edition (bounded MOVZ/MOVK/MOVN scan, with intervening register/control checks), zero data literal matches in nonexecutables. 953/953 Sword AMX raw code and initialized data expansion, zero expansion errors and zero exact 64-bit cell or contiguous ASCII name matches; prior V0.10 full instruction report independently re-read, 953/953 and zero direct operand matches. Not proof against computed, indirect or indexed access; same Sword RomFS used for Shield ELF. Original hashes verified.

All addresses Ghidra VA (subtract 0x100000 for Main RVA).
| Operation | Sword owner | Sword call PC | Shield call PC |
|---|---|---|---|
| query | 00d86c60 | 00d8703c | 00d8703c |
| clear | 00d86c60 | 00d870ec | 00d870ec |
| set | 00ee02d0 | 00ee039c | 00ee03cc |
| set | 00ee02d0 | 00ee04b0 | 00ee04e0 |
| clear | 00ee0c70 | 00ee0cd8 | 00ee0d08 |
| clear | 00ee0c70 | 00ee0d14 | 00ee0d44 |

Four materializations: Sword 00d8700c..18 (X21), 00ee0388..94 (X1), 00ee049c..a8 (X1), 00ee0ca8..b4 (X20); Shield first same, other three +0x30. First owner also has alternate branch query/clear call paths noted in V0.16 (query/clear in same owner outside first bounded window); this table is the six calls actually reviewed in V0.17 first-run windows, not an exhaustive list of all callers. Sword API 01510f00 query (returns false for absent node), 01511030 set byte at node+0x18=1, 01511120 clear byte=0; Shield +0x30. Confirmed explicit X1 key argument and native call bytes. Two new owner C files absent from baseline Ghidra exports; raw FDE body follow-up run 47976837774. Both set calls in one owner are alternate paths, not two observed sets.

## Request model and limits
State16 00d86fa4 starts request=0; 00d8703c queries named game-clear flag, true path 00d87070 sets request1 and 00d870ec clears flag. False path 00d8728c checks LoadResult 2/3, 00d872e0 writes1; otherwise 00d87970 writes0; shared request submission 00d87bd8, copied to second object+0x90 at 00d8ab94. Conditional model request=flag||load in {2,3}. Normal clean new game with no prior clear would be expected to have flag false and if load result remains4 then request0; this is a high-priority testable prediction, not actual runtime observation. Need verify fresh system-flag map default and path to State16, context+562 status and scheduler; no claim second generation necessarily executes. Second object State2 with selector0 and flag previously zero can generate again, overriding earlier value. Since flag concerns post-clear, it is not evidence that role confirmation prevents this. Final save ID equality UNKNOWN.

Artifacts [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47976574470/artifacts/16130288681), [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47976574470/artifacts/16130408291). Source game_clear_flag_audit.py, test_gsae_v17.py, gsae-game-clear.yml. No original assets changed, PR #6 unmerged.
