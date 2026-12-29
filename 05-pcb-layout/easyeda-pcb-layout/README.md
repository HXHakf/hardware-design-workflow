# 05 布线与制造 · EPD7.3 R19

[回到首页 · 05 布线与制造](../../README.md#05-布线与制造) · [English](README.en.md) · [执行说明](SKILL.md)

**先展示布局，等用户同意按本版布线。** [核对审核版本及层序](SKILL.md#布线前停下)。 逐段规划走线，写入后保存重开，复查位号、角度、安装面、焊盘和已有铜线。下图左边是顶面，右边是翻板后的底面，省略铺铜、丝印和部分钻孔细节。

[![PCB1 正反面，1,259 段直线和 232 个过孔](../../examples/epd73-r19/images/layers.webp)](../../examples/epd73-r19/images/layers.webp)

| Web · R130 | TF · R132 |
| :---: | :---: |
| [![Web · R130](../../examples/epd73-r19/images/net-web.webp)](../../examples/epd73-r19/images/net-web.webp) | [![TF · R132](../../examples/epd73-r19/images/net-tf.webp)](../../examples/epd73-r19/images/net-tf.webp) |

**两个版本都要能用 USB 下载。** 从 J3 出发，D+ 经 R83 到 U1 的 14 脚，D− 经 R82 到 13 脚。U6 保留在两个装配版本中。

[![USB 数据线，黄色 D+，绿色 D−](../../examples/epd73-r19/images/net-usb.webp)](../../examples/epd73-r19/images/net-usb.webp)

### 为什么 DRC 报告为零仍不能投板

[![R19 制造文件审阅页，顶层丝印待复核](../../examples/epd73-r19/images/preflight.png)](../../examples/epd73-r19/images/preflight.png)

| 核对内容 | 这次实际读到了什么 |
| --- | --- |
| [逐脚核对](references/revision-checks.md) | 410 个焊盘按位号和脚号归并成 399 组，与原生网表逐组匹配。其中 27 组两侧网名均为空，仍需核对设计意图。 |
| 原生 DRC | 0 项。 |
| Gerber 与钻孔 | 1,259 段直线全部匹配，3 份钻孔程序。导出文件中的 G90 指令位置有提示。 |
| 贴片坐标 | 133 条记录。TF 卡座 P1 的中心相对参考点沿 X 偏移 −0.05 mm，贴片前核对基准。 |
| **顶面丝印待复核** | 工具无法可靠分辨 14 项文字对应的实际笔画，包括 BAT、EPD 和极性标记。制造预检停在这里。逐项看原始丝印层，确认可读性和间距。 |
| **版本清单待确认** | 编辑器只返回 Basis，基础 BOM 有 55 个分组、133 个位号，含两条支路。分别核对两版的 BOM、不贴装清单和贴片坐标后才能用于装配。 |

**先解决两件事。** 对照顶层原始丝印检查 BAT、EPD、极性等 14 项标记，再从 Basis 分别核对 Web 和 TF 的选装清单。上图来自 2026 年 12 月 14 日的设计复核，未下单或验证实板。

## 一处焊盘偏移如何被发现

合成用例把 J1 的候选中心换算为官方坐标中的器件锚点。计划给出的锚点为 X 52 mil、Y 230 mil，旋转 180°。对齐的模拟读回通过了 5 个器件、14 个焊盘的检查。当 J1 的 1 号焊盘在 X 方向偏移 1 mil 时，同一检查返回具体的不匹配位置。

在本 Skill 目录可以复跑这条几何回归。示例离线核对模拟读回。

```sh
python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn
```

## 摆位与布线前的检查

从[PCB 设计规范](references/pcb-design.md)核对装配空间、板框、功率器件、回流和标记。在预览命令中加 `--auto-constraints` 可获得候选归属和待核对的器件。原生快照变化后重新生成。可选在线入口见[全在线工程核对](../../03-schematic/easyeda-schematic-orchestrator/references/online-design.md)。

## 离线规划布线

从本目录执行。先排两条时钟线，再排 8 条数据线，最后安排两条控制线。这个合成样例没有审批记录，命令会列出待补项。

```sh
python3 scripts/design_gate.py batches examples/synthetic-routing-brief.json
```

真实任务按[方案核对与分批](references/19-design-gate.md)核实决定来源和当前版本，再用[逐段检查](references/16-routing-constraints.md)核对本批范围、线宽、折角与过孔。证据变化后重新核对。工具输出不能直接用作写入许可。额外的铜皮、KiCad 和出图工具可用 `uv run --with-requirements requirements-routing.txt python scripts/finish_lint.py --help` 试用。

本地双层直线板上，同网远处的走线不一定影响摆位。工具只有在快照、规则和几何完整，能确认所有走线都远离移动范围时才允许例外。移动前、保存前和重开后都须通过原生 DRC。此路径只做过离线验证。

## 上机时能交付什么

| 用户确认的任务 | 可检查的交付物 |
| --- | --- |
| 写回摆位 | 同版源板、所选候选、写回回执、保存重开的 PCB 快照和丝印检查 |
| 局部布线 | 指定焊盘对、实际线段与回读结果，以及源板版本 |
| 分层制造预检 | 原生 DRC、Gerber、钻孔、BOM 和贴片坐标的同版核对结果 |

实际写回使用本机官方 `LCEDA-Pro`。上机前核对会话、模式、工程和目标 PCB，按写入授权确定范围。打样前的制造文件应从回读确认的板版本导出。

制造预检生成离线的 `fab/review.html`，可叠看顶底铜、阻焊、焊膏、丝印、板框和钻孔，也可从报告定位匹配的焊盘。 [生成制造审阅页](SKILL.md#打样前核对制造文件)

[执行说明](SKILL.md) · [PCB 物理场验证示例](../../04-pcb-html-preview/easyeda-pcb-preview/README.md#物理场验证) · [现场复验记录](../../docs/official-cli-verification.md)
