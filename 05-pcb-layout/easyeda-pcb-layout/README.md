# PCB 写回与制造预检

简体中文 · [English](README.en.md)

把同版 PCB 的已选摆位候选转成写回计划。核对目标板和权限后，在授权范围内写入，保存重开，再用新读回检查位置、角度、安装面和焊盘。

![PCB Layout 的写回顺序，从绑定候选开始，经过写入与重开，到同版复验](assets/readme/pcb-writeback.svg)

## 一处焊盘偏移如何被发现

合成用例把 J1 的候选中心换算为官方坐标中的器件锚点。计划给出的锚点为 X 52 mil、Y 230 mil，旋转 180°。对齐的模拟读回通过了 5 个器件、14 个焊盘的检查。当 J1 的 1 号焊盘在 X 方向偏移 1 mil 时，同一检查返回具体的不匹配位置。

![离线对账示例，J1 焊盘 1 的预期 X 为负 16 mil，模拟读回负 15 mil 时被拒绝](assets/readme/pad-readback.svg)

在本 Skill 目录可以复跑这条几何回归。示例离线核对模拟读回。

```sh
python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn
```

## 上机时能交付什么

| 用户确认的任务 | 可检查的交付物 |
| --- | --- |
| 写回摆位 | 同版源板、所选候选、写回回执、保存重开的 PCB 快照和丝印检查 |
| 局部布线 | 指定焊盘对、实际线段与回读结果，以及源板版本 |
| 双层板制造预检 | 原生 DRC、Gerber、钻孔、BOM 和贴片坐标的同版核对结果 |

实际写回使用本机官方 `LCEDA-Pro`。上机前核对会话、模式、工程和目标 PCB，按写入授权确定范围。打样前的制造文件应从回读确认的板版本导出。

制造预检生成离线的 `fab/review.html`，可叠看顶底铜、阻焊、焊膏、丝印、板框和钻孔，也可从报告定位匹配的焊盘。 [生成制造审阅页](SKILL.md#打样前核对制造文件)

[执行说明](SKILL.md) · [PCB 物理场验证示例](../../04-pcb-html-preview/easyeda-pcb-preview/README.md#物理场验证) · [现场复验记录](../../docs/official-cli-verification.md)
