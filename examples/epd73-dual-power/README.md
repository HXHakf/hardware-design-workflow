# EPD7.3 · 双版本共用电源

这块 7.3 英寸电子纸相框通用板为 Web 版和本地 TF 卡版共用。两版共用电池接口，按装配版本使用对应的 3.3 V 稳压支路。P1–P5 和 PCB1 来自嘉立创 EDA 的「双版本共用电源」分支。

2026-12-06 从当前分支导出原理图，并以同一当前工程的 PCB 回读生成两面图。

[返回硬件设计工作流](../../README.md#真实工程图)

## 原理图

### P1 · 主控与调试

主控、供电和下载调试相关电路。

[![P1 · 主控与调试](drawings/p1-controller.webp)](drawings/p1-controller.webp)

### P2 · 外设接口

电子纸、TF、音频和 IMU 接口。展示版隐去右下图框的历史字段。

[![P2 · 外设接口](drawings/p2-interfaces.webp)](drawings/p2-interfaces.webp)

### P3 · 电池、USB 与充电

两版共用 J6 电池接口和 USB 接口，Web 版设有 TP4056 锂电充电支路。

[![P3 · 电池、USB 与充电](drawings/p3-battery-usb.webp)](drawings/p3-battery-usb.webp)

### P4 · 双版本 3.3 V 稳压

Web 版单节锂电用 TPS631000 升降压，TF 版四节 AAA 用 TPS562242 降压。两条支路按装配版本选装。

[![P4 · 双版本 3.3 V 稳压](drawings/p4-regulators.webp)](drawings/p4-regulators.webp)

### P5 · 外设电源控制

按外设分路控制的电源支路。

[![P5 · 外设电源控制](drawings/p5-peripheral-power.webp)](drawings/p5-peripheral-power.webp)

## PCB1

按当前 PCB 的板框、焊盘、过孔和走线渲染，底面按翻板视角展示。铺铜和器件钻孔细节未绘入。

### PCB1 · 顶面

板框、器件位置与顶面布线的回读渲染。

[![PCB1 · 顶面](drawings/pcb-top.webp)](drawings/pcb-top.webp)

### PCB1 · 底面

翻板后的底面布线回读渲染。

[![PCB1 · 底面](drawings/pcb-bottom.webp)](drawings/pcb-bottom.webp)

## 验证范围

图册记录设计图与 PCB 回读视图。图纸未附本轮电气、打样或样机验收结果。
