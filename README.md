<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a> · <a href="#快速开始">快速开始</a> · <a href="examples/epd73-r19/README.md">R19 实战</a> · <a href="#安装与使用">安装</a>
</p>

[![从一句话需求到 PCB 打样 · EPD7.3 R19 顶层实际走线与焊盘](examples/epd73-r19/images/r19-zh.webp)](examples/epd73-r19/README.md)

**用 AI 助手和嘉立创 EDA 专业版，把一句产品需求做成可编辑的原理图、PCB 和打样资料。** 可以从零开始，也可以从已有的 BOM、原理图或 PCB 继续。

> 做一款 7.3 英寸墨水屏相框，联网版用单节锂电、能上传照片，离线版用四节 AAA、从 TF 卡读图，两款共用一块双层板。

这是根据本工作流产出的 **EPD7.3 通用版 R19** 整理的需求。两种电池怎么共用一块板？顺着两颗零欧电阻，就能从原理图一路追到贴片清单。

## 快速开始

1. **看实际工程**　[浏览 R19 案例](examples/epd73-r19/README.md)，或[下载仓库](https://github.com/HXHakf/hardware-design-workflow/archive/refs/heads/main.zip)，解压后用浏览器打开 `examples/epd73-r19/explore.html`。切换 Web 和 TF，比较两面的供电走线，点图放大。无需登录或安装 EDA。
2. **跑一次检查**　在仓库根目录执行 `python3 tools/check_pcb_entry.py`（Python 3.10+）。看到 `PASS` 表示工具能核对合成样板的 14 个脚号，并拦截缺失或变更的网表。[生成可拖动的布局预览](#离线体验)
3. **做自己的板**　[安装所需技能](#安装与使用)，在支持 Agent Skills 的助手里打开仓库，发出上面的需求，换成你的产品、供电条件和交付目标。[整板与局部任务入口](AGENTS.md)

## 从需求到双层板

[![U7 和 U11 的输出分别到 R130 和 R132，选装后接入 3V3_AON](examples/epd73-r19/images/power.webp)](examples/epd73-r19/README.md#两种装配方案)

**Web 版装 R130，TF 版装 R132。** 两种版本共用 ESP32-S3，稳压支路按版本选装。把两颗电阻同时列入基础 BOM 很正常，但直接照单贴装就会把两路输出接在一起。

| 阶段 | R19 中的设计决定 | 工程证据 |
| --- | --- | --- |
| 01 [需求](01-requirements/easyeda-hardware-requirements/README.md) | 统一主控、板框和屏幕接口，区分电池与充电需求 | [两版对照](examples/epd73-r19/README.md#两种装配方案) |
| 02 [选型](02-part-selection/schematic-part-selection/README.md) | Web 版用 U7 升降压，TF 版用 U11 降压 | [稳压与选装图](examples/epd73-r19/images/sheet-4.webp) |
| 03 [原理图](03-schematic/easyeda-schematic-orchestrator/README.md) | 在五页图纸间追踪电源与信号，按网络[独立审图](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.md) | [五页原理图](examples/epd73-r19/README.md#原理图) |
| 04 [布局](04-pcb-html-preview/easyeda-pcb-preview/README.md) | 核对屏幕连接器、TF 卡座和 USB-C 的位置与插拔方向 | [顶面与底面](examples/epd73-r19/README.md#pcb1) |
| 05 [布线与制造](05-pcb-layout/easyeda-pcb-layout/README.md) | 逐段核对走线、焊盘、原生 DRC 和制造文件 | [实际预检结果](examples/epd73-r19/README.md#打样前复核) |

## 打样交付

**R19 当前停在制造复核。** 网表和 PCB 的 399 组脚号网络归属一致，原生 DRC 报告 0 项。顶层丝印仍需核实，两版贴片清单也要分别确认。案例里能看到检查通过的范围和剩余问题。

- **裸板**　从同一版 PCB 导出 Gerber 和钻孔文件，打开[制造审阅页](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件)检查板框、铜层、阻焊和丝印。
- **SMT 贴片**　按版本核对 BOM、不贴装清单、器件方向和贴片坐标。整板写入依赖可写的桌面会话，局部走线按授权逐段完成并保存重开复核。
- **下单和到板**　由你确认板厂 DFM、工艺和数量，再下单付款。样板到手后分别测试电源、USB 下载、读图和刷屏。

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
```

</details>

实际读写使用桌面客户端的 `LCEDA-Pro` 和公开 `eda.*` API，执行前检查运行模式、可写会话、工程、图页和分支。离线编译可用 `easyeda`。双层板 Gerber 分析依赖阶段 05 锁定的 Gerbonara。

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
- **铜皮与回流**　[核对源板、铜层和负载](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况)后再叠加分析。缺少可信铜层时，可用[无铜皮估算](04-pcb-html-preview/easyeda-pcb-preview/README.md#物理场验证)比较早期方案。

[设计参考与取舍](docs/hardware-workflow-review.md) · [离线测试方法](docs/hardware-workflow-review.md#离线复跑) · [官方 CLI 现场验证记录](docs/official-cli-verification.md)

## 来源与许可

[MIT 许可](LICENSE) · [第三方声明](NOTICE) · [布局工具及 Three.js 来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [原理图 v0.2.1 历史发布](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

原理图、选型和 PCB 代码源自 `easyeda-schematic-orchestrator` 的 `4a5e805`。布局预览与功耗预算改编自 `low-power-iot-hardware-design`，相应许可随仓库分发。
