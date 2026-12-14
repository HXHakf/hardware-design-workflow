# 独立审图 · EPD7.3 R19

[回到首页 · 独立审图](../../../../README.md#独立审图) · [English](README.en.md) · [执行说明](SKILL.md)

**用两条时钟线做交叉检查。** P1 页主控 U1 的 6 脚是屏幕时钟，8 脚是读卡时钟。到 P2 页按网名查找终点。表中的 P1.5 指 TF 卡座的 5 脚，P1 在这里是器件位号。

| 网络 | 需要对应的脚号 | 顶 / 底层线段 | 过孔 |
| --- | --- | --- | --- |
| EPD_SCLK | U1.6、J9.5、R23.1 | 7 / 7 | 2 |
| SD_SCLK | U1.8、P1.5 | 7 / 2 | 2 |

[![屏幕时钟为黄色，读卡时钟为绿色](../../../../examples/epd73-r19/images/net-clock.webp)](../../../../examples/epd73-r19/images/net-clock.webp)

**审图记录**　按同版图纸检查真实脚号、网络标签、跨框导线、交叉接点和文字可读性。R19 的 410 个焊盘归并为 399 组位号与脚号，网表逐组一致，其中 27 组两边网名均为空，仍需确认悬空意图。时序与信号质量另行验证。

## 审阅方法

用 LED 合成电路复现正确接线、断线和跨模块连线三种情况，分别查看 `scene-report.json`、`broken-report.json` 和 `bridged-readability-report.json`。

## 离线复现

从本 Skill 目录生成一组审查输入、正例报告与反例报告。为每次运行选用一个新的输出目录。

```sh
python3 scripts/led_demo.py --out runs/led-audit-demo
```

输出包括 `scene-report.json`、`broken-report.json` 和 `bridged-readability-report.json`。这些结果来自合成用例。审查自己的项目时，从同版导出件和原生导图逐项对照。

[执行说明](SKILL.md) · [可读性规则](references/readability-gate.md) · [回到原理图绘制](../../README.md)

[下一步 · 04 布局](../../../../04-pcb-html-preview/easyeda-pcb-preview/README.md)
