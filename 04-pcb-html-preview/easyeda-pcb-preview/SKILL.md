---
name: easyeda-pcb-preview
description: 从嘉立创 EDA 专业版的 PCB 生成离线 2D／3D 布局预览，试排器件、调整去耦电容位置、检查飞线与丝印并导出候选。用同版 PCB 和已核对的工况估算供电回流、近场 EMI 风险和温升。
---

# 04 PCB 布局 HTML 预览

原理图转板的任务先核对本版 BOM、网表与用户成本确认。未确认时暂停转板、同步、建板和概念试排。只读核对已有 PCB、从独立 PCB 快照开始的预览按用户原范围执行。

从已有板框、封装和焊盘的 PCB 接手。接收原理图交付的网表、BOM、位号和机械约束，核对目标 PCB 已导入对应版本。用户已有 PCB 或原生快照时，以该板为输入。缺少 PCB 时先说明需准备的板框和封装，准备或导入工程变更按该工程的授权执行。

从原理图交接时，以下 `preview.py` 命令加 `--netlist "$RUN/design.enet"`，保留 `preview/parity.json`。有差异时先看 `schematic_parity.py` 的逐脚结果。仅有 PCB 时可直接试排，标记网表未核对。详见[改版与核对](../../05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md)。

局部调整去耦电容时，用实际位号和焊盘号核对供电脚、回流路径与已有铜线，按项目依据设置 `satellites` 距离约束。保留本次使用的布局技能目录，交给 05 的同一套脚本处理候选。

## 布线前停下

展示真实位置、接口朝向、安装与插拔空间，指出改动和仍需用户决定的风险。布局页的初始快照与浏览器里移动后的候选不同。已选摆位获准写回后，核对保存、重开、回读的实际布局。等用户明确同意按这版布线，按 [PCB 入口](../../05-pcb-layout/easyeda-pcb-layout/SKILL.md#布线前停下)登记。未同意前只查已有铜，不先试布线、放过孔或铺铜。

## 自动补充摆位建议

需要分析已采集的板时，在阶段 05 的 `preview.py` 命令加 `--auto-constraints`。手工 `--constraints` 中的归属、锁定、孔和禁布区优先。不确定的关系留在 `constraint-review.json`。按[自动约束与设计复核](../../05-pcb-layout/easyeda-pcb-layout/references/pcb-design.md)核对近邻焊盘和实际电流路径。自动约束不触发布线或写回。

## 建板前的概念试排

需要比较板框和主器件位置时，从 PCB 布局 Skill 打开 `assets/layout-planner.html`，用内置例子或载入概念布局 JSON。已有 JSON 时可运行 `python3 scripts/make_layout_project.py project.json -o layout-planner.html`。概念页用示意封装试排，检查外围件自动贴放、通道拥挤和关键网络距离。确认意图后，再从相应版 PCB 快照生成可交接的摆位候选。

## 读取并试排

1. 合成样板和已采集的快照可离线用。现场用 `LCEDA-Pro doctor` 和 `LCEDA-Pro session list` 核对桌面会话。按 [PCB 布局入口](../../05-pcb-layout/easyeda-pcb-layout/SKILL.md) 的 `official_pcb.py snapshot` 绑定运行模式、工程和 PCB。已有云版本按分支 UUID 绑定，公网个人项目也可由命令新开窗口，从官方默认编辑分支采集。板有修改时重新采集 `board.json`。
2. 从 Skill 列表定位 `easyeda-pcb-layout` 的目录，在该目录使用 `scripts/preview.py`。按它的「从 PCB 打开可视化」读取命令、锁定件和外围件关联格式。已保存同版的 OBJ、原生 DRC 和制造图按需附在预览上。
3. 打开本地 `layout.html`，检查安装孔、板框、接口朝向、关键外围与封装净空，分别查看顶底面丝印。2D 和 3D 共用试排姿态，示意器件高度仅用于查看布局。记录原生几何缺测、已有走线和其他影响移动的条件。
4. 用页面「导出」保存待审阅的摆位 JSON，交付可打开的预览及候选。试排、撤销和导出均在本地发生。

从 PCB 布局 Skill 目录生成最小预览，`RUN` 指向私有运行目录。

```sh
python3 scripts/preview.py --board "$RUN/board.json" --out "$RUN/preview"
```

## 同版 PCB 的物理场验证

用与布局快照同版、含 `.epru` 的 `.epro2` 或已核对的板级数据包作为 `BOARD_INPUT`。对照原理图和工况核对电源起点、负载供电与接地引脚、平均与峰值电流、层叠、干扰源及功耗，再写入 `verify.json`。缺项使用模型默认值时，先标明假设。

从 PCB 布局 Skill 目录运行。归档内有多块板时加 `--pcb` 指定唯一板名。

```sh
python3 scripts/epro_to_verifier.py "$BOARD_INPUT" \
  --verify-json "$RUN/verify.json" -o "$RUN/verifier.html"
```

打开「电流与回流」「电磁」「温度」三页签，核对输入与结论。电磁页可切换近场受扰地图和平面谐振模态，后者需要电源／地平面对。温度页可用分屏比较相同功耗下的散热方案。有同轮出图记录、源板与铜包摘要以及明确工况时，按上述核对说明填入 `verify.json` 的 `inputs`，再加 `--copper`。来源不足时保留无铜皮估算。量化远场辐射和 EMC 验收需相应求解或实测。将验证页、板版本与工况留在项目私有运行目录。

## 交给 PCB Layout

交付原始 `board.json`、配套 `preview/project.json`、实际导出的候选 JSON、目标 PCB 与板版本、关键位置改动和未解决冲突。有约束、局部走线预览或物理场验证时，附相应输入、页面和报告。用户只要求看布局时，交付到 HTML 即可。用户选中候选并授权写入时，由 `easyeda-pcb-layout` 用同版数据生成写回计划和复验结果。
