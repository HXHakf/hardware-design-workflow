# 需求整理

简体中文 · [English](README.en.md)

把产品描述或改板要求整理成选型能直接使用的规格表。优先确认会改变电路拓扑、器件型号、接口或板框的条件。

![STM32 与 BMP280 样例的 3.3 V 供电、100 kHz I²C 和 SWD 调试约束](assets/readme/requirements.svg)

## 一句话进来，规格表出去

> 我要做一块 STM32F103C8T6 + BMP280 裸芯片的传感器板。外部稳压 3.3 V，I²C 100 kHz，保留 SWD 调试。

| 收到的条件 | 交给下一阶段的记录 |
| --- | --- |
| 功能与已指定器件 | STM32 通过 I²C 读取 BMP280，传感器形态为裸芯片 |
| 供电与接口 | 外部稳压 3.3 V，I²C 100 kHz，保留 SWD |
| 板框和装配 | 待确认板框尺寸、安装孔位置及接口朝向 |
| 验收办法 | 在目标供电下检查传感器识别及读数，检查调试口能否连接 |

用户已指定的条件作为硬输入保留。峰值电流、装配和采购要求按已知情况记录来源，缺失条件按对设计的影响排序。示例可以对照仓库的 [STM32 与 BMP280 输入](../../03-schematic/easyeda-schematic-orchestrator/examples/requirements.json)。

## 开始使用

把用户原话、现有图纸或 BOM、希望交付到哪一步一起交给 Skill。做改版时，注明应沿用的接口、结构和器件。得到 `requirements.md` 或任务内需求表后，把已确认条件、待决问题和验收方式交给选型。

[执行说明](SKILL.md) · [进入器件选型](../../02-part-selection/schematic-part-selection/README.md)
