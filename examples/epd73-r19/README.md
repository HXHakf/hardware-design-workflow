[返回工作流](../../README.md) · [English](README.en.md) · [原理图](#原理图) · [PCB](#pcb1) · [预检](#打样前复核)

# EPD7.3 R19 · 两款相框共用一块板

> Web 版用单节锂电，TF 版用四节 AAA。要共用板框、主控和 USB 下载接口，装配时能清楚地区分供电方案。

这是一份按设计结果整理的需求。以下图纸和读数来自嘉立创 EDA 专业版工程 **EPD7.3-通用版-revision19-电源与关键线**，2026 年 12 月 14 日重新导出。

[在线旋转与分层](https://hxhakf.github.io/hardware-design-workflow/?lang=zh) · [中英字幕演示片](https://hxhakf.github.io/hardware-design-workflow/media/r19.mp4) · [离线图册](explore.html)

## 两种装配方案

先看 J6 电池接口。两版用同一对引脚接入电池，充电和稳压的选择在后面。P3 标出充电器的装配条件，P4 说明两条稳压支路怎样接入常供电网络。

| 设计选择 | Web 联网版 | TF 离线版 |
| --- | --- | --- |
| 电池 | 带保护板的单节锂电 | 四节 AAA 电池盒 |
| 充电 | U10 · TP4056 | U10 不贴 |
| 稳压 | U7 · TPS631000 升降压 | U11 · TPS562242 降压 |
| 选装 | 装 R130，不装 R132 | 装 R132，不装 R130 |
| 继续追踪 | [Web 版两面走线](images/net-web.webp) | [TF 版两面走线](images/net-tf.webp) |

[![电源区放大，黄色为 Web 输出，蓝色为 TF 输出，绿色为常供电网络](images/power.webp)](images/power.webp)

U7 的完整型号为 TPS631000DRLR，U11 为 TPS562242DRLR，U10 为 TP4056-42-ESOP8。

**在板上找到这个决定。** 黄色的 `WEB_3V3` 接到 R130 的 1 脚，蓝色的 `TF_3V3` 接到 R132 的 1 脚。两颗电阻的 2 脚都通往绿色的 `3V3_AON`，再到主控 U1 的 2 脚。两颗电阻只装一颗，对应支路的外围器件也随版本选装。完整范围见 P3 和 P4。

## 原理图

点击图片查看大图。图纸来自本次原生 SVG 导出，网页展示版为 WebP。P2 隐去历史图框字段。

### P1 · 主控与调试

ESP32-S3-WROOM-1-N8R2 的 USB、屏幕和读卡信号从 U1 引出。先找 6 脚的 EPD_SCLK 和 8 脚的 SD_SCLK。

[![P1 · 主控与调试](images/sheet-1.webp)](images/sheet-1.webp)

### P2 · 屏幕与外设

屏幕和 TF 卡各有时钟网络。沿 U1 的 8 脚找到 TF 卡座 P1 的 5 脚。这里 P1 是器件位号。

[![P2 · 屏幕与外设](images/sheet-2.webp)](images/sheet-2.webp)

### P3 · 电池、USB 与充电

两版均保留 J3 的 USB 下载通路。U6 提供 USB 静电保护，R82 与 R83 分别连接 D− 和 D+。充电支路按版本装配。

[![P3 · 电池、USB 与充电](images/sheet-3.webp)](images/sheet-3.webp)

### P4 · 双版本稳压

对照 U7 和 U11 两组物料。判断哪条供电支路生效时，记得追到 R130 和 R132。

[![P4 · 双版本稳压](images/sheet-4.webp)](images/sheet-4.webp)

### P5 · 外设电源控制

屏幕、TF 卡、功放和麦克风分别受控。电路给固件留下分时上电的条件，待机电流还要实测。

[![P5 · 外设电源控制](images/sheet-5.webp)](images/sheet-5.webp)

## PCB1

板框外接尺寸 **66.167 × 53.467 mm**，两层铜。左图为顶面，右图为翻板后的底面。按 PCB1 实际坐标绘制，省略铺铜、丝印和部分钻孔细节，仅用于阅读布局与走线。

[![PCB1 顶面和翻转底面](images/layers.webp)](images/layers.webp)

[放大顶面](images/top.webp) · [放大底面](images/bottom.webp) · [USB 数据线](images/net-usb.webp) · [屏幕和 TF 时钟](images/net-clock.webp)

### 跟一条线走

从 U1 到 TF 卡座，`SD_SCLK` 在顶层有 7 段直线、底层有 2 段，经过 2 个过孔。屏幕时钟 `EPD_SCLK` 在两层各有 7 段，另有 2 个过孔。这些数字来自 PCB 图元统计，不能单独证明时序或信号质量。

[![黄色为屏幕时钟，绿色为 TF 时钟](images/net-clock.webp)](images/net-clock.webp)

## 打样前复核

| 核对内容 | 这次实际读到了什么 |
| --- | --- |
| [逐脚核对](../../05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md) | 410 个焊盘按位号和脚号归并成 399 组，与原生网表逐组匹配。其中 27 组两侧网名均为空，仍需核对设计意图。 |
| 原生 DRC | 0 项。 |
| Gerber 与钻孔 | 1,259 段直线全部匹配，3 份钻孔程序。导出文件中的 G90 指令位置有提示。 |
| 贴片坐标 | 133 条记录。TF 卡座 P1 的中心相对参考点沿 X 偏移 −0.05 mm，贴片前核对基准。 |
| **顶面丝印待复核** | 工具无法可靠分辨 14 项文字对应的实际笔画，包括 BAT、EPD 和极性标记。制造预检停在这里。逐项看原始丝印层，确认可读性和间距。 |
| **版本清单待确认** | 编辑器只返回 Basis，基础 BOM 有 55 个分组、133 个位号，含两条支路。分别核对两版的 BOM、不贴装清单和贴片坐标后才能用于装配。 |

[在自己的板上复跑制造预检](../../05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件) · [回到工作流](../../README.md)

公开案例只提供展示图和核对摘要。未发布源工程或生产文件，未在本次展示中下单或验证实板。

### 在本地运行板迹

在仓库根目录用 Python 3.10+ 执行下面两行命令，输出目录须为新目录。浏览器打开 `http://127.0.0.1:8175/?lang=zh`，按 Ctrl+C 停止服务。

```sh
python3 tools/build_showcase.py ../boardtrace-preview
python3 -m http.server 8175 --bind 127.0.0.1 --directory ../boardtrace-preview
```

无需连接 EDA。构建工具只复制演示所需的静态文件。用自己的双层板快照运行 `python3 tools/route_metrics.py board.json EPD_SCLK SD_SCLK` 时，请换成板上实际的网络名。统计要求走线和过孔记录完整，并能确认没有圆弧走线。
