---
name: easyeda-pcb-preview
description: 从嘉立创 EDA 专业版 PCB 快照或合成输入生成离线 2D／3D 布局页与物理场预览，比较摆位并交付带版本的候选。
---

# 04 PCB 双预览

已有板的输入为已保存 PCB、板框和封装、原理图版本、网表、BOM 以及机械约束。新板尚未建 PCB 时，可用布局 Skill 的 `make_layout_project.py` 做概念试排，并记录待确认的包络和机械约束。

1. 合成样板可离线用。现场读取先核对桌面客户端「全在线」模式、窗口、工程和 PCB 文档。使用 `easyeda pcb dump --include-copper` 从目标板采集快照。
2. 从同版 PCB 生成布局页。通过 `auto_constraints.py` 提出关联约束，结合实际接口、板框和禁布区确认约束，再用 `preview.py` 输出 `layout.html`。
3. 从同一版工程导出 `.epro2` 或准备同版 `board-pack.json`。结合电源树明确源端、负载、电压、电流和环境条件，然后用 `epro_to_verifier.py` 输出 `verifier.html`。有已核对同版的铜包时叠加实铜。回流、EMI 和温升用于估算和定位检查点，工程验收以 DRC、计算或独立仿真和实测证据为准。
4. 查看顶底面、接口朝向、安装孔、器件净空和丝印；导出已选候选。报告数据缺失、推断值与待核对条件。

完整命令在 `easyeda-pcb-layout/references/procedures.md` 的 §1 与 §9。从宿主 Skills 列表定位该目录，其中 `examples/` 提供合成演示。

交给 PCB Layout 时带上同版 `board.json`、`preview/project.json`、实际导出的摆位候选、`verify.json` 及适用的约束与检查结果。工程版本或选中候选变化时重新核对；取得针对该板和候选的写入授权后再执行。
