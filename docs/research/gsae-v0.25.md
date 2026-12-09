# GSAE V0.25 — joint lifecycle runtime evidence protocol

## Status and acceptance

V0.24 final artifacts Sword 16239200957 and Shield 16238805464 reopened; all SHA256SUMS records verified. New staged collector scripts/swsh_joint_lifecycle_gdb.py and offline verifier tools/gsae/joint_lifecycle_trace.py, with tests/test_gsae_v25.py and .github/workflows/gsae-joint-lifecycle.yml.

[Run 48246883600](https://github.com/969981/SWSH_Resources/actions/runs/48246883600) both editions success: 100/100 accumulated synthetic tests per edition (16 new V0.25 test methods), GDB Python source compiles, 18 ordered checkpoints at 13 unique instruction addresses match both original v1.3.2 ELF files. Sword 40065128 bytes SHA256 4eaf6667a06d385db243b11f99207bbd3be293d58bfc6d55a355691333c81f43; Shield 40065272 bytes SHA256 a6045f506af68254a434cc9c33658d5ec3171d18c55b0122b44fc645c347812a. Downloaded both [Sword probe manifest](https://github.com/969981/SWSH_Resources/actions/runs/48246883600/artifacts/16256653620) and [Shield probe manifest](https://github.com/969981/SWSH_Resources/actions/runs/48246883600/artifacts/16256024175), verified SHA256SUMS. These artifacts are static manifests, NOT runtime traces. No emulator or GDB remote target attached, actual game observations = 0. GDB adapter syntax validated, not real target integration-tested; hardware breakpoint/watchpoint availability is unverified. V0.24 static conclusion remains CONDITIONAL_ONLY. Original game inputs unchanged; Draft PR #6 not merged.

## Protocol

Use a separate, clean profile/save environment with matching v1.3.2 game code. Do not delete or modify personal saves. Attach and stop before the first load-result store. Determine actual loaded MainBase from the debugger; the ELF Ghidra VA base is 0x100000, not the runtime MainBase. Commands below use actual MainBase supplied by operator. Collector verifies local original ELF SHA and 4 guest instruction bytes at every declared probe before logging. Requires GDB Python, AArch64 register naming, all-stop target, hardware execution breakpoint support; no guest writes or injected calls. No assumption of hardware support based on successful static CI.

Ordered checkpoints (all Main RVA, Shield adds 0x30 ONLY to the five generator/RNG/Setter addresses):

| Stage | Sword RVA | Recorded values |
|---|---|---|
| load_store | C87DC4 | upper X19, state at +68, W0 LoadResult before store |
| first_generator | F06F50 | X0 Context and LR phase |
| first_rng_before | F06F98 | X0 buffer, X1 length |
| first_rng_after | F06F9C | SP+8 buffer, uint32 RNG value |
| first_setter_before | 1424CF0 | X0 Status, old ID32, W1 value, LR |
| first_setter_after | 1424CF4 | X0 Status, observed post-store ID32 |
| flag_decision | C87068 | W23 bit0 actual decision, upper X19/state/load |
| request | C87BD8 | X19 upper, X1 request pointer, request and LoadResult |
| selector_before | C8AB94 | X19 request pointer, X20 secondary object, W8 |
| selector_after | C8AB98 | X20 secondary, actual memory +90 |
| context_gate | C8AE54 | W22 actual byte read at C8AE48; X21-48 Context, X20 manager, X19 secondary |
| handler | C8B560 | X0 secondary, X1 manager, state+68 and Request+90 |
| second_generator | F06F50 | same generator, independent LR phase |
| second_rng_before | F06F98 | buffer/length |
| second_rng_after | F06F9C | RNG uint32 |
| second_setter_before | 1424CF0 | Status, old/new ID32, LR |
| second_setter_after | 1424CF4 | post-store ID32 |
| context_set_after | C8AFBC | X20-48 Context, observed byte1 after C8AFB8 store |

This is an ordered success-path protocol, not a complete trace of all startup instructions. At Context gate record actual W22 (after LDRB), rather than merely sample the memory before the load. At flag decision record W23 bit0 (both query-return paths converge). Source LR-4-MainBase identifies first generator call C87F18/C87F4C versus second C8B5A4/C8B5CC. Each Setter before/after must match generator return LR (F06FA8 Sword/F06FD8 Shield), same thread, Status pointer, 4-byte RNG value and observed post-state. A second write with equal RNG value is still a second write; distinguish execution from value change.

Each checkpoint independently re-reads:
- Main+2610848 -> manager holder -> manager -> +90 Context -> +562 byte.
- Main+2610798 -> save holder -> SaveManager -> +1E8 MyStatus -> +100 uint32 ID.
Upper object and secondary object independently correlated across their phases. Identity comparisons are address samples, not proof of allocation lifetime. Verify previous ID32 still present before second Setter; final Context byte1 and ID32 agree with second Setter.

## Watch modes

Only one execution breakpoint installed at a time. No simultaneous 18 execution breakpoints required. At first Setter post-store, before resuming guest, optionally install data watches and preserve until second Context gate. At each controlled stop, validate active watchpoint type/enablement and observed values; record watch hits with PC, watched address, width, old/new. If watched value changes without reported stop, fail trace. At gate disarm watches, continue to handler and second Setter. Subsequent flag/identity values are sampled. No claim of continuous monitoring after gate.
- sampled: zero data watchpoints; same values at checkpoints only.
- flag: one hardware write watchpoint at actual Context+562; recommended if supported.
- identity: five hardware write watchpoints (flag, manager holder, manager+90, save holder, SaveManager+1E8). Requires target capacity; many targets cannot support 5. Does not watch GOT slot addresses or allocation/free events. No automatic fallback to software or weaker mode. If creation/insertion fails, close trace and separately run sampled mode with fresh profile.

Hardware watchpoints may miss same-value writes, writes not surfaced by emulator/debug stub, target thread/CPU behavior, or address reuse. A zero-to-one-to-zero change observed during interval is contradictory to invariance even if endpoint values match. GDB PC at watch stop may be after the write. Hardware watchpoint API/insertion and target all-thread semantics need actual integration tests. Do not call raw continue during capture; controlled commands handle stop events; unmanaged stops are recorded as errors. User interrupt is allowed during controlled run to inspect UI and record manual marks; manual UI and fresh-profile assertions are not automated evidence.

## Reproduction

From repository checkout, connect GDB to actual stopped game target using existing emulator/debugger workflow. In GDB:

    source scripts/swsh_joint_lifecycle_gdb.py
    gsae25-start sword <ACTUAL_MAIN_BASE> v1.3.2/0/sword_main.elf fresh-sword.jsonl flag clean-profile-01
    gsae25-run

Use actual hex base, replace sword/ELF for Shield as appropriate. gsae25-run advances stages synchronously, stops after first Setter (arms watchpoints), second Context gate (disarms), second Setter, final Context set, or on watch/interrupt/error. Repeat gsae25-run to continue from each stop while playing normal game in emulator window. gsae25-next advances one stage. Optional gsae25-mark language_visible / role_confirmed / first_save_visible while stopped. If stalled or wrong path, interrupt and gsae25-end; no invented missing events. gsae25-end releases own breakpoints/watchpoints and closes JSONL. Use unique nonexistent log filenames; script refuses overwrite. A clean run can still be incomplete if actual path diverges from protocol.

Offline:

    python tools/gsae/joint_lifecycle_trace.py fresh-sword.jsonl --out fresh-sword-report.json

Independent original ELF manifest check:

    python tools/gsae/joint_lifecycle_trace.py --game sword --elf v1.3.2/0/sword_main.elf

Verifier outputs first/second ID32, changed flag, initial/final load, State16 flag, submitted request, actual Context read and handler request; watch interval metadata, contradiction and error lists. Four outcomes:
- JOINT_GATES_AND_TWO_SETTERS_SAMPLED: complete success-path observation with checkpoint equality, no continuous watch.
- JOINT_GATES_AND_TWO_SETTERS_WATCHED_INTERVAL: complete successful ordered observations, declared watch interval active and no reported watched value change; only applicable within target fidelity limits, not universal proof.
- OBSERVED_MISMATCH_OR_CONTRADICTION: observation differs from normal-path hypotheses (includes partial blocked path if capture otherwise valid).
- INCOMPLETE: missing checkpoints/coverage, failed capture, or unclosed log. Malformed manifest/order/sequence/probe fields rejected with error rather than guessed. Synthetic source remains synthetic even if verdict indicates success.

16 new test methods cover Sword/Shield and 3 profiles, two identical values, transient flag change and restore, object changes, nonzero handler Request, changed LoadResult, true game-clear flag, RNG mismatch, caller mismatch, missing/invalid watch coverage, missing final set, bad bytes/order/sequence, wrong Context at gate. 100 tests total, no game runtime result.

## Remaining evidence and next gate

Run at least one independent clean Sword and Shield session using supported flag watch mode if possible; preserve JSONL, report, emulator/debugger version and target support details. Sampled result may establish two actual writes in a particular execution and sampled gates, but cannot establish uninterrupted flag invariance. Identity mode cannot prove allocation lifetime. Even a valid watched run cannot prove every new game. Save serialization/Commit correlation and independent save reread remain UNKNOWN; V0.18 generic save observations alone do not prove persistence. Do not report actual writes until real capture available.
