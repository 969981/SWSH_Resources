# GSAE V0.12 — 18-state startup transition audit

## Verified inputs and results
Both V0.11 final ZIP artifacts (Sword 16059269125, Shield 16059549766) from run 47822342462 were downloaded and all SHA256SUMS verified. startup_graph.py was run locally on both. The complete 18 entry cases, candidate direct state writes, reachable identity dispatch calls, return classes and unresolved stops agree across editions. 22 distinct source/target pairs at 21 distinct state write instructions, no unresolved modeled state stores. Four cases 5/8/9/11 can reach final call at 00d87d70 and an out-of-FDE continuation 00d87d74 in the conservative graph; do not infer successful return or no state change there. Cases 2/4/6/9/11/13 have no-write return paths; 15/17 only no-write returns in modeled CFG. State 17 explicitly returns W0=1. No whole-program feasibility or callee-side state effects proven.
Ghidra VA addresses below; Main RVA = VA - 0x100000.

| State | Candidate next states | Notes |
|---|---|---|
|0|1,3,14|00d86cb8 dispatch flag0; result5 ->14; 2/3 ->3; other ->1|
|1|2|00d88880 factory wrapper; state store 00d86f30/00d87678|
|2|16|wait predicate and 01508e40 (Sword)|
|3|4|00d89410 factory wrapper; state store 00d87178|
|4|5|wait predicate, 00d871c0|
|5|6|00d89cf0 factory wrapper and field callback binding|
|6|1,7,16|this+0x90=4 ->7; =2 ->16; otherwise reset +0x94 and ->1; wait condition may return|
|7|8,10|backup dispatch flag1 at 00d86e7c; raw IDs equal and LoadResult=2 ->8; else10|
|8|9|00d89ee0 factory wrapper and object field association|
|9|5,12|wait check; nested object +0x54==1 ->12; else jumps to 00d8718c and shared dispatch|
|10|11|00d8a070 factory wrapper and task creation|
|11|5|wait check; dispatch flag0 at 00d87194; if LoadResult 2/3 ->5; other paths reach final call|
|12|13|00d8a070 factory wrapper|
|13|16|wait predicate|
|14|15|00d8a070 factory wrapper after load failure|
|15|none|no-write return|
|16|17|construct request and submit via 00d8aaa0|
|17|none|returns 1|

## Corrected conclusion
Three physical BL calls are reachable from four entry cases (0,7,9,11); 9 and 11 share 00d87194. State 0 has an identity-generation path for a non-2/3 LoadResult before its direct state write. If normal new-game startup enters this state first, generation precedes its subsequent State 1 path; initial state and mapping to visible language/appearance/name/confirmation UI remain unproven. Do not call State 1 the language screen without evidence. 0264d6a8 is a pointer reference to the upper function in both editions; table type/owner and invoking caller still need validation.

## Implementation
startup_graph.py follows direct intra-FDE branches, tracks X19/X25 aliases from verified prologue, tracks W8 immediate assignments and adjacent CMP equality branch refinement, invalidates W8 across calls. Does not solve general register values, arbitrary alias stores, indirect branches, exceptions, callee memory writes, or full path constraints. Local output lists per-case store PCs, calls, returns and stop reasons. startup_ui_audit.py independently checks ELF/SQLite SHA, scans mapped non-executable strings for explicit UI resource name substrings, traces direct references and relocation slots, uses FDE-backed bounded direct-call neighborhoods (4 levels, 2500 visited entries per case). It does not infer actual screen from mere string proximity. UI audit run 47824135527 queued at submission. Four new tests, total47 pass in run 47824078919. 
No original files changed. PR #6 remains unmerged. Save persistence, initial state construction and screen mapping still UNKNOWN.
