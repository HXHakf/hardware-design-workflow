# 嘉立创 EDA 五阶段工作流

按用户要完成的阶段进入。已有可核验的需求、选型、原理图或 PCB 可以直接作为对应阶段的输入。

1. [用户需求](01-requirements/easyeda-hardware-requirements/SKILL.md) 将用户原话整理成可用于选型的规格和验收指标。
2. [选型](02-part-selection/schematic-part-selection/SKILL.md) 核实工况、完整型号、封装及采购情况，交付已选和待决清单。
3. [原理图绘制](03-schematic/easyeda-schematic-orchestrator/SKILL.md) 以已确认的电路方案和实际器件库为基础执行，并核对原理图、网表、BOM 和图面。
4. [PCB 布局 HTML 预览](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) 从已有 PCB 快照生成交互页和候选摆位。
5. [PCB Layout](05-pcb-layout/easyeda-pcb-layout/SKILL.md) 核验已选候选和写入范围，使用桌面官方 CLI 在已核对的本地副本或在线分支写回并复验。按授权继续局部布线或双层板制造文件检查。

## 工程入口

- 本地工程、显式分支和个人默认在线工程按实际模式分别处理，先核对工程、Board、图页和权限。个人默认全在线绘图按[在线操作说明](03-schematic/easyeda-schematic-orchestrator/references/online-design.md)使用 `eso-online` 和 `pcb-online`。保持用户已有窗口和未保存内容，账号、版本、会话或正文变化立即停止对应写入。
- 已有原生快照可在阶段 05 用 `preview.py --auto-constraints` 提出器件归属建议。人工角色、锁定、禁布区等约束优先。查 [PCB 设计规范](05-pcb-layout/easyeda-pcb-layout/references/pcb-design.md) 复核板框、连接器、线宽、功率电感、丝印及回流。自动约束只用于辅助试排，自动布线需用户明确要求。

## 按委托范围推进

先查已有资料和用户原话，分清使用场景、硬约束和本次交付点。方向未定时，说明一个会改变设计的具体取舍，推荐可验证的做法。可以先试排或比较共同部分。方向已定时直接推进，缺项只影响依赖它的步骤。

- “辅助件你选”表示委托查证。保留待选功能，核实型号、封装和具体工况，随设计汇总依据。关键器件与变更见[选型与审阅](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md)。
- “只看方案”停在方案。若已委托整板，独立审图后按下节核价，确认本版成本后再交给 PCB 阶段。原理图写入要核实本地文件、模式和图页。通过审阅的版本如需沿用，按[迭代记录](03-schematic/easyeda-schematic-orchestrator/references/workflow-assistance.md)复查证据。
- “按这版继续布线”先核对方案、原话和工程版本。按[实际网络分批](05-pcb-layout/easyeda-pcb-layout/references/19-design-gate.md)，每批检查后继续。证据改变时复核受影响的步骤。记录方案决定、写入工程、交付制造资料和实际下单需要分别判断权限。

改版先核实器件和板版本，按相同数量比较材料、装配和测试成本。需要排查换宽、装配干涉、电感或丝印时，按[离线 PCB 复核](05-pcb-layout/easyeda-pcb-layout/references/pcb-quality.md)选用相应检查，缺测项单独交接。

## 原理图转 PCB 前确认本版成本

板上物料和外设分别选型、核价。保存重开后，从全部图页导出同版 BOM 和 `.enet`，核对料号、封装、位号、数量与不贴件。按约定批量列每套净用料、起订和购买倍数产生的余料、分摊、整批费用、预算差额及未报价项目。可用[成本复核](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md#同版成本复核)核对上次使用的文件和报价。

等用户明确确认本版成本后，再做转板、同步、画板框、概念试排、布局、布线或铺铜。已授权整板、已确认电路和预算内都不能替代本次确认。记录决定出处、批量、费用范围及版本。同版同成本续办沿用原决定。费用受换料、批量、工艺或价格影响时重报差额。仅改图面且核对成本未变时沿用。只读检查既有板和独立的 PCB 任务按原范围执行。成本确认不授权采购、投板或生产。

## 常用任务怎么接手

- “从零做一块双层板”“做一块 USB-C 5 V 转 3.3 V 的双层板”等整板需求从 01 开始。保留用户原话、交付终点和运行目录，续做时先看上次保存的工程版本、回读结果和未完成动作。已有已确认图纸时从对应交接处继续。
- “调一下去耦电容位置”从 04 试排，核对电容与目标供电脚的网络、距离及已有走线。仅预览到此结束。已选定摆位并授权写回时进入 05，保存重开后逐焊盘复核。只调整外壳、固件或查看进度时保持原任务范围。
- 原理图转板时，04 和 05 使用同一份 `easyeda-pcb-layout/scripts` 和同版 `.enet`。从预览到写回计划、执行、验证都传入 `--netlist`。更换网表后重新预览。仅有 PCB 快照时注明未做图板核对。

在每段交接中保留对应的设计版本、未决条件和现场验证状态。已有工程的目标确认、读写权限和恢复办法沿用各阶段的规则。将项目快照、工程标识和交付证据保存在 `runs/` 或工作区外的项目目录，提交时使用合成样本。
