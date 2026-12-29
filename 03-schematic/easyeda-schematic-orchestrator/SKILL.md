---
name: easyeda-schematic-orchestrator
description: "从一句功能需求设计嘉立创 EDA 专业版原理图，也可补全、修改和整理原理图。完成选型、方案确认、连接、紧凑布局及独立图面验收。原生读写通过官方 LCEDA-Pro，支持已授权的本地目标页和全在线个人默认工程。"
metadata:
  version: "0.8.1+stack.20261229"
---

# 原理图设计

从实际问题和已确认资料接手。只委托原理图时交付原理图，不因同工程含 PCB 自动转板。自行选择架构、分区、验证计算和工具。项目专有事实、适用工况和原厂证据可按需复用，通用知识不要求预先建库。

- 关键器件核实完整型号、封装、引脚和工作边界。按[方案与权限](references/design-contract.md)确认，辅助件按实际委托选择。改版先用同版原件核对增删。
- 本地工程用 `eso` 和桌面官方 CLI，限定已授权的工程与图页，保留回退。个人默认在线工程按[全在线入口](references/online-design.md)使用 `eso-online`。已有编辑、目标或版本变化先核差异。
- 交付前保存、重开并独立核对网表、BOM、图面和电气连接。按[回读与恢复](references/live-recovery.md)处理写入中断，禁止盲目重放。没有原生回读时说明范围。
- 整板委托在原理图完成后列明[同版成本](references/design-contract.md#同版成本复核)，本人确认后再转 PCB。布局完成后先展示给本人，取得布线决定再继续。两次决定分开。

[命令与按需检查](references/schematic-operations.md) · [安装和自检](docs/AI-SETUP.md) · [离线审图](extras/schematic-verified-layout/SKILL.md)
