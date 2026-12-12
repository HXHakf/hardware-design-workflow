<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a> &nbsp;·&nbsp; <a href="#从需求到双层板">设计流程</a> · <a href="#打样交付">打样交付</a> · <a href="#安装与使用">安装</a>
</p>

![从一句话需求到 PCB 打样 · STM32 气压采集板概念示意](assets/readme/prototype-zh.svg)

**从一句话需求到 PCB 打样。** 在嘉立创 EDA 专业版中，AI 助手帮你把产品想法变成原理图和 PCB，完成制造预检，整理交给板厂的文件。你负责关键设计取舍和最终下单。

> 帮我做一块 3.3 V 供电的 STM32 气压采集板，用 I²C 读取 BMP280，保留 SWD 调试口，做成双层板，准备好打样文件。

[安装工作流](#安装与使用)后，在支持 Agent Skills 的助手中打开本仓库，发出上面这句话即可开始。已有 BOM、原理图或 PCB 时，附上现有资料就能从对应阶段继续。想先看看效果，可以[离线体验布局预览](#离线体验)。

## 从需求到双层板

以这块气压采集板为例，助手沿用同一份需求，遇到会改变电路、板框或成本的选择时再请你确认。

| 阶段 | 助手如何推进 | 你能看到的结果 |
| --- | --- | --- |
| 01 [明确需求](01-requirements/easyeda-hardware-requirements/README.md) | 确认 3.3 V 是否已经稳压，明确板框、接口和安装限制 | [需求样例](03-schematic/easyeda-schematic-orchestrator/examples/requirements.json)与待确认项 |
| 02 [器件选型](02-part-selection/schematic-part-selection/README.md) | 核对 STM32 完整型号、BMP280 封装、外围器件和采购信息 | 选型表、立创编号和封装 |
| 03 [绘制原理图](03-schematic/easyeda-schematic-orchestrator/README.md) | 连接电源、I²C 和 SWD，保存重开后[独立审图](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.md) | 可编辑原理图、网表和 BOM |
| 04 [确认布局](04-pcb-html-preview/easyeda-pcb-preview/README.md) | 试排主控、传感器和接口，检查插拔空间与安装孔 | 可旋转、可试排的 2D / 3D 预览 |
| 05 [布线与预检](05-pcb-layout/easyeda-pcb-layout/README.md) | 将选定布局写回目标板，按授权逐段布线，保存重开后检查整板和制造文件 | PCB 工程、原生 DRC 报告和打样资料 |

## 打样交付

从保存、重开并核对过的同一版 PCB 导出资料。打开 [制造审阅页](05-pcb-layout/easyeda-pcb-layout/SKILL.md#打样前核对制造文件) `fab/review.html`，叠看顶底铜、丝印、阻焊、板框和钻孔，处理报告里的阻断项。

- **裸板打样**　准备 Gerber 和钻孔文件，核对板框、孔位与层数。
- **需要 SMT 贴片时**　再准备物料清单（BOM）和贴片坐标，核对位号、安装面、方向及不贴装器件。
- **提交订单前**　你确认板厚、铜厚、表面处理、数量和板厂可制造性检查（DFM）结果，再亲自提交订单并付款。

实际落图需要可写的嘉立创桌面会话。公开工具支持指定焊盘对的局部走线，整板需逐段完成并复核。样板到手后，还要上电验证传感器读数和调试接口。

### 看看中间成果

左图是气压采集板的原理图导出，右图用另一块合成样板演示布局交互。点击可查看大图。

| [原生原理图 · STM32 + BMP280](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [交互式 PCB 预览 · 合成样板](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |
| :---: | :---: |
| [<img src="03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png" width="720" alt="嘉立创导出的 STM32 主控、BMP280 传感器、电源和调试接口图纸">](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [<img src="04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp" width="1100" alt="另一个示例的三维布局，可查看板框、安装孔和器件摆位">](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |

### 核对 PCB 工具版本

安装或更新后，在仓库根目录运行 `python3 tools/check_pcb_entry.py` 检查仓库脚本。要核对助手实际调用的安装目录，运行 `python3 tools/check_pcb_entry.py --skill "/实际路径/easyeda-pcb-layout"`。脚本用合成板核对 14 个引脚，确认原摆位无需移动，并检查缺少网表或网表摘要改变时写回计划会被拒绝。全程离线，不打开工程。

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
