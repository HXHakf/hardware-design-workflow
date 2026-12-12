<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a> &nbsp;·&nbsp; <a href="#离线体验">离线体验</a> · <a href="#五阶段与技能">五阶段</a> · <a href="#安装与使用">安装</a>
</p>

![EasyEDA Hardware Workflow · 合成样板 U1 的四个引脚，3 脚接 SDA，4 脚接 SCL](assets/readme/pin-map.svg)

**用嘉立创 EDA 专业版，从一句需求走到可复核的 PCB。** 这套 Agent Skills 也能从现有 BOM、原理图或 PCB 接手。写回前先核对每个引脚，保存后重开工程，检查实际落图结果。

| [原生原理图 · STM32 + BMP280](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [交互式 PCB 预览 · 合成样板](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |
| :---: | :---: |
| [<img src="03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png" width="720" alt="嘉立创导出的 STM32 主控、BMP280 传感器、电源和调试接口图纸">](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png) | [<img src="04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp" width="1100" alt="另一个示例的三维布局，可查看板框、安装孔和器件摆位">](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp) |

## 离线体验

**如果 SDA 和 SCL 接反了，网络数量依然相同。** 用仓库自带的五器件样板试一次逐脚核对。只需 Git 和 Python 3.10+，无需启动 EDA 客户端。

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

## 五阶段与技能

在支持 Agent Skills 的工作区打开 [AGENTS.md](AGENTS.md)，从手头已有的资料开始。下面是一条可以直接使用的需求。

> 做一块 3.3 V 供电的 STM32 气压采集板，用 I²C 读取 BMP280，保留 SWD。先列出需要确认的型号和接口，再画原理图，给我看双层板布局。

| 阶段 | 主要工作 | 交给下一步 |
| --- | --- | --- |
| 01 [需求](01-requirements/easyeda-hardware-requirements/README.md) | 明确供电、接口、板框和验收条件 | 需求表、待确认项 |
| 02 [选型](02-part-selection/schematic-part-selection/README.md) | 对照原厂手册和立创商城，核对工况与封装 | 完整订货型号、采购编号 |
| 03 [原理图](03-schematic/easyeda-schematic-orchestrator/README.md) | 按器件库落图，重开后[独立审图](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.md) | 图纸、网表、BOM |
| 04 [布局预览](04-pcb-html-preview/easyeda-pcb-preview/README.md) | 试排器件，检查机械净空和丝印 | 板快照、交互页、候选摆位 |
| 05 [PCB 写回](05-pcb-layout/easyeda-pcb-layout/README.md) | 按授权写回、逐段布线、保存重开 | 回读结果、原生 DRC、双层板制造预检 |

一句话可以启动设计。关键型号、工程目标和写入范围需要确认，投板和采购由人决定。

### 改版时重点查什么

- **换料或改脚**　[比较两版网表](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#改了什么)，分开查看型号、封装和逐脚网络差异。带网表导出的候选在写回时必须匹配同一份原件。
- **电池供电**　[并发负载示例](01-requirements/easyeda-hardware-requirements/SKILL.md#电池与脉冲负载)中，Wi-Fi 与刷屏重叠 5 ms，平均电流只有 4 mA，峰值却达到 400 mA。估算输入跌至 2.90 V，低于示例要求的 3.00 V。样机仍需实测。
- **铜皮与回流**　[核对源板、铜层和负载](05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md#铜皮与工况)后再叠加分析。缺少可信铜层时，可用[无铜皮估算](04-pcb-html-preview/easyeda-pcb-preview/README.md#物理场验证)比较早期方案。

[设计参考与取舍](docs/hardware-workflow-review.md) · [离线测试方法](docs/hardware-workflow-review.md#离线复跑) · [官方 CLI 现场验证记录](docs/official-cli-verification.md)

## 安装与使用

在本地宿主中注册各阶段含 `SKILL.md` 的完整目录。Codex 可使用 `~/.agents/skills/`。需求、选型和预览可按需启用，预览依赖阶段 05 的脚本与资源。联网选型见[立创商城取证指南](02-part-selection/schematic-part-selection/references/lcsc-research.md)。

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

## 来源与许可

[MIT 许可](LICENSE) · [第三方声明](NOTICE) · [布局工具及 Three.js 来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md) · [原理图 v0.2.1 历史发布](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)

原理图、选型和 PCB 代码源自 `easyeda-schematic-orchestrator` 的 `4a5e805`。布局预览与功耗预算改编自 `low-power-iot-hardware-design`，相应许可随仓库分发。
