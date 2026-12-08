# GSAE V0.13 — startup constructor and initial state evidence

## Inputs and prior acceptance
V0.12 [47824135527](https://github.com/969981/SWSH_Resources/actions/runs/47824135527) both jobs success. 18 cases, 22 distinct state transitions at 21 write PCs; each ELF had 21 UI/save-related substring hits (some duplicate paths), 12 FDE reference functions, no direct-call path from a state to the selected resource functions within four levels, one relocated slot to the upper state machine. The negative direct-path result does not rule out virtual calls.

V0.13 [47951103787](https://github.com/969981/SWSH_Resources/actions/runs/47951103787) both jobs success; baseline FDE/DB audit examined Sword 99 functions and 17 candidate +0x68 stores, Shield 56/8. These are offset candidates, not confirmed writes to the same object. [47951370771](https://github.com/969981/SWSH_Resources/actions/runs/47951370771) both jobs success; raw ELF FDE disassembly using Capstone 5.0.3. Both ZIP artifacts independently read and all SHA256SUMS verified. Sword 70 / Shield 28 raw functions examined (different bounded neighborhoods, not coverage rates). Original ELF and SQLite digests verified in CI.

## Upper object construction — confirmed static
All addresses are Ghidra VA (Main RVA = VA-0x100000).
- Relocation table header 0264d650, GOT slot 0271e4b8. Derived object address points table+0x10/+0x78/+0xb8 installed at object+0/+0x48/+0x50 respectively. Primary address point 0264d660, state-machine slot 0264d6a8 = primary+0x48 (header+0x58), target 00d86c60. Table-adjacent offset-to-top -0x48 is consistent with secondary vtable. Full RTTI/class name not known.
- Raw ADRP/LDR scan found two adjacent references to the GOT slot: 00d86980/84 (constructor), 00d8828c/90 (cleanup). Earlier 00d84bf0 etc references were to the nearby different table 0264d618, not the upper object table.
- Derived constructor 00d86960..00d86b58 in both ELF editions: X19=this, BL at 00d8697c to base constructor Sword 01018c60 / Shield 01018c90. Base constructor preserves X0 in X19 and writes STP XZR,XZR,[X19,#0x68] (bytes 7ffe06a9) at Sword 01018c8c / Shield 01018cbc. Clears sixteen bytes including the four-byte State field. Derived table installed at 00d869b4/b8. No further explicit store to +0x68 in examined derived body. Calls during construction or subsequent scheduler could still affect state.
- This confirms constructor initializes State to zero. It is not proof that every normal new-game run dispatches State0 first; need creation callsite and scheduler path.
- 00d88280 is destructor-like: installs the same table, releases and zeroes fields +1f0,+120,+110,+100,+f0,+d8,+c8,+b0 then tail-calls base cleanup. Do not call it constructor.

## State 1 factory
State 1 00d86edc calls 00d88880 at 00d86f18 (alternate null path at 00d87670). Factory 00d88af0 allocates 0x730 bytes, alignment0x10, clears memory and continues normally after BL at 00d88b64. Original Ghidra stopped decoding at this memset call and omitted 00d88b68..00d88c98 normal path. Raw FDE disassembly recovered:
- 00d88b70: base ctor Sword 00ff51f0 / Shield 00ff5220
- 00d88b74/78: reads GOT 0271e508; installs address points +0x10/+0xf0/+0x130 at object+0/+0x48/+0x50 (00d88b8c/90)
- 00d88b94: initializes subobject at object+0x550 via 00d88cd0
- 00d88c10: registers subobject at object+0x700 in global list; 00d88c4c installs its final vptr via GOT 0271e510; 00d88c5c stores subobject into global slot obtained via GOT 0271e518.
- 00d88c68 initializes +0x728 to 0, 00d88c98 returns.
- Explicit LangSelect/PlayerSelect/Confirm/Entry registration found Sword 0107fb00 (BackGround, LangSelect, PlayerSelect, Confirm, Entry strings at 0107feb8/ff20/ff88/fff0/01080058). Separate PlayerSelect layout functions 0108c400/0108a910. No connection to State1 proven by first raw run. Shield UI addresses must be independently recovered, not blindly copied.
- Additional [47951689996](https://github.com/969981/SWSH_Resources/actions/runs/47951689996) expands relocated State1 table windows and raw BL callers; exact findings to be appended after verification.

## Conclusion and limits
Initial field zero is confirmed in both base constructors. Local State0 identity generation precedes transition to State1 when LoadResult is not 2/3/5. Normal new-game entry, exact screen timing, and first save persistence remain open until caller, scene and dynamic order evidence closes. No original game files changed, PR #6 remains unmerged.
