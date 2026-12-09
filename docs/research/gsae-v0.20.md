# GSAE V0.20 — role-creation component callbacks and Manager+0x90

## Evidence and acceptance
V0.13 final artifacts Sword 16119078877 / Shield 16119021482 and V0.16 final artifacts Sword 16125306061 / Shield 16125970091 were re-downloaded and every SHA256SUMS entry checked. V0.20 uses original v1.3.2 ELF SHA and FDE-backed Capstone 5.0.3 disassembly, independently for both editions. [Run 48055669978](https://github.com/969981/SWSH_Resources/actions/runs/48055669978) both jobs successful. [Sword](https://github.com/969981/SWSH_Resources/actions/runs/48055669978/artifacts/16165945379) and [Shield](https://github.com/969981/SWSH_Resources/actions/runs/48055669978/artifacts/16165432164) downloaded, all SHA256SUMS verified. [75 synthetic tests](https://github.com/969981/SWSH_Resources/actions/runs/48055712195) passed, three new. No live emulator session. Addresses in this document are Ghidra VA unless explicitly labeled Main RVA; subtract 0x100000 for RVA.

## Four actual component objects
V0.13 scene init 0107fb00 / 0107fb30 passes the exact strings LangSelect, PlayerSelect, Confirm, Entry into their respective wrappers. Factories call shared base 00ff9400 / 00ff9430 then install component-specific three address points (header+10 at object+0, +a8 at object+48, +e8 at object+50). This is verified via actual constructor instructions; not just name strings.
| Component | Sword wrapper | Sword factory | Size | GOT | Header | Primary vptr |
|---|---|---|---|---|---|---|
| LangSelect | 01081a40 | 01081b60 | 600 | 02723f10 | 0266f188 | 0266f198 |
| PlayerSelect | 01081db0 | 01081ed0 | 5e0 | 02723f18 | 0266f288 | 0266f298 |
| Confirm | 01082100 | 01082220 | 5f0 | 02723f20 | 0266ef40 | 0266ef50 |
| Entry | 01082460 | 01082580 | 5d0 | 02723f28 | 0266f070 | 0266f080 |
Shield code addresses +30; GOT and vptr addresses identical. Each primary window contains 17 resolved executable slots (offsets 0..80), 68 slots / 34 unique targets total, all FDE-backed. Secondary interface callbacks not exhaustively recovered. The component this is NOT the 0xcb0 Context.
| Component | Sword primary+40 | Sword primary+50 | Sword primary+78 |
|---|---|---|---|
| LangSelect | 0108b5f0 | 0108bd40 | 0108bed0 |
| PlayerSelect | 0108c130 | 0108c3f0 | 0108c400 |
| Confirm | 0108a6b0 | 0108a8c0 | 0108a910 |
| Entry | 0108b0c0 | 00ffae00 | 0108b0d0 |
Shield counterparts +30; common functions can also shift as shown in artifacts. Do not assign exact official event names or assume +50 always represents a confirmation event. Exact component primary methods reviewed:
- LangSelect+50 compares X2 against multiple 64-bit values, selects one of the component's fields, reads W8 at 0108bec4 then stores W8 to this+5f4 at 0108bec8 (Shield 0108bef8). Not a Context write.
- PlayerSelect+50 0108c3f0 MOV W8,#1, 0108c3f4 STR W8,[X0,#0x5cc], RET. Shield 0108c424 write. Local component event indicator.
- Confirm+50 compares X2 to 4e037850425419da / 4e03795042541b8d, writes 1 or 2 to this+5e8 at 0108a8fc (Shield 0108a92c). Exact yes/no mapping not proven; local component indicator.
- Entry+40 0108b0c0 sets W2=1, W1=0 then tail B to 00ffa290; Shield 0108b0f0 ->00ffa2c0. Entry+50 is shared one-instruction RET (00ffae00 /00ffae30). No direct Context flag store in these reviewed local methods. +78 methods build resource/descriptor outputs; indirect calls unresolved. Existing Ghidra C exports for several methods return 404; rely on original raw FDE instructions rather than fabricate source or button labels.
- Earlier V0.14 Status field writes (gender/appearance) are separate object identity and do not prove complete UI memory effects. Full callback dispatch, local event hash names, post-event effects, and tail calls not fully resolved.

## Manager and global provenance scan
Raw executable page materialization scan: 6554572 Sword / 6554608 Shield 32-bit words. 26646 candidates referencing global GOT page (not exact holder references), 10603 owning FDE entries per edition. Bounded direct BL neighborhood depth2 from scene primary and parent roots: 178 functions, 537 indirect branch sites; graph queue not truncated but depth cap remains. Abstract CFG propagation tracks exact global slot -> holder -> manager -> Context, known fixed offsets and MOV/ADD/SUB, intersections at joins, caller-saved kill. 1400 retained reports, 1552 unresolved argument/other effects per edition, no report step-cap hit. This is witness search, not sound exhaustive may-write analysis: no stack/heap alias recovery, arbitrary bulk-copy ranges, return alias, virtual dispatch closure, tail call closure, or temporal proof. A global holder dereference alone does not prove a specific dynamic lifetime. Initializer X0 explicitly seeded as Manager. Context constructor/setter positive controls from V0.19 not part of this global-root scan.
Both editions yielded exactly two Manager+90 store witnesses, in the previously established initializer:
| Operation | Sword PC | Shield PC |
|---|---|---|
| clear existing context pointer | 0101acac | 0101acdc |
| assign new context pointer | 0101acb8 | 0101ace8 |
Reviewed V0.16 initializer raw/C confirms old pointer is released before clear and new allocated context installed. Thus replacement mechanism EXISTS. Cannot infer it executes again during role creation. Known call from startup 00103be4 to 0101a8a0 (Shield 0101a8d0). Other direct/indirect invocations and manager methods not exhaustively audited.
Global holder stores: 00103b8c installs manager; 0010874c and 001087cc clear holder (both editions); exact lifecycle/cleanup callers still unknown. Zero Context+562 store witnesses in this bounded global provenance scan; not proof of no intervening write. No new confirmed nonzero write before second State0. No confirmed UI path replacing Manager+90. Actual unchanged Context and flag remain UNKNOWN.

## Next gates
Recover event hash identifiers and consumer methods for UI local fields +5f4/+5cc/+5e8, add indirect/tail call resolution and stack/heap alias propagation; trace manager initializer and holder-clear callers and destructor paths. In runtime independently watch holder, Manager+90 pointer and original Context+562 from first setter through second State0, verifying allocation lifetime and hardware watchpoint coverage. No game runtime test conducted, so second generation remains conditional. Original assets unchanged; PR #6 unmerged.
Source tools/gsae/scene_context_audit.py, tests/test_gsae_v20.py, .github/workflows/gsae-scene-context.yml.
