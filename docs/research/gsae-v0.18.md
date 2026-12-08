# GSAE V0.18 — ID32 lifecycle runtime capture (NOT RUN ON GAME)

## Goal and status
V0.17 identified FSYS_GAME_CLEAR_RIGHT_AFTER and conditional Request=0 for flag false/non-2/3 load result. Static evidence permits a second ID generation after role creation but cannot demonstrate it actually happens in clean new game. No running Switch emulator/game or attached ARM64 GDB target was available in this work environment. **Actual game sessions = 0; observed RNG calls = 0 (no observations, not zero in game); actual ID32 write count = UNKNOWN.** This phase implements read-only capture and validation, not a substitute for actual runtime execution.

## Probe verification and scope
Original V0.13/V0.14/V0.15/V0.16/V0.17 final Sword/Shield ZIPs re-read with SHA256SUMS checks. Manifest runtime_id_trace.py has 22 exact native four-byte probes per edition, 5 core / 22 full. Independent ELF validation workflow gsae-id-runtime.yml run [47980520077](https://github.com/969981/SWSH_Resources/actions/runs/47980520077). Synthetic [47980455401](https://github.com/969981/SWSH_Resources/actions/runs/47980455401) 69 tests passed, including ten new tests for two writes, one observed write not exclusive, equal random values, different object, wrong opcode, wrong after-state, truncated log, missing CSPRNG, absent UI marker, dual-edition manifest. These are synthetic tests, no game/emulator run.

Main RVA = Ghidra VA minus 0x100000. Use independently confirmed actual main module base (not NSO file offset, not ELF VA).
| Event | Sword RVA | Shield RVA |
|---|---|---|
| generator | f06f50 | f06f80 |
| RNG call / return | f06f98 / f06f9c | f06fc8 / f06fcc |
| setter pre/post | 1424cf0 / 1424cf4 | 1424d20 / 1424d24 |
| State16 request | c87bd8 | c87bd8 |
| second selector copy | c8ab94 | c8ab94 |
| context read/write | c8ae48 / c8afb8 | same |
| second handler | c8b560 | same |
| reset / read / serialize | 1424830 / 1424a60 / 1424af0 | 1424860 / 1424a90 / 1424b20 |
| file write / commit pre/post | 5e81c0 / 5e5dd4 / 5e5dd8 | same |

Generator entry LR minus 4 minus main base identifies first caller c87f18/c87f4c or second c8b5a4/c8b5cc; other callers are labeled other. Setter pre reads X0+100 (old), W1 (candidate); setter post reads X0+100 after STR and before RET; LR must equal return from generator BL, and both events match same thread and pointer. Full profile also observes RNG size4 and output [SP+8], checks output equals actual stored uint32. Both stages may generate the same value by chance; report two writes same value separately. Same address alone is not proof of same allocation lifetime. Core profile observes generator and setter, not actual RNG call boundary.

## Local run (Ryujinx or compatible ARM64 GDB stub)
Use a legal personal game copy, v1.3.2, a fresh separate emulator user/profile with no prior save, no code mods or cheats. Do not delete or overwrite existing personal saves. Pause before initial game startup/identity generation if the emulator supports it; if attach is later, label partial capture. Connect configured debugger endpoint, verify main base from emulator's actual module map. Requires GDB with Python and hardware breakpoint support; no stub compatibility test has been performed. Five hardware breakpoints may be unsupported, full22 may exceed available resources. Do not silently switch to software breakpoints; they may alter guest instruction memory. Abort and report insertion failure if GDB rejects. Debugger pauses affect timing. 
From GDB after connection (replace paths and base with actual values):
```
python import sys; sys.path.insert(0, r"D:/SWSH_Resources/tools/gsae")
source D:/SWSH_Resources/scripts/swsh_id32_gdb_capture.py
gsae-id-start sword 0xACTUAL_MAIN_BASE D:/SWSH_Resources/v1.3.2/0/sword_main.elf D:/Logs/sword-new-01.jsonl core fresh-01
gsae-id-mark before_first_startup
continue
```
Use full instead of core only if stub can insert all 22. Capture validates local ELF SHA and live instructions before requesting any hardware probes, refuses existing logfile. Does not write game memory, set game registers, inject code or issue game save operations. At visible language choice, interrupt via GDB and mark language_visible; resume. After confirming character, pause and mark role_confirmed (record the actual visible scene; second generator entry auto-stops before its writes, so if already confirmed, mark then). Do not mark a screen that wasn't observed. Continue until first save UI and mark first_save_visible; end capture after first save and normal game pause. 
```
gsae-id-mark language_visible
continue
# after real confirmation or automatic second-generator stop
gsae-id-mark role_confirmed
continue
# after visible first save
gsae-id-mark first_save_visible
gsae-id-end
```
Commands above are individual interactive checkpoints, NOT one batch command. If hardware insertion or memory read fails, stop and report; close logfile using gsae-id-end if session exists. Independent first-save reread must use actual saved main from this fresh profile and PKHeX MyStatus key 0xf25c070e raw ID32 at +0xa0, keep original save hash locally. Manual save_reread mark only reads runtime memory and is NOT evidence of disk reread. Do not share save or personal OT unnecessarily.
Offline:
```
python tools/gsae/runtime_id_trace.py D:/Logs/sword-new-01.jsonl --out D:/Logs/sword-new-01-report.json
```
Repeat fresh profile Sword and Shield, ideally >=3 runs each, no modifications during capture. Optional control: continue an existing unmodified save. Keep sequence and screenshot/scene notes; one observed trace can prove an occurrence, not all possible starts. If actual traces collected, document environment, build, timing, complete coverage and evidence hashes.

## Verdicts and limitations
TWO_WRITES_CHANGED_AFTER_MANUAL_UI_MARKS: two source-classified observed setter pre/post pairs, same pointer, second old equals first value, new differs, manual language and role marks in order. Marker is human observation, not renderer state proof. TWO_WRITES_CHANGED_SAME_STATUS: same write proof without UI chronology. TWO_WRITES_SAME_VALUE: two observed writes but equal result. ONE_OBSERVED_WRITE_NOT_EXCLUSIVE: one observation only; never interpret as proof no other write. NO_MATCHING_PAIR or INCOMPLETE_OR_INVALID: no definitive conclusion. Source synthetic stays synthetic even if verdict positive. Log authenticity not cryptographically attested. Uninstrumented bulk copies/alias writes, allocation replacement, missed hardware stops, and final disk persistence remain unresolved. Runtime conclusion remains UNKNOWN until real logs are available.
Original assets unchanged; PR #6 remains unmerged.

## Final static acceptance
[Run 47980520077](https://github.com/969981/SWSH_Resources/actions/runs/47980520077) both editions success; 22/22 exact four-byte native probes verified against original ELF SHA, 44/44 total. Both artifact ZIPs downloaded and SHA256SUMS checked: [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47980520077/artifacts/16132531800), [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47980520077/artifacts/16130874308). Report source STATIC_ELF_ONLY, runtime_observed=false. Capture script syntax check passed; actual GDB target insertion, register reads, timing and runtime capture not tested. 69 synthetic tests passed, actual game runs 0. Runtime conclusion remains UNKNOWN.

## Follow-up: second-generation scene boundary (static Sword audit)
Rechecked V0.11/V0.13/V0.15 Sword artifact ZIP SHA256SUMS. First State2 00d86dd0 calls 0101b5e0 (returns nested pointer+108 !=0); true waits, false calls 01508e40 (loads common/boxname.dat and initializes box names), then writes State16 at 00d87aec. State16 submits second object at 00d87bd8. Second State0 clear-flag path invokes 00d8b470 -> 015c7f10, which loads bin/script/param/script_id/script_id_record.bin (015c840c, call 015c8430), calls 00f4cce0 for field_trade resources, and loads bin/script_event_data/poke_memory.prmb (015c86dc, call 015c870c, object+238 store 015c872c). State1 00d8b4d0 -> 015c87f0 waits for resource readiness, including object+238 resource byte+170 and 01564020/014bc9b0/00f4cfe0. State2 00d8af98 calls second handler, selector0 leads to 00d8b5a4 or 00d8b5cc BL generator; generator writes via setter 01524cf0 (Sword), before context completion byte is set 00d8afb8. This is evidence of post-player-creation script/resource initialization, not proof of a specific rendered frame, autosave notice or intro movie. Exact second write Main RVA Sword 1424cf0 / Shield 1424d20; LR at generator from c8b5a8/c8b5d0 identifies second stage. Runtime remains UNKNOWN. No new live game test.
