# 嘉立创 EDA 五阶段工作流

按用户要完成的阶段进入。已有可核验的需求、选型、原理图或 PCB 可以直接作为对应阶段的输入。

1. [用户需求](01-requirements/easyeda-hardware-requirements/SKILL.md) 将用户原话整理成可用于选型的规格和验收指标。
2. [选型](02-part-selection/schematic-part-selection/SKILL.md) 核实工况、完整型号、封装及采购情况，交付已选和待决清单。
3. [原理图绘制](03-schematic/easyeda-schematic-orchestrator/SKILL.md) 以已确认的电路方案和实际器件库为基础执行，并核对原理图、网表、BOM 和图面。
4. [PCB 布局 HTML 预览](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) 从已有 PCB 快照生成交互页和候选摆位。
5. [PCB Layout](05-pcb-layout/easyeda-pcb-layout/SKILL.md) 核验已选候选和写入范围，使用桌面官方 CLI 在已核对的本地副本或在线分支写回并复验。按授权继续局部布线或双层板制造文件检查。

## 按委托范围推进

先查已有资料和用户原话，分清使用场景、硬约束和本次交付点。方向未定时，说明一个会改变设计的具体取舍，推荐可验证的做法。可以先试排或比较共同部分。方向已定时直接推进，缺项只影响依赖它的步骤。

- “辅助件你选”表示委托查证。保留待选功能，核实型号、封装和具体工况，随设计汇总依据。关键器件与变更见[选型与审阅](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md)。
- “只看方案”停在方案。若已委托整板，独立审图结束后把同版证据交给 PCB 阶段。原理图写入要核实本地文件、模式和图页。通过审阅的版本如需沿用，按[迭代记录](03-schematic/easyeda-schematic-orchestrator/references/workflow-assistance.md)复查证据。
- “按这版继续布线”先核对方案、原话和工程版本。按[实际网络分批](05-pcb-layout/easyeda-pcb-layout/references/19-design-gate.md)，每批检查后继续。证据改变时复核受影响的步骤。记录方案决定、写入工程、交付制造资料和实际下单需要分别判断权限。

改版先核实器件和板版本，按相同数量比较材料、装配和测试成本。需要排查换宽、装配干涉、电感或丝印时，按[离线 PCB 复核](05-pcb-layout/easyeda-pcb-layout/references/pcb-quality.md)选用相应检查，缺测项单独交接。

## 常用任务怎么接手

- “从零做一块双层板”“做一块 USB-C 5 V 转 3.3 V 的双层板”等整板需求从 01 开始。保留用户原话、交付终点和运行目录，续做时先看上次保存的工程版本、回读结果和未完成动作。已有已确认图纸时从对应交接处继续。
- “调一下去耦电容位置”从 04 试排，核对电容与目标供电脚的网络、距离及已有走线。仅预览到此结束。已选定摆位并授权写回时进入 05，保存重开后逐焊盘复核。只调整外壳、固件或查看进度时保持原任务范围。
- 原理图转板时，04 和 05 使用同一份 `easyeda-pcb-layout/scripts` 和同版 `.enet`。从预览到写回计划、执行、验证都传入 `--netlist`。更换网表后重新预览。仅有 PCB 快照时注明未做图板核对。

在每段交接中保留对应的设计版本、未决条件和现场验证状态。已有工程的目标确认、读写权限和恢复办法沿用各阶段的规则。将项目快照、工程标识和交付证据保存在 `runs/` 或工作区外的项目目录，提交时使用合成样本。
