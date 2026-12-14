# 01 需求 · EPD7.3 R19

[回到首页 · 01 需求](../../README.md#01-需求) · [English](README.en.md) · [执行说明](SKILL.md)

> 做一款 7.3 英寸墨水屏相框，联网版用单节锂电、能上传照片，离线版用四节 AAA、从 TF 卡读图，两款共用一块双层板。

**先分清哪些条件共用，哪些必须按版本决定。** R19 的两种相框共用双层板、ESP32-S3、屏幕接口和 USB 下载通路。电池不同，充电电路和稳压器的装配也跟着变。

| 需求 | Web 联网版 | TF 离线版 |
| --- | --- | --- |
| 照片来源 | 网络上传 | 本地 TF 卡 |
| J6 电池输入 | 带保护板的单节锂电 | 四节 AAA |
| 板上充电 | 装 U10 及外围 | U10 不贴 |
| 到板验证 | 上传、刷屏、充电与待机 | 读卡、刷屏与待机 |

**交付给选型**　把这些条件、续航目标和验证方法写进需求表。图纸能说明哪些外设可以断电，负载峰值、待机电流和实际续航要用样机测量。

[![EPD7.3 R19](../../examples/epd73-r19/images/r19-zh.webp)](../../examples/epd73-r19/images/r19-zh.webp)

## 开始使用

记录原话、硬性约束、假设和验证方法。电池项目把刷屏和无线发射放到同一条时间轴，按重叠窗口估算峰值。

以下是合成负载示例。

```sh
p=01-requirements/easyeda-hardware-requirements/scripts
python3 "$p/power_budget.py" "$p/power-overlap-example.json"
```

上面的命令从仓库根目录执行，参数是合成样例，不代表 R19 电流实测值。

[下一步 · 02 选型](../../02-part-selection/schematic-part-selection/README.md)
