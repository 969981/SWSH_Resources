# GSAE V0.23 — post-confirm loading lifecycle and ID32/card dataflow

## Acceptance
Reopened V0.22 final Sword and Shield ZIPs and V0.14 final dual-version ZIPs; all listed SHA256SUMS entries matched. V0.23 tools/gsae/post_confirm_audit.py independently checks original ELF SHA256 and raw FDE disassembly. [Run 48099430885](https://github.com/969981/SWSH_Resources/actions/runs/48099430885) succeeded both editions, 81/81 synthetic tests per edition, 27/27 exact native instruction anchors per edition, 6 task primary method tables, 226 unique focused FDE bodies per edition. Both [Sword](https://github.com/969981/SWSH_Resources/actions/runs/48099430885/artifacts/16185710656) and [Shield](https://github.com/969981/SWSH_Resources/actions/runs/48099430885/artifacts/16184519982) artifacts downloaded and SHA256SUMS verified. No live emulator/GDB session. Addresses below Ghidra VA; subtract 0x100000 for Main RVA. Exact official field names not established except original state strings; semantic names descriptive.

## Task lifecycle
| State | Sword init | Sword update |
|---|---|---|
| State_Intro_End |01087e20|01087f70|
| State_Loading_First |01089e70|0108a0c0|
| State_Loading_Top |0108a130|0108a180|
| State_CardCreate |01083d00|01083e50|
| State_ForcedWait |01084020|01084070|
| State_Loading_End |01089640|010899e0|
Shield +30 for these task methods. All init/update targets verified by GOT relocation / primary+38/+40. Intro_End finds Confirm and calls 010364c0(this,1), update returns1. Loading_First finds two components including exact Entry hash, calls 0108b1e0/0108b3f0/00ffa290, and 0107fa30 to set timer on separately typed scene-related object; update returns1. Loading_Top obtains object via global Manager+78 ->00c58c20 ->0108a210 type check ->00cb4210. Predicate requires byte+bd nonzero and each of 12 resource groups (stride 0x1a0, first range +330/+338, ready bit +390) either empty or ready. Waits until all these conditions pass, not necessarily every possible game resource.
ForcedWait update obtains same type of scene-related object through 010815c0, tail calls 0107fa60. Timer init Sword 0107fa44 writes GetSystemTick result to object+0xa8; 0107fa48 clears byte+0xb0. Every tenth update resets poll counter then calculates elapsed time with GetSystemTick and ConvertToTimeSpan, reciprocal magic 0x112e0be826d694b3 and shift90 approximates integer nanosecond division by 1e9; integer seconds >4 at 0107fae0/e4. For nonnegative ordinary elapsed time this is >=5s from Loading_First, NOT an additional fixed five seconds after CardCreate. Actual duration depends on task/resource readiness and update sampling. All timed stages are separate from Context.

## CardCreate reads actual MyStatus ID32 and writes six-digit display cache
Sword 01083d48/4c/54 materializes save-manager GOT slot02710798 and reads global save manager. 01083d58 LDR X20,[X8,#288] gets card-data object, retains it. 01083e04 loads task allocator X0, X1 points to stack buffer SP+8; 01083e08 BL0168e720; 01083e0c/10/14 set X1=SP+8, W2=1, X0=card object, 01083e18 BL014fba10. Shield +30 on callsites, builder actual Shield 0168e7b0 (+90, NOT +30).
Builder 0168e744/48/4c loads same save manager into X21; 0168e754 MOV X22,X1 preserves destination; 0168e770 LDR X20,[X21,#1e8] obtains actual MyStatus. 0168e8f4 MOV X0,X20, 0168e8f8 BL01524d10, 0168e8fc STR W0,[X22,#1c]. Shield counterparts 0168e800,0168e984/88/8c; getter Shield01524d40. Getter first instruction 01524d10 LDR W8,[X0,#100], multiplication/shift/MSUB with divisor 0xf4240=1000000, computes unsigned ID32 % 1000000; not raw ID32 storage. Builder initializes 0x1c8 bytes; copier 014fba28 ADD X0,X0,#60; 014fba2c MOV W2,#1c4; 014fba30 BL memcpy; if W2 input bit0 then timestamp stored card+208. Actual persisted-in-memory field = card object+60+1c=+7c. Save serialization/disk commit not proven by this memcpy.
Under V0.22 successful role-creation path, CardCreate is before Loading_End and State16/secondary generator, so reads then-current ID32, expected first generated ID if no other write. No actual runtime value observed. CardCreate update01083e50 returns1 immediately.

## Generator refreshes same card display ID
Sword generator01006f50 and Shield01006f80 both use global MyStatus and setter. Sword 01007004 reads save manager+288, 01007020 BL014fba00 returns card+60; copies existing card buffer into SP+8. Sword010071f4 BL01524d10 (current raw ID-derived display), 010071f8 STR W0,[SP,#24] (= buffer+1c), 01007208 BL014fba10 with flag0; thus reuses same card-data storage and does not reset card creation timestamp through flag1. Shield +30 for these addresses. Then Sword0100721c BL0168e710 / Shield0100724c BL0168e7a0 wrapper tail-calls builder with a separate global output buffer; not necessary to infer its official purpose. If second state invokes same generator successfully, it writes new raw ID and refreshes the card display cache to the new modulo value. Equal six-digit display values do not establish equal ID32 (collision possible). No runtime proof second call happens.

## Loading_End actual field effects and completion
Init allocates distinct 0x588-byte loading child at Sword010898b0/bc, calls 00d6aa00 at010898e4, installs child to task+88 at01089934. Then 01089974 BL0107f990 via same typed scene-data lookup. This helper reads save manager+1e8 and calls 01524df0 (returns MyStatus+60 payload base), then 00cc1760 with W1=7 and W1=10 at0107f9d4/e0 (Shield +30, shared helper address unchanged). 00cc17ac ADD X8,X20,W19,SXTW#3; 00cc17b0 STR X21,[X8,#8]. Thus writes two eight-byte slots at payload+40/+58, object+0xa0/+0xb8, **not** payload+0xa0 / object+0x100 (ID32). Values derived via 00cbd3c0; exact business labels unknown. Index7 and10 are both in mask0x45c0, so conditional fallback 00cc1430 at00cc17d0 is bypassed for these two indices, under known argument path. Generic call graph includes that fallback as may-reachable.
Loading_End update010899e0 dispatches 4 cases via table02163554 using task+4c8. Local sequence after successful child predicates: child00d6ac90 ready -> show/update components +78/+80 via010364c0 and0108b3f0, task state1; component0108b410 ready -> common hide/update00ffa290 twice, child00d6b680 requests progression, task state2; child00d6b6b0 ready (child+580 nonzero bypass or nested+508 object's +2c0==4), task state3; child00d6b6e0 ready -> returns1 at01089a6c. Child uses separate +500 state; readiness/cleanup includes resources, possible shortcut flag+580, nested+508 stages2/4/6, heap cleanup. Cannot identify visible screen frame or actual save flush solely from these predicates.

## Context overlap disambiguation
V0.23 bounded direct BL and external B traversal (depth3, cap700 per stage; no CFG path feasibility or indirect dispatch resolution) yielded these per-edition graph counts (includes missing FDE targets in visited counts):
| Stage | visited entries | direct edges | indirect branches | missing FDE | depth frontier |
|---|---:|---:|---:|---:|---:|
| Intro_End |37|90|47|6|17|
| Loading_First |41|105|58|6|14|
| Loading_Top |23|41|31|5|7|
| CardCreate |68|183|96|17|29|
| ForcedWait |23|47|27|7|7|
| Loading_End |128|509|376|14|94|
| scene_cleanup |15|20|27|6|3|
| generator_refresh |69|203|102|7|41|
No queue cap reached; depth frontier remains. Distinct FDE bodies 226. No direct call to ID setter/reset/load/serialize or context setup/manager init from six task roots within explored graph. CardCreate reaches card_builder/display_getter/card_copy. Loading_End has no direct watched ID API call in graph, but does modify other MyStatus slots as above. No implication of absence of computed/indirect accesses.
Loading_End has 8 raw unsigned-immediate candidates overlapping +562/+51a (1 read and 7 writes) in 4 functions:
- 00d6aa30: 00d6ac04 STR XZR,[X19,#560] on freshly allocated 0x588 child; 00d6ac90: 00d6ae6c read +560, 00d6ae88 store allocation size0x110 at +560, 00d6b150 store local heap pair member at +518. Receiver from Loading_End task+88, not Context. 
- 00d6ac90 allocates 0x450 child at00d6b194/a0, invokes 00d0fab0 at00d6b1c4; 00d0fab0 allocates distinct 0x7e0 object at00d0fc08/14, calls 00d648d0 at00d0fc38, installs it at child+2b8 at00d0fc8c. 00d648d0 candidate stores 00d64b6c/+518 and00d64ba8/+560 are initialization of this newly allocated object. 00d6b220 installs 0x450 object at loadingChild+508; 00d6b234 invokes00d10710 with same +508 pointer; latter X25=param0+2b8, loads nested object pointer from [X25] before stores at00d10c58/+518 and00d10ccc/+560. On recovered construction path these are distinct nested resource-object writes, not global Context. Heap alias closure not proven globally.
- Actual Context is conditionally retrieved in loading child ctor at00d6ac20/24/28/2c through global manager+90. Retain interface Context+48, read interface+18=Context+60 at00d6ac4c, then release. This read controls the loading child's own +464 flag (00d6ac5c). Not a direct Context+562 store. Reference counting side effects/destructor and other indirect calls not exhaustively closed.
- scene_cleanup contains one offset coincidence at01080e90 (Shield01080ec0), GOT slot load [X8,#518], not proven Context access. Original task/scene teardown including indirect releases is incomplete.
No new confirmed nonzero Context+562 write before second State0. Same-instance Context and LoadResult=4 at State16, unmodeled indirect/async/bulk writes and actual save timing remain UNKNOWN. V0.18 actual runtime verification needed. Original game assets unchanged; Draft PR #6 not merged.
