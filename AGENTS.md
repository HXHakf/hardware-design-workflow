# 嘉立创 EDA 五阶段工作流

按用户要完成的阶段进入。已有可核验的需求、选型、原理图或 PCB 可以直接作为对应阶段的输入。

1. [用户需求](01-requirements/easyeda-hardware-requirements/SKILL.md) 将用户原话整理成可用于选型的规格和验收指标。
2. [选型](02-part-selection/schematic-part-selection/SKILL.md) 核实工况、完整型号、封装及采购情况，交付已选和待决清单。
3. [原理图绘制](03-schematic/easyeda-schematic-orchestrator/SKILL.md) 以已确认的电路方案和实际器件库为基础执行，并核对原理图、网表、BOM 和图面。
4. [PCB 布局 HTML 预览](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) 从已有 PCB 快照生成交互页和候选摆位。
5. [PCB Layout](05-pcb-layout/easyeda-pcb-layout/SKILL.md) 核验已选候选和写入范围，在桌面全在线客户端写回并复验。按授权继续局部布线或双层板制造文件检查。

在每段交接中保留对应的设计版本、未决条件和现场验证状态。已有工程的目标确认、读写权限和恢复办法沿用各阶段的规则。将项目快照、工程标识和交付证据保存在 `runs/` 或工作区外的项目目录，提交时使用合成样本。
