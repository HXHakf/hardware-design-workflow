---
name: hardware-workflow-schematic
description: 将已确认的硬件需求与选型交给 EasyEDA Schematic Orchestrator，完成嘉立创 EDA 原理图设计、连接回读和 PCB 阶段交接。
---

# 03 原理图与独立审图

本阶段调用 [EasyEDA Schematic Orchestrator](https://github.com/HXHakf/easyeda-schematic-orchestrator)。读取它的 [AI 安装指南](https://github.com/HXHakf/easyeda-schematic-orchestrator/blob/bb19a6196600ef1d5d05e2175bd33c931358decf/docs/AI-SETUP.md)，先确认本机已有的 `eso`、`easyeda` 和 Connector 是否满足工作流。按上游指南安装或更新。

1. 输入需求记录及已选 BOM。确认核心 IC 和含 IC 模块的完整订货型号、封装、原厂应用电路及证据页码。落实关键电源和接口条件。
2. 按上游 Skill 编写设计契约，明确目标工程、页面与验收范围。现场写入前取得对具体方案和页面的授权，遵循上游对测试页面及本轮实例的限制。
3. 以官方应用电路为依据，绑定器件库、物理引脚和实际封装。依次执行上游计划、放置、布局、连接和验证流程。关键保存检查保存成功、重开和新鲜回读，再对账位号、物理引脚、网络、NC 和 BOM。
4. 交付对应版本的图面、网表、BOM、位号和封装，以及独立审图记录。当前没有现场写入能力时，输出离线设计和逐脚连接表，标明现场待验证。

将确认过的原理图版本、器件清单、机械约束和未决项交给 `easyeda-pcb-preview`。已有 PCB 要查明板框与封装是否同步了这版原理图。
