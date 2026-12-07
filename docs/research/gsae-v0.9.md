# GSAE V0.9 — AMX VM / Native registry / trainer state constraints

本轮以实际证据为验收标准，不把引擎功能实现等同于游戏业务语义确认。总档案：[GSAE V0.1–V0.9 研究总档案](gsae-research-ledger.md)。

## 实际发现
V0.8 [Run 47780758140](https://github.com/969981/SWSH_Resources/actions/runs/47780758140) 两版均成功：617个指针表有xref；连续ADR/ADD/STR虚表写入候选0；31条UI消息的字面引用0；AMX导入记录180条但邻近32位Hash注册候选0；00d87d80的直接BL调用者0。setter直接调用者为剑01006f50/盾01006f80。上述零命中不是不存在的证明。

独立读取剑版实际AMX：
- init_scr: 19058字节，解压55128，2688指令，847个Native调用点。
- main_event_0020: 23232字节，解压60720，3625指令，292个Native调用点。
- main_event_0030: 12007字节，解压33400，1886指令，127个Native调用点。
均完整顺序解析，索引未越界。以公开字典做名称Hash匹配180/180；非ELF注册表独立恢复。GetPublicRand 的三个init_scr调用点为0x188、0x1c0、0x210；没有证据它生成ID32。

## 新实现
- pawn_vm.py: independently implemented signed compact 64-bit cells, packed opcode operands, linear instruction decoding with explicit errors, native indices, direct branch/switch targets and CFG reachability overapproximation. Not a full VM interpreter; JREL and unsupported instructions are explicit gaps. No actual stack/PRI/ALT symbolic execution, conditional satisfiability or complete UI state machine yet.
- pawn_audit.py: parse name-pointer/function-pointer adjacent relocation pairs, validate mapped ASCII names, recompute 32-bit native identifier and intersect real import IDs. Retain relocation slots and function targets. Distinguish external amx_Register address hint from independent proof. Reverse direct-call paths to dispatch/generator and relocation slots referencing dispatch. Pair evidence is not runtime registration proof.
- Model exact local predicate from audited FUN_00d87d80: requested = flag bit0?2:1; state==4 reset; generator if (state|1)!=3; existing read if state is 2/3 and flag bit0==0. No state business names or UI timing inferred.
- test_gsae_v09.py: compact encoding, name hash, instruction decoding, registry pairing, call paths and guard tests.
- gsae-pawn.yml: dual-edition full evidence audit using eight verified V0.3 artifacts and baseline DB/ELF. Uses Sword RomFS scripts for both editions; not independent Shield script verification.

References (format facts only, independently implemented): [swsh-pawn-decomp](https://github.com/lincoln-lm/swsh-pawn-decomp), [pokeldn Sword and Shield field scripts](https://github.com/Decryptu/pokeldn/blob/main/docs/swsh.md). No vendored third-party source or name dictionary.

## Reproduce
    python tools/gsae/pawn_audit.py --root artifacts/gsae-download --game sword --elf v1.3.2/0/sword_main.elf --db /tmp/sword/sword.sqlite --rom . --out artifacts/gsae/sword-pawn
    python -m unittest discover -s tests -p 'test_gsae*.py' -v

Outputs: amx_disassembly.json, native_registry_pairs.json, script_native_bindings.json, trainer_state_constraints.json, summary.json. [Run 47782050994](https://github.com/969981/SWSH_Resources/actions/runs/47782050994). Source hashes are checked; generated artifacts expire after seven days. Original files untouched.

## Acceptance gates
1. Real decoder: complete code coverage, declared expansion size, valid native indices and reported branch target errors.
2. Real Native association: name/function relocation pairs and hash agreement, then prove register/dispatch uses the specific pair. Candidate proximity alone is insufficient.
3. Trainer state: locate non-direct dispatcher references, prove path from UI event and state-producing function to ID setter.
4. Persistence: trace raw ID field through save serialization and first committed save.
5. Only state exact generation screen after evidence closes the chain. Current status UNKNOWN. PR #6 remains unmerged.

## 2026-12-07 V0.9 双版真实验收补录

[Run 47782050994](https://github.com/969981/SWSH_Resources/actions/runs/47782050994) 双版 job 成功；[合成测试](https://github.com/969981/SWSH_Resources/actions/runs/47782020436) 39/39。两版均使用同三份剑版 AMX，分别对各自 ELF 做 Native 关联。三份脚本完整顺序解码，报告的指令/分支边界错误均为0。每版11个重定位名称/函数指针对，匹配11/114个去重导入标识（9.65%），关联51/1266个静态 Native 调用点（4.03%）。身份分发原始入向引用5条/版，直接BL调用者0，直接重定位槽位0；已匹配Native候选中沿直接调用图到生成器的路径0。未知仍然未知；没有独立验证这11组已在运行时注册。需实际读 trainer_state_constraints.json 的5条原始引用及 native_registry_pairs.json 的完整地址，再判定类别。原始 UI 时机、首次存档持久化仍为 UNKNOWN。

产物：[Sword](https://github.com/969981/SWSH_Resources/actions/runs/47782050994/artifacts/16043591069) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47782050994/artifacts/16041539181)，各约2.67MB，7天保留。下一优先事项是对5条入向引用做原生指令和控制流归属审计，而非扩大候选计数。
