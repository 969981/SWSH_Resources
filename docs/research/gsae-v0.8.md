# GSAE V0.8 — native semantic audit, AMX imports and UI evidence

Continues PR #6, keeping original game resources unchanged. V0.6 recovered 3711 relocation-backed pointer runs per edition but zero store-linked tables; V0.7 full graph run 47779671535 was still executing when V0.8 was submitted.

## Observed source facts
Sword RomFS includes init_scr.amx (19058 bytes), main_event_0020.amx (23232), main_event_0030.amx (12007). Their actual little-endian headers have magic 0xf1e1, definition size 12, native table ranges [0x3c,0x228), [0x3c,0x420), [0x3c,0x2dc), respectively: 41, 83, 56 records. The third 32-bit word is treated as a native identifier candidate, not a decoded name or proven registration key. No bytecode opcode decode was performed. Sword resource tables player_select and language_select contain 12 and 19 messages, respectively. Shield analysis uses these Sword resources as cross-edition candidates, not independent Shield RomFS validation.

## Implementation and verification
- verify_semantics.py decodes adjacent ADR/ADRP, optional ADD immediate and STR X register sequences and verifies pointer runs. semantic_audit.py searches decoded native instructions from SHA-verified SQLite, checks recovered exact body ownership, adjacent instruction bytes and known incoming control-flow refs. This is a conservative candidate witness, not C++ class proof; scheduled instructions and other store forms may be missed.
- Independently indexes references to relocation-backed pointer run starts.
- amx_ui.py parses the observed AMX table layout and scans mapped ELF data for UI 64-bit hashes/ASCII names and candidate AMX IDs next to relocation-backed function pointers. 32-bit literal proximity is collision-prone and not sufficient to identify a native registration function. Records carry source hashes and offsets.
- Focused graph includes trainer dispatch, generator, setter, getter and bounded direct-call neighborhood, plus UI-reference functions. Balanced tracked callsite stack rejects mismatched return/argument transitions; open seed boundary and indirect targets remain candidates. Heap cross-context edges are excluded from this traversal. Scope is bounded to two call hops and 2400 functions; this is not full context-sensitive path feasibility.
- Outputs include direct caller addresses, exact setter seed match, three context-aware slices, native store witness list, UI literal hits and AMX registry candidates.

## Reproduce
    python tools/gsae/semantic_audit.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --db /tmp/sword/sword.sqlite --rom . --out artifacts/gsae/sword-audit
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

Dual edition workflow: gsae-audit.yml, run 47780758140. Uses all eight verified V0.3 partitions and exact baseline DB/ELF hashes. V0.7 graph is not required for this targeted run. Derived results only, seven-day retention. Source SQLite artifacts expire Dec 10; restore checked-in split DB or refresh baseline for later runs.

## Acceptance limits
Synthetic tests validate the ARM64 instruction pattern, matching callsite stack, and AMX layout. Real audit counts must come from completed workflow logs/artifacts. Vptr store recovery, native registration, exact UI-to-ID creation timing, and save persistence are not marked resolved until actual evidence supports them. The V0.8 run was queued at submission.
