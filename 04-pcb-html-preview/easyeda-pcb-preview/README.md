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

[执行说明](SKILL.md) · [合成板约束](../../05-pcb-layout/easyeda-pcb-layout/examples/synthetic-constraints.json) · [进入 PCB 写回](../../05-pcb-layout/easyeda-pcb-layout/README.md)
