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

同一版 PCB 可生成第二张离线页面 `verifier.html`。可在 2D 和 3D 间切换，按负载查看供电去程与地回流，定位干扰源和敏感器件，比较温升和器件结温。电磁图显示近场相对强度，可用于布局比较。量化远场辐射和 EMC 验收需要相应求解或实测。

![合成 PCB 的电流与回流视图，显示按负载计算的供电回路和模型结论](assets/readme/verifier.webp)

从仓库根目录运行以下命令，并在浏览器打开生成的页面。

```sh
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/epro_to_verifier.py" \
  "$pcb_skill/examples/synthetic-board-pack.json" \
  --verify-json "$pcb_skill/examples/synthetic-verify.json" \
  -o runs/pcb-verifier-demo/verifier.html
```

项目输入使用与布局快照同版的 `.epro2`（包含 `.epru`）或板级数据包。归档中有多块 PCB 时，用 `--pcb` 指定板名。按实际电源树、供电与接地引脚、负载电流、叠层和功耗填写 `verify.json`，并记录采用的默认值。布线前可按候选路径估算。已有同一版 PCB 的栅格化铜皮数据包（含 `grid` 和 `cov`）时，用 `--copper` 叠加实际铜几何进行简化分析。

[执行说明](SKILL.md) · [合成板约束](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json) · [进入 PCB 写回](../../05-pcb-layout/easyeda-pcb-layout/README.md)
