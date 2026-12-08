---
name: easyeda-pcb-preview
description: 在本机嘉立创 EDA 专业版全在线模式读取已有 PCB，生成可离线打开的 2D／3D 布局 HTML，试排器件、查看飞线与丝印冲突，并导出候选坐标。适用于预览、比较和审阅摆位。
---

# 04 PCB 布局 HTML 预览

从已有板框、封装和焊盘的 PCB 接手。接收原理图交付的网表、BOM、位号和机械约束，核对目标 PCB 已导入对应版本。用户已有 PCB 或原生快照时，以该板为输入。缺少 PCB 时先说明需准备的板框和封装，准备或导入工程变更按该工程的授权执行。

## 读取并试排

1. 合成样板和已采集的快照可离线用。现场用 `LCEDA-Pro doctor` 和 `LCEDA-Pro session list` 核对桌面会话。按 [PCB 布局入口](../../05-pcb-layout/easyeda-pcb-layout/SKILL.md) 的 `official_pcb.py snapshot` 绑定运行模式、工程和 PCB。已有云版本按分支 UUID 绑定，公网个人项目也可由命令新开窗口，从官方默认编辑分支采集。板有修改时重新采集 `board.json`。
2. 从 Skill 列表定位 `easyeda-pcb-layout` 的目录，在该目录使用 `scripts/preview.py`。按它的「从 PCB 打开可视化」读取命令、锁定件和外围件关联格式。已保存同版的 OBJ、原生 DRC 和制造图按需附在预览上。
3. 打开本地 `layout.html`，检查安装孔、板框、接口朝向、关键外围与封装净空，分别查看顶底面丝印。2D 和 3D 共用试排姿态，示意器件高度仅用于查看布局。记录原生几何缺测、已有走线和其他影响移动的条件。
4. 用页面「导出」保存待审阅的摆位 JSON，交付可打开的预览及候选。试排、撤销和导出均在本地发生。

从 PCB 布局 Skill 目录生成最小预览，`RUN` 指向私有运行目录。

```sh
python3 scripts/preview.py --board "$RUN/board.json" --out "$RUN/preview"
```

## 交给 PCB Layout

交付原始 `board.json`、配套 `preview/project.json`、实际导出的候选 JSON、目标 PCB 与板版本、关键位置改动和未解决冲突。有约束或局部走线预览时附相应输入与报告。用户只要求看布局时，交付到 HTML 即可。用户选中候选并授权写入时，由 `easyeda-pcb-layout` 用同版数据生成写回计划和复验结果。
