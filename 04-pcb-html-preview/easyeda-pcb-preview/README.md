# PCB 布局预览

简体中文 · [English](README.en.md)

用已有板框、封装和焊盘的 PCB 快照生成一张本地交互页。在相同板身上比较器件位置、角度与安装面，把选中的位置导出给写回阶段。

## 同一块合成板的两种视图

**2D 顶视图**用来检查板框边缘、器件间距、焊盘和丝印。示例中可以看到安装孔 H1、接口 J1 和主器件 U1。

![实跑的合成板 2D 顶视图，展示板框、安装孔和器件焊盘](assets/readme/pcb-2d.webp)

**3D 视图**用来观察封装姿态、板侧和高度关系。合成板预览使用示意封装高度。已有同版官方装配模型时，可以随快照一并加载。

![相同合成板的 3D 布局，显示板框、接口、主器件和安装孔](assets/readme/pcb-preview.webp)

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

同一版 PCB 可生成第二张离线页面 `verifier.html`。每个分析视图都可切换 2D／3D。下方回流图来自五器件合成板，其余三张来自验证器自带的四层 BLE IMU 示例。

### 供电去程、地回流与电流密度

选择负载后，暖色表示供电去程，冷色表示地回流。可查看电流密度、回路面积、去耦距离，以及有铜皮数据时的直流压降估算。

![合成 PCB 的电流与回流视图，显示按负载计算的供电回路和模型结论](assets/readme/verifier.webp)

### 近场 EMI 受扰地图

在「电磁 → 受扰地图」切换板面，单独查看天线、射频走线或电感，或叠加干扰源。右侧列出敏感器件的相对受扰等级及主要来源。量化远场辐射和 EMC 验收需要相应求解或实测。

![四层合成板的 EMI 受扰地图，显示天线、射频走线和电感对敏感器件的相对影响](assets/readme/emi-map.webp)

### 电源／地平面谐振

在「电磁 → 平面谐振」选择模态。图中可读节线、波腹与估算谐振频率。3D 振型会放大便于观察，可将模态频率与工作频率或时钟谐波对照。此视图需要模型里有电源与地平面对。

![四层 BLE IMU 示例的 3D 平面谐振振型，右侧列出各模态的估算频率](assets/readme/plane-resonance.webp)

### 温升与散热对比

分屏比较自然对流基线和启用散热后的板温及器件结温。可调整环境温度、外壳、风速、器件散热器和铺铜方案。图中对照的是同功耗下的自然对流与 1 m/s 风冷。

![合成板温度对比，左侧自然对流，右侧启用 1 m/s 风冷，使用同一温度标尺](assets/readme/thermal-comparison.webp)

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

![BLE IMU 合成项目的概念试排，显示主器件、外围件、器件托盘与布线复杂度](assets/readme/concept-placement.webp)

![同一试排的 2D 拥挤热力图，显示主芯片与 Flash 之间的通道压力](assets/readme/concept-congestion.webp)

克隆后在浏览器打开 [`assets/layout-planner.html`](../../05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) 即可试排内置示例。已有概念布局 JSON 时，从 PCB 布局 Skill 目录运行 `python3 scripts/make_layout_project.py project.json -o layout-planner.html`，也可用 `--check` 校验输入。

[执行说明](SKILL.md) · [合成板约束](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json) · [进入 PCB 写回](../../05-pcb-layout/easyeda-pcb-layout/README.md)
