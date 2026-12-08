# GSAE V0.15 — secondary identity object and first persistence audit

## Source and execution
Both original v1.3.2 ELF and baseline SQLite hashes checked by first_save_audit.py. V0.14 Sword input 16122300050 and V0.15 both ZIP pairs read, every SHA256SUMS entry verified. [First run 47959709613](https://github.com/969981/SWSH_Resources/actions/runs/47959709613) both editions success. [53 synthetic tests](https://github.com/969981/SWSH_Resources/actions/runs/47959735007) passed. [Final run 47960066964](https://github.com/969981/SWSH_Resources/actions/runs/47960066964) final artifacts Sword 16123381507 and Shield 16121164845; both verified. Each edition: 24 executable entries in secondary table window (includes secondary address points), 8 raw table use candidates, 329 focused FDE bodies, 10 FS symbol address records (5 API names with thunk/external address), 20 raw direct FS branches, 14 FS-owner path candidates after intentionally including FS owners. The 14 are NOT a connected path from MyStatus to disk. Bounded direct expansion truncated; no direct callers for either block wrapper or second generator. Addresses below Ghidra VA; Main RVA=VA-0x100000.

## Second object
- GOT 0271e558 -> table header 0264d948. Raw scan recovered 00d8bc9c/00d8bca4 inside 00d8bc00 (missing tail in Ghidra C); other six table accesses are cleanup variants. Allocation at 00d8bc4c/50/58 requests 0x110 bytes aligned 0x10. X21 preserves returned object. BL 00d8bc78 to common base ctor Sword 01018c60/Shield 01018c90 (base State+68 initializes zero per V0.13). Installs secondary address points table+0xa0/+0xe0 into +48/+50 at 00d8bcb4 and primary table+10 into +0 at 00d8bcdc. Direct 00d8bcbc STR WZR,[X21,#0x90], bytes bf9200b9, initializes generator selector zero. Constructor clears other fields, including object+0x100 byte (NOT Status.ID32; different object). Direct BL at 00d8acd8 from 00d8aca0 invokes factory; wrapper at 00d8ad7c submits object via Sword 010195a0/Shield 010195d0, which stores object into receiving container+0x80 in Sword C. No business/scheduler identity proven.
- Primary vptr 0264d958+0x48 -> 00d8ade0; state field +0x68; jump table 02160270 (signed relative dwords). Both versions all 8 targets inside FDE:
| State | Target |
|---:|---|
|0|00d8ae28|
|1|00d8af6c|
|2|00d8af88|
|3|00d8ae64|
|4|00d8b00c|
|5|00d8b11c|
|6|00d8b310|
|7|00d8afd0|
- State0 reads context+90 pointer, then byte at that object+562 (X21 adjusted +48, LDRB +51a at 00d8ae48). When flag set, writes state2 at 00d8ae5c then common increment at 00d8b29c ->3 (skips generation state2). When clear, calls primary+58 ->00d8b470, then increments to1. State1 calls primary+60 ->00d8b4d0 (predicate via 015c87f0 Sword), bit0 true advances to2; false returns no state write. State2 00d8af88..98 calls primary+78 ->00d8b560, then sets same context flag to1 at 00d8afb8 and common increment ->3. Null context paths use absolute 0x562; do not assume valid null case. State2 reaches generator if object's selector+90==0, otherwise no generation. Need locate all writers of selector and context flag, upstream registration and whether first 18-state startup shares/sets flag. Cannot infer that second generation happens in a normal new game from initial zero alone. State3-7 behaviors not assigned UI names.
- Prior 18-state raw body has no direct textual +562/+51a accesses; this is not a whole-program negative proof. Static guard suggests conditional initialization rather than guaranteed repeat.

## Status vtable and alternative overwrite
GOT 0272a948 -> header 026a8f90. Status factory 008ea4d0 requests 0x170 bytes alignment8, BLs at 008ea538/564 to constructor Sword 01524570/Shield 015245a0. Constructor installs primary table+10 (026a8fa0) at +0, secondary +70/+b0 at +48/+50; clears data this+60 length110 via zero-fill at Sword 015245b8/Shield 015245e8. Vptr +0x38 (slot 026a8fd8) is reset method Sword 01524830/Shield 01524860: raw body clears MyStatus data this+60 length110 at Sword 01524854/Shield 01524884 (thus covers ID32), sets version/gender/language and defaults, then at Sword 01524904/Shield 01524934 calls keyed write 01524920/01524950 with the same data pointer, length and key. This is a real alternate whole-block overwrite/serialize path independent of setter. Not known whether it executes after initial ID generation; do not call it first save. 
Vptr+0x40 (026a8fe0) is read wrapper Sword 01524a60/Shield 01524a90; Vptr+0x48 (026a8fe8) is write wrapper Sword 01524af0/Shield 01524b20. Both are uniquely relocated and no direct B/BL inbound. Serialization bridge V0.14 remains intact. Need recover manager's virtual iteration of Status slots +38/+40/+48.

## File boundary
Verified raw wrappers in both editions:
| GVA caller | PC | API |
|---|---|---|
|006e8190|006e81c0|nn::fs::WriteFile|
|006e8220|006e8258|nn::fs::FlushFile|
|006e8220|006e8260|nn::fs::CloseFile|
|006e5da0|006e5dd4|nn::fs::Commit|
WriteFile wrapper loads handle object+90, position +a0, buffer/length arguments; updates file position on success. Cleanup wrapper conditionally flushes and closes. Commit wrapper reads mount name pointer +20 and stores return result at +0. Sword import thunks WriteFile 019fe9f0, FlushFile 019fe9d0, CloseFile 019fe970, Commit 019fe9a0; Shield +0x90. Also 006e80f8 calls WriteFile. No proof these exact wrapper invocations consume the MyStatus serializer buffer in first-save path; no first durable commit chronology verified. 14 candidate paths are filesystem owner inventory, not serializer-to-filesystem links. 

## Next gates
Recover second object wrapper 00d8aca0 upper caller and shared context+562 producer, resolve Status reset/load/write virtual dispatchers and object replacement, trace save worker buffer to filesystem and successful Commit, then read-only runtime compare raw ID32 at first generator, language confirmation, role confirmation, State2 (if reached), MyStatus write and successful first save reread. Current normal-new-game secondary business role and first persistent equality UNKNOWN. Original game files unchanged, PR #6 unmerged.

[Final Sword artifact](https://github.com/969981/SWSH_Resources/actions/runs/47960066964/artifacts/16123381507) / [Shield artifact](https://github.com/969981/SWSH_Resources/actions/runs/47960066964/artifacts/16121164845).
