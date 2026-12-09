---
tags: [SWSH, GSAE, TrainerID, ARM64, AMX, SSA]
date: 2026-12-07
game_version: "1.3.2"
status: "STATIC_CORE_CONFIRMED / UI_TIMING_UNKNOWN / PERSISTENCE_UNKNOWN"
---

# 剑盾训练家 ID 生命周期：GSAE V0.1–V0.9 研究总档案

## 1. 研究目标与证据分级

问题：新建用户时，训练家 ID 在游戏启动、语言选择、外观/姓名确认还是首次存档之前生成？需要建立 UI 回调 → 原生状态分发 → RNG → ID32 STORE → Profile → Save 的可复查证据链。

- CONFIRMED_STATIC：仓库原始指令、反编译、数据布局可相互验证；不代表运行时观察。
- CANDIDATE：静态引用、摘要、符号对象或名称 Hash 关联，尚未证明动态目标、时序或对象唯一性。
- UNKNOWN：无足够证据。分析未命中不代表不存在。
- 所有原始 NSO、ELF、RomFS 保持只读；所有地址区分 Ghidra VA 和 Main RVA。

## 2. 基线及关键地址

Ghidra 12.2 Run [42771375134](https://github.com/969981/SWSH_Resources/actions/runs/42771375134)，IMAGE_BASE=0x100000。ELF SHA256：
- Sword: 4eaf6667a06d385db243b11f99207bbd3be293d58bfc6d55a355691333c81f43
- Shield: a6045f506af68254a434cc9c33658d5ec3171d18c55b0122b44fc645c347812a

| 功能 | Sword Main RVA | Shield Main RVA |
|---|---|---|
| 身份状态分发 | C87D80 | C87D80 |
| 两处生成器调用点 | C87F18 / C87F4C | C87F18 / C87F4C |
| 生成器 | F06F50 | F06F80 |
| CSPRNG BL | F06F98 | F06FC8 |
| Setter BL | F06FA4 | F06FD4 |
| Setter | 1424CF0 | 1424D20 |
| Getter | 1424D00 | 1424D30 |
| 显示 ID Getter | 1424D10 | 1424D40 |

四字节 CSPRNG 输出通过 W1 传入 setter，原始 ID32 写到 status+0x100，指令 STR W1,[X0,#0x100]；显示 ID=ID32 % 1000000；TID16=ID32&0xffff，SID16=ID32>>16。不是 Nintendo Account ID。MyStatus 数据区在 status+0x60，原始 ID 在 MyStatus+0xA0。已知原生链：Read64(main+0x02610798) → holder；Read64(holder) → manager；Read64(manager+0x1E8) → status；Read32(status+0x100) → ID32。资料快照 0x1C4 字节，display ID 在临时记录+0x1C，复制至 profile+0x60 后推得 profile+0x7C，持久化未知。

原始详证见 [28](../obsidian/SWSH-v1.3.2/28-剑盾训练家ID-双版ELF与Ghidra逐行审计.md)、[29](../obsidian/SWSH-v1.3.2/29-剑盾训练家ID-双版ARM64指令与盾版C.md)、[30](../obsidian/SWSH-v1.3.2/30-剑盾训练家ID-Heap地址与Main原生指针链.md)。剑版分发 C 见 [00d87d80.c](../../derived/v1.3.2/Ghidra_12.2_Run_42771375134/sword/c/00/00d87d80.c)。

## 3. 已证明的局部状态约束

requested = flag bit0 ? 2 : 1；state=FUN_0153D5A0(manager,requested)；this+0x94=state。state==4 调用清零辅助函数。仅当 (state|1)!=3（即 state 不为2或3）进入生成器分支；2/3 分支走现有资料逻辑，flag bit0=0 时读取既有 ID。生成器两处 BL 对应可选对象空/非空分支，不代表随机两次。数字状态的业务命名尚未证明。

| state | 生成器分支 | 现有 ID 读取（flag bit0=0） | state4 清零 |
|---|---|---|---|
| 0/1 | 是 | 否 | 否 |
| 2/3 | 否 | 是 | 否 |
| 4 | 是 | 否 | 是 |
| 其他 | 是 | 否 | 否 |

条件表是分发函数内的逻辑推论，不证明所有状态可达，也不证明上游 UI 时机。

## 4. GSAE 研发历史（真实执行记录）

| 版本 | 建设内容 | 运行记录及限制 |
|---|---|---|
| V0.1–0.2 | 全函数索引、双向调用图、分片导出、局部 SSA、UI Hash 候选 | [设计文档](gsae-v0.2.md)，早期仅50优先函数/版，未做全量 |
| V0.3 | 精确 Ghidra body、原生调用点、形参槽位、间接调用候选 | [设计](gsae-v0.3.md)，[Run 47773593186](https://github.com/969981/SWSH_Resources/actions/runs/47773593186) 16/16 分片成功；实际剑47980/47983、盾47981/47984 成功反编译 |
| V0.4 | 符号对象来源、返回值、may-reaching memory definitions | [设计](gsae-v0.4.md)，[Sword Run](https://github.com/969981/SWSH_Resources/actions/runs/47774909027)，Shield 在 V0.5 补齐；返回绑定剑138955/盾138957；虚表 STORE 0 |
| V0.5 | 字段级内存、强弱更新、分配点、构造候选 | [设计](gsae-v0.5.md)，[Run](https://github.com/969981/SWSH_Resources/actions/runs/47776198275) 双版通过；每版84分配点、3分配符号、1374预算截断函数、0构造关联 |
| V0.6 | RELA/RELRO 指针表、跨函数摘要、包装分配器及生命周期 | [设计](gsae-v0.6.md)，[Run](https://github.com/969981/SWSH_Resources/actions/runs/47778547787) 双版通过；每版116551解析重定位、4258未知、3711连续指针表；0 vptr关联/0新包装器；12轮未收敛，全部摘要含未知 |
| V0.7 | 跨函数 SSA、成员路径、堆字段图及切片 | [设计](gsae-v0.7.md)，[Run](https://github.com/969981/SWSH_Resources/actions/runs/47779671535) 双版通过；图边28661229/28661525，堆跨函数候选62/62，setter锚点1/1；切片截断。注意实际产物名误标 GSAE-V06-sword/shield，以 Run ID 区分 |
| V0.8 | 原生 ADR/ADD/STR 验证、调用帧匹配、AMX导入/UI候选 | [设计](gsae-v0.8.md)，[Run](https://github.com/969981/SWSH_Resources/actions/runs/47780758140) 双版通过；每版617有xref的指针表，126268地址页候选，0连续VPtr写入、0 Native邻近Hash候选、0 UI字面匹配、0身份分发直接BL调用者；setter直接调用者各为生成器 |
| V0.9 | 64位紧凑AMX、Native调用点、重定位名称/函数对、局部状态约束 | [设计](gsae-v0.9.md)，[Run](https://github.com/969981/SWSH_Resources/actions/runs/47782050994) 双版成功；39项合成测试通过；三份AMX完整解码且边界错误0；每版11名称/函数对、51调用关联、5分发入向引用 |

V0.5 细项：剑/盾 memory defs 669332/669338，loads 680283/680297，phi 1800116/1800146，强更新 55499/55500。V0.6 摘要效果 609259/609273，CALL_MEMORY_USE 469904/469912，DEF 252060/252060。V0.7 字段访问 1010032/1010047，解引用路径 227649/227653，heap field accesses 370/370，heap cells 323/323，含字段分配点76/76，setter逆切26/26，setter参数逆切8/8，getter正切600/600。V0.8 局部图选择1322、处理1321；getter上下文状态704，阻止错误上下文边9。计数是各分析模型输出，不能解释为真实动态调用次数。

## 5. AMX 实测与参考资料

剑版 RomFS 的 init_scr/main_event_0020/main_event_0030：magic F1E1、版本10、flags 0x1c、64位紧凑单元；12字节导入记录，u64零字段和u32名称标识候选。总180条，去重114。独立读取真实文件、解压及按参考布局顺序解析结果：

| 文件 | 文件大小 | 解压长度 | 指令 | Native调用点 | 导入 |
|---|---:|---:|---:|---:|---:|
| init_scr | 19058 | 55128 | 2688 | 847 | 41 |
| main_event_0020 | 23232 | 60720 | 3625 | 292 | 83 |
| main_event_0030 | 12007 | 33400 | 1886 | 127 | 56 |

三份解压长度与hea-cod一致，顺序解析覆盖code区，Native索引无越界。使用公开参考名称字典与 h=(h*131)^byte 的32位算法匹配全部180条导入；这不是本仓库 ELF 注册表独立恢复结果。init_scr 中 GetPublicRand 3处 (0x188/0x1C0/0x210)、FlagSet 685、FlagReset 37、WorkSet 37、FixGameTime_ 7；与原生训练家 CSPRNG 的关系尚未知。main_event_0020 中 CallReloadPlayer 1处，亦不等于首次创建。静态调用点计数不等于运行次数。

外部研究参考（独立实现，没有复制其代码或名称字典）：[lincoln-lm/swsh-pawn-decomp](https://github.com/lincoln-lm/swsh-pawn-decomp)，[Decryptu/pokeldn field scripts](https://github.com/Decryptu/pokeldn/blob/main/docs/swsh.md)。后者的注册器地址只作为外部候选，须独立验证地址坐标系。

## 6. UI 资源与结论

语言表19条，角色选择表12条。外观 E7EB860B13C9CE0A；确认 E7EB850B13C9CC57；名字 E7EB830B13C9C8F1；是470C8CD3FD212F80；否E910280B14C2BD8A；添加完毕E7E8810B13C78FB4；正在记录E7F2730B13CFCC6F；自动记录E7F2720B13CFCABC。V0.8 在 ELF 中字面扫描无匹配，不能排除运行时资源索引/哈希计算。盾版暂复用剑版资源作为跨版候选。

**截至本次归档：可以确定 ID32 生成和写入的原生节点、分发条件和读取/显示逻辑；不能确定首次进入哪一个游戏画面时执行。** 身份分发没有直接BL调用者不等于没有调用，优先查地址引用、重定位槽位、虚表/回调分发及 UI 状态机。首次序列化、保存持久化、实际 Status 对象生命周期仍待证明。运行中所有候选与未知均保留，不将流水线成功误写成结论通过。

## 7. 后续验收门槛与复现

1. 核验 Native 注册名称/指针槽位及注册/分发函数引用，验证实际 script native index 到原生地址。
2. 反向查身份分发的非BL引用与间接回调，结合 UI 状态机；仅可达性不构成操作顺序证明。
3. 验证分支 state 的生产者、取值范围、首次新建和恢复读档区别。
4. 连接 ID32 字段到首次存档序列化；如静态证据不足，用只读断点观察四个画面节点并记录 actual state 和首次写入位置。
5. 所有生成产物有源身份与 SHA256；GitHub Actions 临时产物有保留期限，基线 SQLite 到期后使用已有 split 数据恢复。长期结论以本研究文档为准，不依赖临时下载链接。PR #6 仍未合并。

## 2026-12-07 V0.9 双版真实验收补录

[Run 47782050994](https://github.com/969981/SWSH_Resources/actions/runs/47782050994) 双版 job 成功；[合成测试](https://github.com/969981/SWSH_Resources/actions/runs/47782020436) 39/39。两版均使用同三份剑版 AMX，分别对各自 ELF 做 Native 关联。三份脚本完整顺序解码，报告的指令/分支边界错误均为0。每版11个重定位名称/函数指针对，匹配11/114个去重导入标识（9.65%），关联51/1266个静态 Native 调用点（4.03%）。身份分发原始入向引用5条/版，直接BL调用者0，直接重定位槽位0；已匹配Native候选中沿直接调用图到生成器的路径0。未知仍然未知；没有独立验证这11组已在运行时注册。需实际读 trainer_state_constraints.json 的5条原始引用及 native_registry_pairs.json 的完整地址，再判定类别。原始 UI 时机、首次存档持久化仍为 UNKNOWN。

产物：[Sword](https://github.com/969981/SWSH_Resources/actions/runs/47782050994/artifacts/16043591069) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47782050994/artifacts/16041539181)，各约2.67MB，7天保留。下一优先事项是对5条入向引用做原生指令和控制流归属审计，而非扩大候选计数。

## V0.10 专项修订（2026-12-07）

[专项文档](gsae-v0.10.md) / [运行记录](https://github.com/969981/SWSH_Resources/actions/runs/47789609665)。本轮直接下载 V0.9 剑盾两个 ZIP，逐文件核对 SHA256SUMS 通过，实际入向引用完全一致：00d86cb8、00d86e7c、00d87194 为 UNCONDITIONAL_CALL（is_call=1），022275e4 为 INDIRECTION，024122c0 为 DATA。此前零直接调用者只是旧图的结果，与原始引用冲突；不能视为没有调用者。原生指令和函数归属待本轮流水线核验。实际读取剑版 FUN_0153d5a0 及相关 C，确认状态由 load process 异步加载任务的 worker+0x350（4字节）产生，worker+0x2fa bit0 是完成标志，构造初始化结果1；0 可由任务创建失败/任务请求不匹配/空worker返回。任务包装大小0x10，工作对象分配0x380；请求类型在包装+0和worker+0x2fc。2/3仍只确认进入既有资料分支，4触发辅助回调及生成器，不给未经验证的业务命名。当前 UI 时机、保存持久化仍未知。V0.10 工具将审计精确引用窗口、worker表、候选结果写入及全量AMX清单。原始文件不改，PR未合并。

## V0.11 实际验收（2026-12-07）

[专项文档](gsae-v0.11.md)。V0.10 双版成功，953/953 剑版AMX完整解码，1599671指令、126490 Native调用、513去重导入、32候选注册对、10106调用关联。V0.11 [双版运行](https://github.com/969981/SWSH_Resources/actions/runs/47821943286) 成功，43项测试通过。三条BL的ELF字节独立核对一致，全部归入同一此前遗漏的FDE [00d86c60,00d87d74)，上层 this+0x68 为0至17的跳转表状态，与 this+0x94 加载结果不同。剑版上层数据指针引用 0264d6a8 尚待恢复注册关系。通用线程入口006d0600经vptr+0x40调用工作函数，循环至+0x2f8置位后以STLRB写+0x2fa=1。外层worker01560870及内层hashdb worker01561710由重定位确定；后者01561780写+0x338=2(成功)、4(路径类型检查不通过)、5(数据读取/校验/解析失败)。外层主存档或备份加载结果a==2且读取版本类候选字节<3时升为3；poke_trade结果b==4则辅助处理并归一2；最终max(0,a,b)在01560aa0写+0x350。0为任务异常等路径可能结果，1为初始化值；不能简单将4命名为新存档，5不能唯一命名为损坏。确认上层调用者根据结果切换状态（例如5->14，2/3->5），但具体UI时机和首次持久化仍未闭合。盾版内部worker独立匹配待补。原始资产不变。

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

## V0.12 实际双版状态机验收（2026-12-07）

[专项文档](gsae-v0.12.md)。下载并逐文件校验 V0.11 剑盾 ZIP，独立执行逐入口原生 CFG，18个入口、22条显式状态转换候选、21个写入PC完全一致。转换：0→1/3/14；1→2；2→16；3→4；4→5；5→6；6→1/7/16；7→8/10；8→9；9→5/12；10→11；11→5；12→13；13→16；14→15；16→17；15/17无显式写入。部分路径维持原状态或抵达未建模的末端调用；非完整路径可达性证明。State0 的加载结果2/3写上层3，5写14，其余写1；State9也可达State11共用的00d87194，故三处物理BL覆盖四个入口0/7/9/11。47项合成测试通过 [47824078919](https://github.com/969981/SWSH_Resources/actions/runs/47824078919)。新UI资源引用与回调槽位专项 [47824135527](https://github.com/969981/SWSH_Resources/actions/runs/47824135527) 已启动。具体画面、上层对象初始状态和首次保存仍UNKNOWN；原始游戏资源未修改。

## V0.13 final verified scene linkage — 2026-12-08

[Run 47951689996](https://github.com/969981/SWSH_Resources/actions/runs/47951689996) both jobs successful. Downloaded and independently checked all SHA256SUMS in Sword artifact 16119078877 and Shield artifact 16119021482. Raw FDE analysis examined 171/168 functions, respectively, and 57 executable relocation entries in three bounded table windows per edition (some entries may be neighboring tables, not 57 methods of one class). 

**Upper factory:** both editions have a raw direct BL at 00d8685c to 00d86960 from FDE 00d867c0..00d86958. The factory requests allocation 0x200 bytes with alignment 8 at 00d8682c/30/38, preserves returned object in X21, calls derived constructor, writes allocation metadata, takes handles from object +0x70/+0x78 and submits the object via Sword 01019670 / Shield 010196a0 at 00d8691c. These are static construction/registration witnesses; scheduler first invocation is not yet observed.

**State 1 scene:** 0271e508 resolves table header 0266ddd0 in both versions; primary address point 0266dde0 installed at 00d88b8c. The relocation at 0266de78 (header+0xa8, primary vptr+0x98) points to Sword 0107fb00 / Shield 0107fb30. The same primary table has offset +0x38 (header+0x48) pointing to Sword 00ff53c0 / Shield 00ff53f0. This method reads object+0x540, for zero sets it to 1 and executes LDR X8,[X19]; LDR X8,[X8,#0x98]; MOV X0,X19; BLR X8 at Sword 00ff53f0..00ff53fc / Shield 00ff5420..00ff542c. The State1 factory base constructor initializes +0x540=0; the exact store PC is to be checked in the raw base constructor body. The called function registers BackGround, LangSelect, PlayerSelect, Confirm, Entry, with the following raw name argument load and call PCs (Ghidra VA):

| component | Sword name load | Sword BL | Shield name load | Shield BL |
|---|---|---|---|---|
| BackGround | 0107feb8 | 0107fecc | 0107fee8 | 0107fefc |
| LangSelect | 0107ff20 | 0107ff34 | 0107ff50 | 0107ff64 |
| PlayerSelect | 0107ff88 | 0107ff9c | 0107ffb8 | 0107ffcc |
| Confirm | 0107fff0 | 01080004 | 01080020 | 01080034 |
| Entry | 01080058 | 0108006c | 01080088 | 0108009c |

This closes the static object/virtual-method link from State1 to the language and player selection scene initialization, independently in both versions. Registration order is not the same as first rendered screen. With State0 as initial constructed state, the locally proven non-2/3/5 load-result path generates ID32 before changing state to 1, hence before the State1 scene is allocated or its LangSelect registered. This is a **conditional static ordering proof**, not yet an unconditional claim about every clean-save startup: need to verify actual scheduler initial dispatch, clean-save load-result=4, whether previous language UI exists, and whether later code overwrites the ID before the first save. Runtime timing and persistence remain UNKNOWN.

Final artifacts [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47951689996/artifacts/16119078877) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47951689996/artifacts/16119021482). Sources startup_constructor.py, startup_raw_fde.py, gsae-constructor.yml. Original game assets unchanged, PR not merged.

## V0.14 累计研究补录

[专项文档](gsae-v0.14.md)。首次双版全ELF扫描发现4个生成器直接BL（2个不同调用者），唯一setter直接BL，24 raw getter、2 display getter、79 MyStatus data getter；61 scene roots无直接生成器路径，但619间接调用点及21偏移写入候选未穷尽。50项测试通过。新增第二调用者00d8b560和真实MyStatus块键0xf25c070e；详情如下。

## V0.14 final dual-edition acceptance — 2026-12-08

[Run 47956918432](https://github.com/969981/SWSH_Resources/actions/runs/47956918432) both jobs success; downloaded Sword artifact 16122300050 / Shield 16119694384 and verified every SHA256SUMS entry. Counts unchanged for original six anchors. Secondary caller 00d8b560 has no raw direct B/BL inbound but exactly one relocated pointer slot 0264d9d0 in both editions. GOT 0271e558 points to table header 0264d948; verified cleanup functions 00d8b800/870 install primary address point +0x10 and secondary +0xa0/+0xe0. Hence primary vptr 0264d958 and secondary generator caller slot primary+0x78. This establishes a distinct virtual method candidate; no scheduler invocation or scene identity yet. The second caller generates when its object+0x90 is zero, not when 1 or other nonzero; it accesses X1+0x90 optional object and invokes the same global Status generator. Do not assert it necessarily runs in normal new-game flow.

### MyStatus block serialization bridge
The game data key 02172854 is referenced via relocated pointer variable 0272a950. Verified actual raw bodies:
- Sword 01524a60 (Shield 01524a90): data pointer this+0x60, length 0x110, key pointer loaded at 01524aa0/01524ad0; BL 01524ab0 to 015253d0 (Shield +0x30). The generic reader searches key in 0x20-byte records, calls Sword 014fc5c0 with *data pointer and *capacity; validates type4 and encoded length <= capacity, then passes destination pointer to read-side virtual slot +0x10. Direction is load into provided data; final virtual method body still needs validation.
- Sword 01524af0 (Shield 01524b20): same data pointer and 0x110 length; key loaded at 01524b30 (Shield 01524b60), BL 01524b3c to 01524920 (Shield 01524b6c ->01524950). Generic keyed write path 01524920 selects existing entry (01524f70) or new entry (015251c0); both pass *data pointer and *length to 014fdc90. Verified Sword C: 014fdc90 writes type byte 4, four-byte length and payload via write-side virtual slot +0x18 into block stream, with size+5 capacity check. This supports serialization of the entire 0x110-byte MyStatus region including ID32 at data+0xa0; final stream copy methods and disk write/commit chronology still not proven. Shield top wrapper verified independently; downstream corresponding functions need independent comparison.
- The separate UI explicit appearance setters do not overlap ID32 in inspected routines. General indirect calls and bulk copies remain unresolved.
- Conclusion: static bridge from Status to keyed save-block serializer established; earliest generated ID equality to first durable save still UNKNOWN. Need trace 0264d948 class creation/dispatch and first save execution, then verify read-only runtime checkpoints. No original files modified.

Final artifacts [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47956918432/artifacts/16122300050) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47956918432/artifacts/16119694384).

## V0.15 第二身份对象与持久化边界（2026-12-08）

[专项文档](gsae-v0.15.md)，[双版最终运行](https://github.com/969981/SWSH_Resources/actions/runs/47960066964)，[53项测试](https://github.com/969981/SWSH_Resources/actions/runs/47959735007)。双版产物SHA验证通过。第二对象0x110字节/16对齐，00d8bc00构造，00d8aca0包装，00d8acd8直接BL，00d8bcbc初始化+90=0，安装0264d958主vptr；+48指向00d8ade0八状态机，+78指向00d8b560生成处理。State0检查上下文对象+562，非零则写2并公共递增至3（跳过State2）；零则调用+58并进入1。State1调用+60，条件通过进入2；State2在00d8af98实际虚调用+78，selector+90=0才生成，随后置上下文+562=1并进入3。正常新建是否经过该对象/共享标志及业务名称未证明。Status 0x170字节对象，主vptr026a8fa0；+38重置方法剑01524830/盾01524860，清零MyStatus全部0x110字节（含ID32）并调用键控写入，是否首次生成后执行未知；+40读/+48写，均唯一重定位且无直接BL。确认WriteFile 006e81c0、FlushFile 006e8258、CloseFile 006e8260、Commit 006e5dd4双版原生调用点；未证明MyStatus缓冲区与这些调用的实际连接或首次成功提交。329焦点函数/版，8表引用候选，20文件API直接分支，14文件API所属函数路径候选（不代表已闭合序列化到文件）。保留UNKNOWN，不修改原始游戏文件，PR未合并。

## V0.16 双初始化流程与上下文标志（2026-12-08）

[专项文档](gsae-v0.16.md)，[双版扩大扫描](https://github.com/969981/SWSH_Resources/actions/runs/47963973135)，[56项测试](https://github.com/969981/SWSH_Resources/actions/runs/47963555186)。剑盾产物逐文件SHA校验通过。每版1046个直接偏移覆盖候选（663读/383写）、1457全局上下文地址引用候选、7个目标直接调用、614个焦点函数、31个明确立即数候选；仅四个精确字节访存，其中字符串终止符排除。全局初始化00103b8c写入PTR_DAT_02710848持有的管理器，00103be4初始化管理器；剑0101a8a0/盾0101a8d0分配0xcb0字节上下文，构造剑010040a0/盾010040d0清零+562（剑010043fc/盾0100442c），注册管理器+90（剑0101acb8/盾0101ace8）。第一生成从全局管理器+90取对象；第二状态机从调度参数+90取对象，参数同一实例待证。第二State0读00d8ae48，State2写1于00d8afb8。第一路径未发现直接字节置位，不排除间接/计算/整块写。重大修正：第一18状态机State16于00d87bd8 BL 00d8aaa0，创建第二对象并提交；00d8ab94把request[0]写入第二对象+90覆盖构造默认0。State16默认0，HashFlag 0x7b290bcb4a8185b7为真或特定LoadResult2/3分支设1；具体业务标志名未定。第二流程flag非零跳过State2；flag零且等待通过、selector零才生成，selector1则不生成；State2无论是否生成均置flag1。因此不能将+562直接命名为两个流程共享ID生成标志，更不能认定语言选择前的ID等于首次持久化ID。后续需闭合调度参数、标志别名写入及正常新建路径。原始文件不变，PR未合并。

## V0.16 最终补充验收：计算地址清零及调度器构造
[第三轮双版本运行 47964394888](https://github.com/969981/SWSH_Resources/actions/runs/47964394888) 成功；Sword artifact 16125306061、Shield artifact 16125970091 已下载并逐文件 SHA256 验证。两版均审计618个焦点函数，1046个直接偏移候选（663读、383写）、1457全局上下文地址候选、7个锚点调用；扩展立即数候选剑32/盾50（并非真实标志访问次数）。
剑版 01006730 的原生指令 01006d70 ADD X8,X19,#0x561，后续 01006e58 STRH WZR,[X8]，覆盖 Context+561/+562，盾版对应 01006da0/01006e88。该函数由管理器创建上下文后通过 thunk 01006720/01006750 调用，证实第二个初始化清零来源，不能仅靠直接STRB扫描。该候选对象的构造清零与第二状态机置1已分别确认；第一路径是否间接置位仍 UNKNOWN。
调度容器构造剑010194a0/盾010194d0：保留构造参数X1于X20；剑010194c8/盾010194f8 STR X20,[X19,#0x60] 将父管理器保存于容器+60。调用方管理器初始化 C 中该构造函数的X1=param_1。容器+78/+80初始化清零，后续第一和第二对象注册分别写入这些槽位。由此补充父管理器关系，但尚未恢复调度器实际将父管理器传入 State 更新函数X1的指令，不能视为同一动态实例的最终证明。
最终产物：[剑](https://github.com/969981/SWSH_Resources/actions/runs/47964394888/artifacts/16125306061) / [盾](https://github.com/969981/SWSH_Resources/actions/runs/47964394888/artifacts/16125970091)。原始游戏文件不变，PR #6 未合并。结论仍为条件性的两阶段生成模型，首次持久化和正常新建路径的最终ID等值性未知。

## V0.17 游戏通关标志与Request（2026-12-08）
[专项文档](gsae-v0.17.md)。原始system_flags.tbl记录197/380为 FSYS_GAME_CLEAR_RIGHT_AFTER，独立计算自定义FNV-1a 64得到7b290bcb4a8185b7，raw文件偏移6235 Hash、6245名称。双版全ELF四处完整Hash常量；953剑版AMX代码/数据展开无误、0直接Hash/名称匹配。59项测试通过。Hash为通关后标志，不是角色确认完成或ID生成完成标志。State16查询为真或LoadResult为2/3的相关路径Request1，否则Request0；正常无存档未通关且LoadResult4持续到State16的条件性Request0预测成立，但实际运行未观测。新置位和清除函数见下。
## Final V0.17 full-body acceptance (2026-12-08)
[Run 47976837774](https://github.com/969981/SWSH_Resources/actions/runs/47976837774) both editions success; both ZIPs downloaded and every SHA256SUMS entry verified. Each edition: 8 focused full FDE bodies, 311 generic B/BL references to selected roots (including all generic query/set/clear API references, NOT 311 accesses to this flag), 2 relocation slots. Four materializations, 953 AMX expansions, zero errors and zero exact script matches unchanged.
- Full State16 body confirms alternate query 00d87758 and clear 00d87afc with X1=X21 and X0=XZR (null manager fallback; no assumption valid). Combined with table above this makes eight reviewed static call PCs per edition, two query, two set, four clear, not runtime counts.
- Sword setter owner 00ee02d0..00ee0588, Shield 00ee0300..00ee05b8. Both set paths share manager+1b8 flag map and converge; after setting key, retrieves Status from global save manager+1e8, reads byte at Status+106, ORs bit3 (0x08), writes it back at Sword 00ee03d4/Shield 00ee0404. Thus actual code pairs named post-clear flag with a Status progress-like bit; the exact official name of that bit not proven. Calls Sword 01562f30(1) and 0102ab50 earlier in same owner; no trainer ID setter call seen in reviewed local sequence. A raw tail B at Sword 00ee05a0 / Shield 00ee05d0 targets setter owner; its own upstream dispatch remains unknown.
- Sword clearer 00ee0c70..00ee0d2c, Shield 00ee0ca0..00ee0d5c; independently relocated slot 02661030 targets clearer, no raw direct B/BL inbound. It reads context parameter+90, retains/releases and clears the flag via manager+1b8 on two alternate paths. Need identify table/object and caller before naming exact scene.
- V0.16 raw State16 and 00d8ab94 parameter-copy evidence retained. Flag name/producer support expectation of false for fresh uncompleted play, not proof of runtime map contents. Local request=0 if flag false and LoadResult not 2/3, request1 otherwise; full path feasibility, actual state16 values, context flag provenance and durable save equality remain UNKNOWN. No original game assets changed, PR #6 remains unmerged.
Final artifacts [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47976837774/artifacts/16130761173) / [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47976837774/artifacts/16130806461).

## V0.18 只读运行时采证准备（2026-12-08）
[专项文档](gsae-v0.18.md)。未连接可运行的剑盾模拟器，真实新建游戏实测0轮，实际生成次数UNKNOWN。新增 runtime_id_trace.py 双版探针清单、scripts/swsh_id32_gdb_capture.py 硬件断点采证、test_gsae_v18.py 10项合成测试及原始ELF静态验收流水线。core 5探针/full 22探针；生成入口LR区分两阶段，setter前后同线程匹配Status地址及ID32，full验证CSPRNG四字节输出；标记语言界面与角色确认、记录Request、context标志、MyStatus序列化/文件API。单次观察不能证明没有其他写入；保存UI/通用Commit不能证明首次存档数据已持久化。无真实运行结果，原始游戏资产不变，PR #6未合并。

## Final static acceptance
[Run 47980520077](https://github.com/969981/SWSH_Resources/actions/runs/47980520077) both editions success; 22/22 exact four-byte native probes verified against original ELF SHA, 44/44 total. Both artifact ZIPs downloaded and SHA256SUMS checked: [Sword](https://github.com/969981/SWSH_Resources/actions/runs/47980520077/artifacts/16132531800), [Shield](https://github.com/969981/SWSH_Resources/actions/runs/47980520077/artifacts/16130874308). Report source STATIC_ELF_ONLY, runtime_observed=false. Capture script syntax check passed; actual GDB target insertion, register reads, timing and runtime capture not tested. 69 synthetic tests passed, actual game runs 0. Runtime conclusion remains UNKNOWN.

## V0.19 Context+0x562 生命周期及共同调度器（2026-12-08）

[专项文档](gsae-v0.19.md)，[最终双版运行](https://github.com/969981/SWSH_Resources/actions/runs/48022214993)，[72项合成测试](https://github.com/969981/SWSH_Resources/actions/runs/48022178823)。双版实际ELF SHA及产物SHA256SUMS校验通过；每版46个调度相关FDE。剑01019740/盾01019770读取容器+78当前对象、+60父管理器，调用剑01018fe0/盾01019010；剑01019050/盾01019080通过主vptr+48调用业务状态机，X1保持父管理器。完成后剑0101988c/盾010198bc将待处理+80对象转入+78。确认两阶段共享父管理器参数，若manager+90未替换则同一Context。V0.19生成器实参别名搜索每版3个函数摘要、202/1247/191个抽象状态、0个覆盖+562的写入见证；正控2个清零见证均通过。生成器3次调用helper（剑01006fdc/fec/ffc），helper调用leaf的第三处剑0100b410经栈重载未被自动别名传播覆盖，已保留原生证据。未穷尽全局重取、UI/异步路径、堆栈别名、虚调用、整块复制及对象替换。正常新建期间始终为0尚未证明，实际运行0轮。建议只读硬件watchpoint从第一次Setter完成后跟踪到第二State0。原始文件不变，PR未合并。

## V0.20 角色创建组件及Manager+0x90（2026-12-08）

[专项文档](gsae-v0.20.md)，[双版运行](https://github.com/969981/SWSH_Resources/actions/runs/48055669978)，[75项合成测试](https://github.com/969981/SWSH_Resources/actions/runs/48055712195)。双版原始ELF及产物SHA校验通过。LangSelect/PlayerSelect/Confirm/Entry分别0x600/0x5e0/0x5f0/0x5d0字节对象，主vptr 0266f198/0266f298/0266ef50/0266f080，各17个主虚表槽，共68槽34独立FDE目标。剑LangSelect+50 0108bd40在0108bec8写组件+5f4，PlayerSelect+50 0108c3f0在0108c3f4写组件+5cc=1，Confirm+50 0108a8c0在0108a8fc写组件+5e8=1/2；Entry+40 0108b0c0尾调00ffa290，+50为RET。盾对应+30。不能把组件this视为Context，也未恢复确切事件Hash名/消费者。每版178个有界直接BL邻域函数、537间接分支点；26646个全局GOT页候选、10603拥有者FDE、1400保留报告、1552未决效果。全局指针链传播发现Manager+90两个写入见证，均在初始化函数：剑0101acac清零、0101acb8赋新Context，盾+30；全局holder 00103b8c安装Manager、0010874c/001087cc清空。替换机制存在，正常角色创建期间是否再次调用未知。有限扫描未见Context+562写入证据；没有栈/堆别名、整块复制、虚调用/尾调用完整闭包及时间证明。未发现确认的UI替换路径或新非零写入，不等于不存在。实际运行0轮，二次生成仍为条件性结论。原始文件不变，PR未合并。

## V0.21 角色确认事件消费者与场景完成门槛（2026-12-08）

[专项文档](gsae-v0.21.md)，[最终双版运行](https://github.com/969981/SWSH_Resources/actions/runs/48058986393)。两版原始ELF及产物SHA256校验通过。每版342本地FDE、89表窗目标、1180焦点函数体、2091字段访问候选（16本地）、1439原生直接B/BL候选、3消费者重定位槽、62管理器相关FDE。button_00/01原始ELF名称及游戏FNV-1a64分别匹配4e037850425419da/4e03795042541b8d，Confirm+5e8写1/2；是/否文字绑定未知。剑LangSelect任务init01089030、consumer01089180，PlayerSelect init01087fe0、consumer01088130，Confirm init01085720、consumer01085970（盾+30）；按真实组件名Hash查找并保存组件指针到task+78/+78/+88，消费者对应重定位0266eb50/0266e810/0266e560，主vptr+40。Confirm消费结果写本地task+90，等待子任务清理后01085b24返回1。Entry Hash46013ec08bdf7153及两个初始化01089640/01089e70已确认，未证明Confirm结果直接选择Entry。上层State2通过0101b5e0（盾0101b610）读取[parent+60]+108，非空等待，空则初始化盒名并00d87aec写State16，随后00d87bd8提交第二对象。未确定Entry结束与该任务指针清零的连接，完整调用链仍未闭合，实际游戏运行0轮。原始文件不变，PR未合并。

## V0.22 场景编排器及场景栈计数（2026-12-08）
[专项文档](gsae-v0.22.md)，[最终双版运行](https://github.com/969981/SWSH_Resources/actions/runs/48064987343)，原始ELF和双版产物SHA256通过，78项测试/14指令锚点每版成功。15任务工厂，16自动命名分支selector+手工复核终止selector State_Loading_End=5799e592d9144073，230函数体，965个+108无符号立即数重叠写候选（6相关，不等于同对象写入），2215直接B/BL候选。剑00ff5798调用已完成任务的+40方法，00ff57b4调用scene+0xc0=01080210并传入旧任务X1，Confirm selector tail010808d4->01080cc0，类型token GOT02723ed8与Confirm任务+30类型方法一致，01080d1c读task+90，result1->01083430->State_Intro_End，其他->01083570->State_FromCoToNi。确认按钮接受/返回业务含义，直接UI文案绑定仍未知。成功后原始状态链 Intro_End->Loading_First(Entry)->Loading_Top->CardCreate->ForcedWait->Loading_End(Entry)->null successor；场景队列耗尽/完成条件满足，scene+540=5并返回1，cleanup+58最终返回1。Manager+60分配0x140、派生ctor0101c740/base00773ce0，+100数组、+108计数、+110容量（纠正前版任务指针说法）。初始State1读取Manager+60传00d88880，00d88948提交pending到owner+68；owner+38方法00774070传owner+c0到00774630追加，007746ac计数+1/resize00774914。00774110生命周期更新/清理调用scene+40/+58，完成后移除顶部对象并00774220/00774258计数减1；00773d14构造清零、00773de4析构清零。首个State2等场景栈空，写State16于00d87aec。该链在正常成功及无其他场景情况下成立，不等于所有新建流程必然；实际UI时序、异步副作用、Manager+90和Context+562完整不变性仍待验证。实际游戏运行0轮，PR未合并。

## V0.23 最终确认后加载生命周期与卡片ID（2026-12-08）
[专项文档](gsae-v0.23.md)，[双版运行](https://github.com/969981/SWSH_Resources/actions/runs/48099430885)，两版原始ELF及产物SHA校验通过，81/81测试、27/27指令锚点每版成功，6任务虚表、226独立焦点FDE。剑CardCreate 01083d00获取SaveManager+288，01083e08->0168e720（盾0168e7b0），构建器从SaveManager+1e8获取MyStatus，0168e8f8->01524d10读取Status+100并取模1000000，0168e8fc写缓冲+1c，01083e18->014fba10复制0x1c4到卡片+60，显示ID位于卡片+7c。生成器自身010071f4/010071f8/01007208亦刷新同一显示ID缓存，条件性第二生成不必留下旧卡片ID。Loading_First记录tick，Loading_Top等待12组资源就绪，ForcedWait每10次更新检查累计整数秒>4（从Loading_First开始，非额外5秒）。Loading_End 01089974->0107f990->01524df0取得MyStatus payload，00cc1760 index7/10写payload+40/+58即对象+a0/+b8，不覆盖ID32对象+100。Loading_End四局部状态完成后返回1。8个标志偏移重叠候选（1读7写）在0x588加载子对象及0x450/0x7e0嵌套资源对象，不是已恢复全局Context路径；00d6ac2c真正取得Context，00d6ac4c读取Context+60而非+562。深度3有界直接调用图未发现六任务调用ID Setter/reset/load或Context setup/Manager init，但间接/异步/堆别名/深度边界未闭合。实际运行0轮，二次生成仍条件性，原始游戏文件不变，PR未合并。

## V0.24 新建存档三条件联合验证（2026-12-09）
[专项文档](gsae-v0.24.md)，[双版最终运行](https://github.com/969981/SWSH_Resources/actions/runs/48205719451)。初始及扩展双版流水线成功，最终各11文件SHA256SUMS核验通过。84测试（初始运行），48原生锚点、7局部CFG切片509抽象状态、48条件组合、27标志map偏移候选、4重定位槽16直接入向候选。正常无main及poke_trade、加载线程成功完成则内层4/4，外层辅助4转2取max=4。第一对象ctor00d869c0 STP覆盖+94清零，00d87dc4保存真实加载返回值；假设正常0->1->2->16路径，局部别名扫描未发现后续覆盖+94写入，另State6恢复路径00d87268清零不在该路径。第一对象init00d86b60取得SaveManager+1b8，必要时00d86bec加载资源及00d86c20->01512760创建map+9f0。旗标类vptr026a8940+38/+40/+48对应剑01510350/01510620/01510bb0，reset按系统资源记录遍历、015104b4写布尔值0，节点插入0151368c清零（盾高地址+30），支持新建game-clear标志默认false；注册向量实际成员及后续load副作用仍待证。原始0215ff50三对动态写入键仅Let's Go Pikachu/Eevee/Quest游玩标志，0215ff80的47项查询表均无GAME_CLEAR_RIGHT_AFTER。State16 flagfalse且load4时00d87970写request0，至00d87bd8无本地调用/重叠写；00d8ab94复制对象+90。Context初始0已确认，第二State0读取时仍为0、Manager+90身份及资源就绪需实测，不能宣称三个条件必然联合成立。结论CONDITIONAL_ONLY，实际运行0轮，原始文件不变、Draft PR未合并。

## V0.25 三条件与两次Setter联合运行时采证（2026-12-09）
[专项文档](gsae-v0.25.md)，[双版CI](https://github.com/969981/SWSH_Resources/actions/runs/48246883600)。新建scripts/swsh_joint_lifecycle_gdb.py、tools/gsae/joint_lifecycle_trace.py、tests/test_gsae_v25.py及专项workflow；每版100/100合成测试（新增16），18阶段/13独立原生地址与原始ELF字节匹配，GDB脚本语法编译通过；双版manifest产物SHA256校验通过。分阶段只安装一个执行硬件断点；first Setter后至第二Context实际判断分支C8AE54期间支持sampled（无数据watch）、flag（Context+562一个硬件watch）、identity（另加4个对象指针槽watch，需目标容量）。LoadResult初写C87DC4、State16通关判断C87068及请求C87BD8、selector写前/后C8AB94/98、Context实际W22及对象身份、State2 handler C8B560、两次生成器LR/CSPRNG/Setter前后值、Context置1后C8AFBC形成同一有序JSONL。监视变化后恢复亦记作矛盾；同值两次Setter区分实际写入次数与值变化。离线校验区分采样/监视区间/观察矛盾/不完整，不把合成输入当运行证据。真实模拟器运行0轮，GDB目标适配和硬件watch支持尚未实测；V0.24条件性结论不升级，首次存档持久化UNKNOWN。原始文件不变，Draft PR未合并。
