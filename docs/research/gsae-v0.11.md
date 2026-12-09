# GSAE V0.11 — load worker execution and upper state-machine recovery

## Verified source and runs
- V0.10 run [47789609665](https://github.com/969981/SWSH_Resources/actions/runs/47789609665) both editions successful; Sword AMX 953/953 complete, 1599671 instructions, 126490 native calls, 513 import IDs, 32 registry pair candidates, 10106 matched static call sites; same Sword scripts used for both ELF audits.
- V0.11 [47821943286](https://github.com/969981/SWSH_Resources/actions/runs/47821943286) both editions successful. [43 tests](https://github.com/969981/SWSH_Resources/actions/runs/47821991153) pass. Sword [artifact](https://github.com/969981/SWSH_Resources/actions/runs/47821943286/artifacts/16059308960), Shield [artifact](https://github.com/969981/SWSH_Resources/actions/runs/47821943286/artifacts/16059983250). Sword ZIP read directly and SHA256SUMS verified.
- Original game assets unchanged. Addresses below Ghidra VA unless noted, main RVA=VA-0x100000.

## Missing upper function
Three raw BL instructions 00d86cb8/00d86e7c/00d87194 independently verified against ELF and original SQLite in both editions; all contained in the same FDE range [00d86c60,00d87d74). This function was not in Ghidra function catalog, explaining zero call graph results. W1 values 0/1/0 respectively. FDE range is unwind evidence, not a proof of complete CFG. The two other dispatch incoming references are 022275e4 fde_table_entry and 024122c0 dword FE975AC0 (signed relative offset -> 00d87d80). Neither is proven callback.
Upper function entry reads this+0x68, tests <=17, uses signed 32-bit jump table at 0215ff04, branches via x8. This is an 18-index state dispatcher, distinct from LoadResult at this+0x94. Upper function has a data pointer reference at 0264d6a8 (Sword original DB); the two other references are FDE and relative dword. Actual vtable ownership and runtime invocation not proven.
- At 00d86cb8 dispatch(flag=0), then checks result==5; if equal writes upper state 14 at +0x68.
- At 00d86e7c dispatch(flag=1), reads saved this+0x1f8 and current Status ID32 via getter.
- At 00d87194 dispatch(flag=0), checks (result|1)==3; if true writes upper state 5. Before call checks FUN_0101b5e0 result bit0 (Sword; getter checks nested pointer nonzero). 
No UI screen label established. FDE audit readelf reported 108719 unique range pairs per edition, not a count of source functions. Follow-up jump-table extraction added to load_worker_audit.py with exact baseline DB hashes and verified prelude; see latest gsae-worker.yml run.

## Thread entry and two levels of loaders (Sword)
PTR_LAB_02715310 resolves 006d0600. Native instruction 006d0624 BLR x8 calls vptr+0x40; outer vptr is table base+0x10, table base+0x50 resolves 01560870; inner worker table base+0x50 resolves 01561710. Thread loops until worker+0x2f8 bit0 set, then 006d063c STLRB sets worker+0x2fa to 1. Native bodies for generic entry and inner worker absent from prior Ghidra C; exact FDE/native instructions extracted. Outer worker constructor FUN_01560d50 initializes +0x350=1 at 01560e6c, accumulator +0x378=0. Outer execution FUN_01560870 writes +0x350 from +0x378 at 01560aa0 under mutex +0x358.
The outer worker runs two load hashdb operations sequentially. FUN_01560eb0 selects main (request !=2) or backup (request==2) for first, poke_trade for second; also handles save directory prefixes. FUN_0155af50 allocates 0x360 and starts "load hashdb". FUN_015616d0 reads inner result +0x338 under mutex +0x340.
Inner worker 01561710 checks FUN_006e5970(path)==1; that function checks path descriptor and nn::fs::GetEntryType, returns 0 on error/invalid, otherwise 1 for entry type 1 and 2 for entry type 0. If check !=1, result 4. Else calls FUN_01559bf0; bit0 true ->2, false ->5. FUN_01559bf0 obtains data, computes a 32-byte digest and compares trailer, calls FUN_0155a030 only on match; returns its bit0, or zero on failed acquisition or mismatch. So 5 is a broad failure, not uniquely corrupt save; 4 includes absent/inaccessible/wrong entry type, not uniquely new save. All three result values written at native 01561780 STR W8,[X19,#0x338]. Inner calls FUN_006d0650 to set +0x2f8=1.
Outer algorithm: a=first load result; if a==2 and unsigned byte from FUN_01532a50 < constant 3 (FUN_01532a40), set a=3. b=second result; if b==4 invoke FUN_0155b3d0 then b=2. Final signed max(0,a,b) published +0x350. The byte read from a hashdb field is a format/version-like candidate, not yet independently identified. Successful completed normal inner paths yield final 2/3/4/5, not initial 1; 0 still possible outer setup/read failure path. Result 2/3 selects existing-profile branch; 4/5 can select generator branch, but caller can treat 5 as upper state14. This is static local control flow, not recommendation to alter save.
Shield worker correspondence not independently audited in this version (Sword-only worker anchors); common upper BL/FDE verified both. No UI screen timing or first persistence proof yet.

## Reproduction and limits
tools/gsae/load_worker_audit.py uses original DB and ELF, readelf FDE and raw relocation targets including entries omitted by Ghidra. Tests verify BL decode, signed relative offset, FDE parse, result merge. V0.11 second run adds 18-state table extraction. No full AMX symbolic interpreter or save serialization trace. Next priority: map 18 states to branch targets, prove upper pointer table ownership, identify version-like hash field and connect player-select UI assets and save-write functions.

## V0.11 第二次验收：18 项上层状态跳转表

[Run 47822342462](https://github.com/969981/SWSH_Resources/actions/runs/47822342462) 剑盾全部成功，43项测试通过。验证原始 SQLite SHA、ELF SHA、跳表前导指令，18/18 目标均位于 FDE 范围内，两版地址完全相同。Ghidra VA：

| State | Target |
|---:|---|
| 0 | 00d86cb0 |
| 1 | 00d86edc |
| 2 | 00d86dcc |
| 3 | 00d87108 |
| 4 | 00d871ac |
| 5 | 00d86f40 |
| 6 | 00d87228 |
| 7 | 00d86e74 |
| 8 | 00d871c8 |
| 9 | 00d86da0 |
| 10 | 00d86e1c |
| 11 | 00d87180 |
| 12 | 00d86d48 |
| 13 | 00d86ecc |
| 14 | 00d86cec |
| 15 | 00d87c7c |
| 16 | 00d86fa4 |
| 17 | 00d87c14 |

三处身份分发调用分别位于 case 0、7、11 的入口代码；0/11传0（请求1，main），7传1（请求2，backup）。case 0 遇 LoadResult==5 写上层状态14；case 11 前置等待条件不满足时才调用，LoadResult为2/3时写上层状态5。尚未给这18个状态命名为具体UI画面。新产物：[Sword](https://github.com/969981/SWSH_Resources/actions/runs/47822342462/artifacts/16059269125) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47822342462/artifacts/16059549766)。
