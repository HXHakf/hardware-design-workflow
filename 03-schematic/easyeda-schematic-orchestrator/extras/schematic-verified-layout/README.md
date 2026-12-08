# 独立原理图审查

简体中文 · [English](README.en.md)

从同版原理图、预期连接和实测几何复核物理引脚、逻辑网络、线条与文字。这个 Skill 配合原理图绘制使用，给出可定位的通过项、问题项和缺测项。

![从 STM32 的 PB6 追踪到 BMP280 的 SCL，分别核对引脚、网络与图面](assets/readme/schematic-review.svg)

## 检查结果长什么样

仓库的 LED 合成用例使用两针输入、串联电阻和 LED 构造三个可对照的场景。正确连接通过，断线和未获授权的跨模块实体导线分别触发对应规则。

![已复跑的合成审查结果，正确场景通过，open-net 与 module-physical-crossing 反例被拒绝](assets/readme/audit-output.svg)

| 核对内容 | 输出中能看见什么 |
| --- | --- |
| 引脚和网络 | 预期连接、实际连通、明确 NC 与断线位置 |
| 几何与跨模块规则 | 交叉、绕线、跨框或未获授权的连续主路径 |
| 原生导图审阅 | 文字与标签方向、模块顺序、可读性及未覆盖项目 |

可以再检查公开的 NMOS 历史导图。后续复审记录了右侧模块框与三行文字的交叠，说明一次连接核对和后续图面规则可以给出不同结论。 [原生图纸及复审说明](../../docs/images/README.md#nmos-低侧开关)

## 离线复现

从本 Skill 目录生成一组审查输入、正例报告与反例报告。为每次运行选用一个新的输出目录。

```sh
python3 scripts/led_demo.py --out runs/led-audit-demo
```

输出包括 `scene-report.json`、`broken-report.json` 和 `bridged-readability-report.json`。这些结果来自合成用例。审查自己的项目时，从同版导出件和原生导图逐项对照。

[执行说明](SKILL.md) · [可读性规则](references/readability-gate.md) · [回到原理图绘制](../../README.md)
