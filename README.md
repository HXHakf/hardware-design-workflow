<p align="center">
  <img src="examples/epd73-r19/lab/mark.svg" width="28" alt="BoardTrace"> &nbsp; <strong>BoardTrace · 板迹</strong> &nbsp; / &nbsp; EasyEDA Pro &nbsp; · &nbsp; <strong>简体中文</strong> · <a href="README.en.md">English</a>
</p>

[![从一句话需求到 PCB 打样 · 17 秒 R19 工程回放](examples/epd73-r19/media/brief-zh.gif)](https://hxhakf.github.io/hardware-design-workflow/?lang=zh)

<p align="center">
  <strong><a href="https://hxhakf.github.io/hardware-design-workflow/?lang=zh">在线旋转 PCB ↗</a></strong> &nbsp;·&nbsp;
  <a href="https://hxhakf.github.io/hardware-design-workflow/media/r19.mp4">▶ 68 秒演示片</a> &nbsp;·&nbsp;
  <a href="#仿真实验室">仿真实验室</a> &nbsp;·&nbsp;
  <a href="#安装与使用">安装</a>
</p>

**用 AI 助手和嘉立创 EDA 专业版，把一句产品需求做成可编辑的原理图、PCB 和打样资料。** 可以从零开始，也可以从已有的 BOM、原理图或 PCB 继续。

> 做一款 7.3 英寸墨水屏相框，联网版用单节锂电、能上传照片，离线版用四节 AAA、从 TF 卡读图，两款共用一块双层板。

这是根据本工作流产出的 **EPD7.3 通用版 R19** 整理的需求。两种电池怎么共用一块板？顺着两颗零欧电阻，就能从原理图一路追到贴片清单。

## 快速开始

1. **不用安装，先玩一块板。** [打开板迹](https://hxhakf.github.io/hardware-design-workflow/?lang=zh)，选 Web 或 TF，然后点「分层」。拖动观察两层走线，再切换到时钟或 USB，查看长度、过孔和线宽。也可看[静态全图](examples/epd73-r19/images/r19-zh.webp)或下载仓库后打开 `examples/epd73-r19/explore.html`。
2. **跑一次检查**　在仓库根目录执行 `python3 tools/check_pcb_entry.py`（Python 3.10+）。看到 `PASS` 表示工具能核对合成样板的 14 个脚号，并拦截缺失或变更的网表。[生成可拖动的布局预览](#离线体验)
3. **做自己的板**　[安装所需技能](#安装与使用)，在支持 Agent Skills 的助手里打开仓库，发出上面的需求，换成你的产品、供电条件和交付目标。[整板与局部任务入口](AGENTS.md)

**一句话可以指定做到哪一步。** 比如“主控沿用原方案，辅助件你选，做到打样前预检，先别下单”。助手会查证辅助件，把需要你决定的取舍集中列出。整板任务在独立审图后按同版 BOM 和网表列出板料、外设及批量费用，等你[确认本版成本](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md#同版成本复核)后再转 PCB。只想看方案时，写明“先给方案”即可。[选型与本地页授权](03-schematic/easyeda-schematic-orchestrator/references/design-contract.md) · [布线分批](05-pcb-layout/easyeda-pcb-layout/references/19-design-gate.md)

## 先审布局，再布线

按项目选择层数和设计方法。保存重开后展示真实摆位，本人明确同意该版布线才继续。改位、改板框或换叠层只重审受影响的决定。仅改丝印或追加铜不重复审布局。见[审核与差异](05-pcb-layout/easyeda-pcb-layout/SKILL.md#布线前停下)和[多层板操作](05-pcb-layout/easyeda-pcb-layout/references/pcb-commands.md#获取新鲜叠层)。

层序来自原生物理叠层。独立离线演练覆盖 2、4、6 层正片信号层与普通通孔。自动求解只覆盖外层，内层逐段规划。其他层数、盲埋孔和负片内电层制造另验。介质厚度、阻抗和实际下单参数须核对板厂。以下示例沿用历史双层板。

## 从需求到双层板

[01 需求](#01-需求) · [02 选型](#02-选型) · [03 原理图](#03-原理图) · [独立审图](#独立审图) · [04 布局](#04-布局) · [05 布线与制造](#05-布线与制造)

点击阶段名在本页跳转。每一步下方都能展开操作方法。示例命令从仓库根目录执行，使用新的输出目录。

## 01 需求

**先分清哪些条件共用，哪些必须按版本决定。** R19 的两种相框共用双层板、ESP32-S3、屏幕接口和 USB 下载通路。电池不同，充电电路和稳压器的装配也跟着变。

| 需求 | Web 联网版 | TF 离线版 |
| --- | --- | --- |
| 照片来源 | 网络上传 | 本地 TF 卡 |
| J6 电池输入 | 带保护板的单节锂电 | 四节 AAA |
| 板上充电 | 装 U10 及外围 | U10 不贴 |
| 到板验证 | 上传、刷屏、充电与待机 | 读卡、刷屏与待机 |

**交付给选型**　把这些条件、续航目标和验证方法写进需求表。图纸能说明哪些外设可以断电，负载峰值、待机电流和实际续航要用样机测量。

<details>
<summary>在自己的项目中使用 · 01 需求</summary>

记录原话、硬性约束、假设和验证方法。电池项目把刷屏和无线发射放到同一条时间轴，按重叠窗口估算峰值。

以下是合成负载示例。

```sh
p=01-requirements/easyeda-hardware-requirements/scripts
python3 "$p/power_budget.py" "$p/power-overlap-example.json"
```

[阶段指南](01-requirements/easyeda-hardware-requirements/README.md) · [执行说明](01-requirements/easyeda-hardware-requirements/SKILL.md)

</details>

## 02 选型

**两个版本都需要 3.3 V。** Web 版用 U7 升降压，TF 版用 U11 降压。选装的零欧电阻决定哪一路接入主控的常供电网络。

| 位号 | 完整型号与封装 | 立创编号 |
| --- | --- | --- |
| U7 | TPS631000DRLR<br>SOT-583-8 | C5219190 |
| U11 | TPS562242DRLR<br>SOT-5X3-6 | C19272253 |
| U10 | TP4056-42-ESOP8<br>ESOP-8 | C16581 |
| R130、R132 | 0603WAF0000T5E<br>0603 | C21189 |

这些是 R19 基础 BOM 的记录。复用时核对原厂手册中的输入范围、负载能力、温升和推荐外围，再按同一采购编号确认库存、交期和价格。

[![R19 电源区，R130 和 R132 的输出汇入 3V3_AON](examples/epd73-r19/images/power.webp)](examples/epd73-r19/images/power.webp)

**装配决定**　Web 版装 R130，TF 版装 R132。两颗只能装一颗，同时装会把两路输出连在一起。

<details>
<summary>在自己的项目中使用 · 02 选型</summary>

按工况查手册的具体页码，核对封装后缀、库符号、供应商编码和数量档。给每个候选标明已选或待定，再交给绘图。

[立创商城取证指南](02-part-selection/schematic-part-selection/references/lcsc-research.md)

[阶段指南](02-part-selection/schematic-part-selection/README.md) · [执行说明](02-part-selection/schematic-part-selection/SKILL.md)

</details>

## 03 原理图

**从 J6 追到主控 U1。** P3 画出电池输入、USB 和充电支路。P4 的两路输出经过 R130 或 R132 接到 `3V3_AON`，再到 P1 页 U1 的 2 脚。P2 展开外设接口，P5 说明屏幕、TF 卡、功放和麦克风如何分别上电。

下方五页来自嘉立创 EDA 专业版原生导出。点击可放大，P2 隐去了历史图框字段。

| P1 · 主控与调试 | P2 · 屏幕与外设 |
| :---: | :---: |
| [![P1 · 主控与调试](examples/epd73-r19/images/sheet-1.webp)](examples/epd73-r19/images/sheet-1.webp) | [![P2 · 屏幕与外设](examples/epd73-r19/images/sheet-2.webp)](examples/epd73-r19/images/sheet-2.webp) |

**P3 · 电池输入、USB 下载与充电**

[![P3 · 电池与 USB](examples/epd73-r19/images/sheet-3.webp)](examples/epd73-r19/images/sheet-3.webp)

| P4 · 双路稳压 | P5 · 外设电源控制 |
| :---: | :---: |
| [![P4 · 双路稳压](examples/epd73-r19/images/sheet-4.webp)](examples/epd73-r19/images/sheet-4.webp) | [![P5 · 外设电源控制](examples/epd73-r19/images/sheet-5.webp)](examples/epd73-r19/images/sheet-5.webp) |

**交付给 PCB**　保存、重开并回读工程，保留同版图纸、原生网表 `.enet`、BOM 和封装。先确认工程、图页、器件库与写入范围，再执行落图。

<details>
<summary>在自己的项目中使用 · 03 原理图</summary>

用 `eso` 整理需求、查询知识库、核验器件和电路计划。核对目标图页与授权后，通过桌面官方 CLI 绘图，保存重开并比对。下列离线演示只生成设计草稿。

先按下方安装说明准备原理图运行环境。

```sh
(cd 03-schematic/easyeda-schematic-orchestrator && python3 scripts/demo_workflow.py --out runs/offline-design-demo)
```

[阶段指南](03-schematic/easyeda-schematic-orchestrator/README.md) · [执行说明](03-schematic/easyeda-schematic-orchestrator/SKILL.md)

</details>

## 独立审图

**用两条时钟线做交叉检查。** P1 页主控 U1 的 6 脚是屏幕时钟，8 脚是读卡时钟。到 P2 页按网名查找终点。表中的 P1.5 指 TF 卡座的 5 脚，P1 在这里是器件位号。

| 网络 | 需要对应的脚号 | 顶 / 底层线段 | 过孔 |
| --- | --- | --- | --- |
| EPD_SCLK | U1.6、J9.5、R23.1 | 7 / 7 | 2 |
| SD_SCLK | U1.8、P1.5 | 7 / 2 | 2 |

[![屏幕时钟为黄色，读卡时钟为绿色](examples/epd73-r19/images/net-clock.webp)](examples/epd73-r19/images/net-clock.webp)

**审图记录**　按同版图纸检查真实脚号、网络标签、跨框导线、交叉接点和文字可读性。R19 的 410 个焊盘归并为 399 组位号与脚号，网表逐组一致，其中 27 组两边网名均为空，仍需确认悬空意图。时序与信号质量另行验证。

<details>
<summary>在自己的项目中使用 · 独立审图</summary>

用 LED 合成电路复现正确接线、断线和跨模块连线三种情况，分别查看 `scene-report.json`、`broken-report.json` 和 `bridged-readability-report.json`。

```sh
(cd 03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout && python3 scripts/led_demo.py --out runs/led-audit-demo)
```

[阶段指南](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.md) · [执行说明](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/SKILL.md)

</details>

## 04 布局

**先看开口，再看高度。** R19 板框外接尺寸为 66.167 × 53.467 mm。左侧找屏幕接口，左下看 TF 卡座，底边定位 USB-C。检查插拔方向、四个安装孔和板边净空，再用三维视图查看器件相对位置。

| 2D · 接口与焊盘 | 3D · 器件占位示意 |
| :---: | :---: |
| [![2D · 接口与焊盘](examples/epd73-r19/images/layout-2d.png)](examples/epd73-r19/images/layout-2d.png) | [![3D · 器件占位示意](examples/epd73-r19/images/layout-3d.png)](examples/epd73-r19/images/layout-3d.png) |

两张图都由同一份 R19 快照生成。三维高度和外形是估算值，装壳前要用真实模型复核。试排时导出候选 JSON，连同 `board.json`、`project.json` 和对应网表交给写回阶段。

<details>
<summary>在自己的项目中使用 · 04 布局</summary>

建板前可用 `layout-planner.html` 试排板框、固定孔、禁布区和外围器件。布局后用 `verifier.html` 比较供电与回流、近场 EMI、平面谐振和散热。平面谐振需要电源与地平面对。估算值取决于叠层、铜皮和工况，R19 本次没有做实物测量。

下面用合成板生成物理场估算页面。

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/epro_to_verifier.py" \
  "$pcb/examples/synthetic-board-pack.json" \
  --verify-json "$pcb/examples/synthetic-verify.json" -o runs/pcb-verifier-demo/verifier.html
```

[概念试排](05-pcb-layout/easyeda-pcb-layout/assets/layout-planner.html) · [物理场验证工具](05-pcb-layout/easyeda-pcb-layout/assets/layout-verifier.html)

[阶段指南](04-pcb-html-preview/easyeda-pcb-preview/README.md) · [执行说明](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md)

</details>

## 05 布线与制造

[![R19 按网名逐步显示已有走线，再分层对比 Web 和 TF](examples/epd73-r19/media/routing.gif)](https://hxhakf.github.io/hardware-design-workflow/?lang=zh)

**布线回放**　按网络分组显示 R19 已有直线段，顺序仅用于展示。打开[交互页](https://hxhakf.github.io/hardware-design-workflow/?lang=zh)选择「时钟」，比较两条网络的几何数据。

| 网络 | 直线段合计 | 线宽 | 过孔 |
| --- | ---: | ---: | ---: |
| EPD_SCLK | 30.753 mm | 10 mil | 2 |
| SD_SCLK | 31.649 mm | 10 mil | 2 |

<details>
<summary>复跑自己的布线统计</summary>

从仓库根目录传入带层序的快照。命令按物理层序统计指定网络的直线长度、分段、线宽和过孔数。长度不计焊盘和孔壁，不能代替时序、阻抗和 DRC 检查。带圆弧或缺失图元记录的快照会被拒绝。

```sh
python3 tools/route_metrics.py "$RUN/board.json" EPD_SCLK SD_SCLK
```

</details>

<details>
<summary>离线试跑 · 12 个网络怎样分成 3 批</summary>

在仓库根目录执行。这个合成样例用两条时钟线和十条数据、控制线演示分批，与上面的 R19 工程分开。

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/design_gate.py" batches "$pcb/examples/synthetic-routing-brief.json"
```

先列出两条时钟线，再列 D0–D7，最后是 RESET 和 BUSY。每档每批最多 8 个网络。`pending` 列出缺失的工艺、板框和检查记录。`writes: false` 表示只生成计划。[继续检查方案和走线](05-pcb-layout/easyeda-pcb-layout/references/19-design-gate.md)

</details>

**写回前核对目标板和授权范围。** 逐段规划走线，写入后保存重开，复查位号、角度、安装面、焊盘和已有铜线。下图左边是顶面，右边是翻板后的底面，省略铺铜、丝印和部分钻孔细节。

[![PCB1 正反面，1,259 段直线和 232 个过孔](examples/epd73-r19/images/layers.webp)](examples/epd73-r19/images/layers.webp)

| Web · R130 | TF · R132 |
| :---: | :---: |
| [![Web · R130](examples/epd73-r19/images/net-web.webp)](examples/epd73-r19/images/net-web.webp) | [![TF · R132](examples/epd73-r19/images/net-tf.webp)](examples/epd73-r19/images/net-tf.webp) |

**两个版本都要能用 USB 下载。** 从 J3 出发，D+ 经 R83 到 U1 的 14 脚，D− 经 R82 到 13 脚。U6 保留在两个装配版本中。

[![USB 数据线，黄色 D+，绿色 D−](examples/epd73-r19/images/net-usb.webp)](examples/epd73-r19/images/net-usb.webp)

### DRC 未报错，为什么还不能投板？

[![R19 制造文件审阅页，顶层丝印待复核](examples/epd73-r19/images/preflight.png)](examples/epd73-r19/images/preflight.png)

| 核对内容 | 这次实际读到了什么 |
| --- | --- |
| [逐脚核对](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md) | 410 个焊盘按位号和脚号归并成 399 组，与原生网表逐组匹配。其中 27 组两侧网名均为空，仍需核对设计意图。 |
| 原生 DRC | 0 项。 |
| Gerber 与钻孔 | 1,259 段直线全部匹配，3 份钻孔程序。导出文件中的 G90 指令位置有提示。 |
| 贴片坐标 | 133 条记录。TF 卡座 P1 的中心相对参考点沿 X 偏移 −0.05 mm，贴片前核对基准。 |
| **顶面丝印待复核** | 工具无法可靠分辨 14 项文字对应的实际笔画，包括 BAT、EPD 和极性标记。制造预检停在这里。逐项看原始丝印层，确认可读性和间距。 |
| **版本清单待确认** | 编辑器只返回 Basis，基础 BOM 有 55 个分组、133 个位号，含两条支路。分别核对两版的 BOM、不贴装清单和贴片坐标后才能用于装配。 |

**先解决两件事。** 对照顶层原始丝印检查 BAT、EPD、极性等 14 项标记，再从 Basis 分别核对 Web 和 TF 的选装清单。上图来自 2026 年 12 月 14 日的设计复核，未下单或验证实板。

<details>
<summary>在自己的项目中使用 · 05 布线与制造</summary>

写回计划绑定源板与候选，带网表的候选也要使用原网表。下列合成回归演示如何发现偏移 1 mil 的焊盘。生成制造审阅页时使用自己的同版板快照和制造导出。

```sh
(cd 05-pcb-layout/easyeda-pcb-layout && python3 -m unittest discover -s tests -p test_pcb_layout_writeback.py -k off_center_top_quarter_turn)
```

[同版制造预检命令](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件)

[阶段指南](05-pcb-layout/easyeda-pcb-layout/README.md) · [执行说明](05-pcb-layout/easyeda-pcb-layout/SKILL.md)

</details>

### 自动生成布局约束

先用同一份原生 PCB 快照与网表，找到主器件和附近同网的唯一焊盘。工具会提出去耦、晶振、电感、串阻或保护件的归属建议，不确定的关系留在 `constraint-review.json` 中。可同时指定手工 `--constraints`。在仓库根目录用合成板试跑以下命令，无需连接编辑器。

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/preview.py" --auto-constraints --board "$pcb/examples/synthetic-board.json" \
  --netlist "$pcb/examples/synthetic.enet" --out runs/auto-preview
```

打开 `runs/auto-preview/layout.html`。核对 `C1` 是否贴近 `U1` 的供电脚。搜索半径只限定候选范围。换版时重新生成约束。[PCB 设计规范](05-pcb-layout/easyeda-pcb-layout/references/pcb-design.md) 包含板框圆角、装配、线宽、去耦、功率电感、回流以及双面丝印的检查顺序。

### 复核同一版 PCB

[离线检查指南](05-pcb-layout/easyeda-pcb-layout/references/pcb-quality.md) 用一份网络分类表和逐网线宽计划检查中途换宽、焊盘引出和电感下方走线。附上原生快照后，工具会重建实际走线，核对来源、层序、封装和同面间隙。板框和丝印可单独检查。即使评分满分，混用不同版本的输入也会被拦截。报告分别列出发现、缺测项和输入摘要，方便改版后对照。原生 DRC、光绘和装配实测仍需分别确认。

## 打样交付

- **裸板**　从同一版 PCB 导出 Gerber 和钻孔文件，打开[制造审阅页](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件)检查板框、铜层、阻焊和丝印。
- **SMT 贴片**　按版本核对 BOM、不贴装清单、器件方向和贴片坐标。整板写入依赖可写的桌面会话，局部走线按授权逐段完成并保存重开复核。
- **下单和到板**　由你确认板厂 DFM、工艺和数量，再下单付款。样板到手后分别测试电源、USB 下载、读图和刷屏。

## 仿真实验室

**以下录屏使用独立的 BLE 传感器样板。** 前两张演示拾取主控时，外围器件如何跟随移动。物理场示例使用四层叠层和默认工况，供比较方案，不能据此判断 R19 的温升、EMC 或实测回流。

| 2D · 跟随摆放 | 3D · 器件环绕 |
| :---: | :---: |
| [![2D · 跟随摆放](examples/epd73-r19/media/planner-2d.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) | [![3D · 器件环绕](examples/epd73-r19/media/planner-3d.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) |

| 供电与回流 | 近场 EMI 受扰地图 |
| :---: | :---: |
| [![供电与回流](examples/epd73-r19/media/current.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) | [![近场 EMI 受扰地图](examples/epd73-r19/media/emi.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) |

| 平面谐振模态 | 自然对流与风冷 |
| :---: | :---: |
| [![平面谐振模态](examples/epd73-r19/media/resonance.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) | [![自然对流与风冷](examples/epd73-r19/media/thermal.gif)](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) |

[试排器件](https://hxhakf.github.io/hardware-design-workflow/engine/layout-planner.html) · [打开物理场验证器](https://hxhakf.github.io/hardware-design-workflow/engine/layout-verifier.html) · [开物与 Three.js 来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)

## 全在线绘图

在已处于全在线模式的嘉立创 EDA 专业版桌面客户端上，`eso-online` 可将已审阅和授权的设计绑定到个人默认工程和具体图页。绘图使用专用可见窗口，检查与重开回读使用独立会话。用户窗口、指定版本与团队工程不套用该入口。

`pcb-online` 可复核已有板，或在本版成本与转板授权均已确认后，向同一 Board 的空 PCB 首次导入已核对的单页原理图。多页按图页清单做整板对账。制造导出保留 DRC、网表、光绘和版本证据。详见[全在线绘图、转板与导出](03-schematic/easyeda-schematic-orchestrator/references/online-design.md)。仓库回归使用模拟会话和合成样板，实际工程仍需现场复验。

## 安装与使用

先[下载仓库](https://github.com/HXHakf/hardware-design-workflow/archive/refs/heads/main.zip)并解压，或使用[离线体验](#离线体验)中的 Git 命令克隆。按 [AGENTS.md](AGENTS.md) 找到五个阶段，在本地宿主中注册各阶段含 `SKILL.md` 的完整目录。Codex 可使用 `~/.agents/skills/`。需求、选型和预览可按需启用，预览依赖阶段 05 的脚本与资源。联网选型见[立创商城取证指南](02-part-selection/schematic-part-selection/references/lcsc-research.md)。

<details>
<summary><strong>安装原理图与 PCB 工具</strong>　已有完整仓库时，从根目录执行</summary>

先预览安装计划，再安装原理图技能与独立的 `eso` 环境。默认路径、Windows 安装和自检见[安装指南](03-schematic/easyeda-schematic-orchestrator/docs/AI-SETUP.md)。

```sh
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
```

PCB 技能需要一个尚不存在的目录，下例假设父目录已存在。

```sh
PCB_SKILL_DIR="$HOME/.agents/skills/easyeda-pcb-layout"
python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$PCB_SKILL_DIR"
python3 "$PCB_SKILL_DIR/scripts/official_pcb.py" --help
eso-online contract --help
pcb-online --help
```

</details>

实际读写使用桌面客户端的 `LCEDA-Pro` 和公开 `eda.*` API，执行前检查运行模式、可写会话、工程、图页和分支。离线编译可用 `easyeda`。Gerber 分析依赖阶段 05 锁定的 Gerbonara。

## 离线体验

用 Git 和 Python 3.10+ 即可体验第 04 阶段。已克隆仓库时，在根目录从第三行开始执行。下面的命令为五器件合成样板生成交互预览和逐脚核对报告，无需启动 EDA，也不会生成可投板文件。

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
pcb=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb/scripts/preview.py" \
  --board "$pcb/examples/synthetic-board.json" \
  --netlist "$pcb/examples/synthetic.enet" \
  --constraints "$pcb/examples/synthetic-constraints.json" \
  --out runs/preview-demo
```

打开 `runs/preview-demo/`，再次运行时换一个新目录。

- **`layout.html`**　用浏览器切换 2D / 3D、翻到背面、拖动器件，导出候选摆位 JSON。试排只影响预览。
- **`parity.json`**　正常样例显示 `status: match`、`pairs: 14`。其中 `H1.1` 两边的网名都为空，仍需核实设计意图。逐脚匹配只说明网络归属一致，铜线连通性另查。

<details>
<summary><strong>复现错接</strong>　交换 U1 的 3、4 脚会发生什么？</summary>

在仓库根目录运行[回归测试](05-pcb-layout/easyeda-pcb-layout/tests/test_schematic_parity.py)。测试在内存中交换两个焊盘的网络，保留原文件。

```sh
(cd 05-pcb-layout/easyeda-pcb-layout/tests && \
  python3 -m unittest -v test_schematic_parity.ParityTests.test_equal_net_counts_different_pins)
```

| 引脚 | 原理图 | 改动后的 PCB |
| --- | --- | --- |
| U1.3 | SDA | SCL |
| U1.4 | SCL | SDA |

测试显示 `OK` 表示检查器准确找到了这两处差异。真实工程可用 [schematic_parity.py](05-pcb-layout/easyeda-pcb-layout/scripts/schematic_parity.py) 查看全部差异。

</details>

### 改版时重点查什么

- **换料或改脚**　[比较两版网表](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#改了什么)，分开查看型号、封装和逐脚网络差异。带网表导出的候选在写回时必须匹配同一份原件。
- **电池供电**　[并发负载示例](01-requirements/easyeda-hardware-requirements/SKILL.md#电池与脉冲负载)中，Wi-Fi 与刷屏重叠 5 ms，平均电流只有 4 mA，峰值却达到 400 mA。估算输入跌至 2.90 V，低于示例要求的 3.00 V。样机仍需实测。
- **铜皮与回流**　[核对源板、铜层和负载](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况)后再叠加分析。缺少可信铜层时，可用[无铜皮估算](#04-布局)比较早期方案。

[设计参考与取舍](docs/hardware-workflow-review.md) · [离线测试方法](docs/hardware-workflow-review.md#离线复跑) · [官方 CLI 现场验证记录](docs/official-cli-verification.md)

如果你用这套工作流做出了板子，欢迎在 [Issues](https://github.com/HXHakf/hardware-design-workflow/issues) 分享可公开的设计取舍。觉得有用，欢迎 Star。

## 来源与许可

[MIT 许可](LICENSE) · [第三方声明](NOTICE) · [布局工具及 Three.js 来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [原理图 v0.2.1 历史发布](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

原理图、选型和 PCB 代码源自 `easyeda-schematic-orchestrator` 的 `4a5e805`。布局预览与功耗预算改编自 `low-power-iot-hardware-design`，相应许可随仓库分发。
