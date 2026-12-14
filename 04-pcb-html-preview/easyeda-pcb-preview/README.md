# 04 布局 · EPD7.3 R19

[回到首页 · 04 布局](../../README.md#04-布局) · [English](README.en.md) · [执行说明](SKILL.md)

**先看开口，再看高度。** R19 板框外接尺寸为 66.167 × 53.467 mm。左侧找屏幕接口，左下看 TF 卡座，底边定位 USB-C。检查插拔方向、四个安装孔和板边净空，再用三维视图查看器件相对位置。

| 2D · 接口与焊盘 | 3D · 器件占位示意 |
| :---: | :---: |
| [![2D · 接口与焊盘](../../examples/epd73-r19/images/layout-2d.png)](../../examples/epd73-r19/images/layout-2d.png) | [![3D · 器件占位示意](../../examples/epd73-r19/images/layout-3d.png)](../../examples/epd73-r19/images/layout-3d.png) |

两张图都由同一份 R19 快照生成。三维高度和外形是估算值，装壳前要用真实模型复核。试排时导出候选 JSON，连同 `board.json`、`project.json` 和对应网表交给写回阶段。

## 跑一遍

从仓库根目录运行。这个示例从合成板生成可离线打开的预览。

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/preview.py" \
  --board "$pcb_skill/examples/synthetic-board.json" \
  --constraints "$pcb_skill/examples/synthetic-constraints.json" \
  --out runs/pcb-preview-demo
```

打开 `runs/pcb-preview-demo/layout.html`。切换 2D／3D、翻到另一面，试排器件，再点「导出」得到候选。保留同一源版的 `board.json`、`project.json` 和导出的候选 JSON，标出尚待解决的净空、丝印或飞线问题。

现场采板按桌面客户端的实际模式、工程和 PCB 标签核对。用户确认候选并授权写入后，交给布局 Skill 复验。

## 物理场验证

建板前可用 `layout-planner.html` 试排板框、固定孔、禁布区和外围器件。布局后用 `verifier.html` 比较供电与回流、近场 EMI、平面谐振和散热。平面谐振需要电源与地平面对。估算值取决于叠层、铜皮和工况，R19 本次没有做实物测量。

### 供电去程、地回流与电流密度

选择负载后，暖色表示供电去程，冷色表示地回流。可查看电流密度、回路面积、去耦距离，以及有铜皮数据时的直流压降估算。

### 近场 EMI 受扰地图

在「电磁 → 受扰地图」切换板面，单独查看天线、射频走线或电感，或叠加干扰源。右侧列出敏感器件的相对受扰等级及主要来源。量化远场辐射和 EMC 验收需要相应求解或实测。

### 电源／地平面谐振

在「电磁 → 平面谐振」选择模态。可查看节线、波腹与估算谐振频率。3D 振型会放大便于观察，可将模态频率与工作频率或时钟谐波对照。此视图需要模型里有电源与地平面对。

### 温升与散热对比

分屏比较自然对流基线和启用散热后的板温及器件结温。可调整环境温度、外壳、风速、器件散热器和铺铜方案。内置示例可比较同功耗下的自然对流与 1 m/s 风冷。

### 复跑示例

从仓库根目录运行以下命令，并在浏览器打开生成的页面。

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/epro_to_verifier.py" \
  "$pcb_skill/examples/synthetic-board-pack.json" \
  --verify-json "$pcb_skill/examples/synthetic-verify.json" \
  -o runs/pcb-verifier-demo/verifier.html
```

项目输入使用与布局快照同版的 `.epro2`（包含 `.epru`）或板级数据包。归档中有多块 PCB 时，用 `--pcb` 指定板名。按实际电源树、供电与接地引脚、负载电流、叠层和功耗填写 `verify.json`，并记录采用的默认值。布线前可按候选路径估算。有可信同轮导出记录时，把板文件和铜包摘要写入 `verify.json` 的 `inputs`，按[同版核对说明](../../05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md)加 `--copper`。缺少来源或实测工况时将分析范围写清。

要直接体验平面谐振，在克隆后用浏览器打开 PCB 布局 Skill 下的 [`assets/layout-verifier.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-verifier.html)，切到「电磁 → 平面谐振」。内置例子使用四层叠层。

## 建板前的概念试排

从板框、固定孔和禁布区起步。将主芯片或接口放到板上，去耦电容、晶振等外围件会随主件自动贴放。可看拥挤热力图、关键网络长度和出线压力，再导出概念布局 JSON 供后续设计。

克隆后在浏览器打开 [`assets/layout-planner.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) 即可试排内置示例。已有概念布局 JSON 时，从 PCB 布局 Skill 目录运行 `python3 scripts/make_layout_project.py project.json -o layout-planner.html`，也可用 `--check` 校验输入。

[执行说明](SKILL.md) · [合成板约束](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json)

[下一步 · 05 布线与制造](../../05-pcb-layout/easyeda-pcb-layout/README.md)
