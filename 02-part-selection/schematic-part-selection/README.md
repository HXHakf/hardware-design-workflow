# 02 选型 · EPD7.3 R19

[回到首页 · 02 选型](../../README.md#02-选型) · [English](README.en.md) · [执行说明](SKILL.md)

**两个版本都需要 3.3 V。** Web 版用 U7 升降压，TF 版用 U11 降压。选装的零欧电阻决定哪一路接入主控的常供电网络。

| 位号 | 完整型号与封装 | 立创编号 |
| --- | --- | --- |
| U7 | TPS631000DRLR<br>SOT-583-8 | C5219190 |
| U11 | TPS562242DRLR<br>SOT-5X3-6 | C19272253 |
| U10 | TP4056-42-ESOP8<br>ESOP-8 | C16581 |
| R130、R132 | 0603WAF0000T5E<br>0603 | C21189 |

这些是 R19 基础 BOM 的记录。复用时核对原厂手册中的输入范围、负载能力、温升和推荐外围，再按同一采购编号确认库存、交期和价格。

[![R19 电源区，R130 和 R132 的输出汇入 3V3_AON](../../examples/epd73-r19/images/power.webp)](../../examples/epd73-r19/images/power.webp)

**装配决定**　Web 版装 R130，TF 版装 R132。两颗只能装一颗，同时装会把两路输出连在一起。

## 开始使用

按工况查手册的具体页码，核对封装后缀、库符号、供应商编码和数量档。给每个候选标明已选或待定，再交给绘图。

[立创商城取证指南](references/lcsc-research.md)

[下一步 · 03 原理图](../../03-schematic/easyeda-schematic-orchestrator/README.md)
