# EasyEDA Schematic Orchestrator

[回到首页 · 03 原理图](../../README.md#03-原理图) · [English](README.en.md) · [执行说明](SKILL.md)

导航 · [快速安装](#快速安装) · [开始设计](#开始设计) · [元件知识库](#常用元件知识库) · [文档导航](#文档导航)

**从 J6 追到主控 U1。** P3 画出电池输入、USB 和充电支路。P4 的两路输出经过 R130 或 R132 接到 `3V3_AON`，再到 P1 页 U1 的 2 脚。P2 展开外设接口，P5 说明屏幕、TF 卡、功放和麦克风如何分别上电。

下方五页来自嘉立创 EDA 专业版原生导出。点击可放大，P2 隐去了历史图框字段。

| P1 · 主控与调试 | P2 · 屏幕与外设 |
| :---: | :---: |
| [![P1 · 主控与调试](../../examples/epd73-r19/images/sheet-1.webp)](../../examples/epd73-r19/images/sheet-1.webp) | [![P2 · 屏幕与外设](../../examples/epd73-r19/images/sheet-2.webp)](../../examples/epd73-r19/images/sheet-2.webp) |

[![P3 · 电池与 USB](../../examples/epd73-r19/images/sheet-3.webp)](../../examples/epd73-r19/images/sheet-3.webp)

| P4 · 双路稳压 | P5 · 外设电源控制 |
| :---: | :---: |
| [![P4 · 双路稳压](../../examples/epd73-r19/images/sheet-4.webp)](../../examples/epd73-r19/images/sheet-4.webp) | [![P5 · 外设电源控制](../../examples/epd73-r19/images/sheet-5.webp)](../../examples/epd73-r19/images/sheet-5.webp) |

**交付给 PCB**　保存、重开并回读工程，保留同版图纸、原生网表 `.enet`、BOM 和封装。先确认工程、图页、器件库与写入范围。转板前按该版本核价，等用户确认[本版成本](references/design-contract.md#同版成本复核)。

<details>
<summary>离线生成设计草稿</summary>

从仓库根目录执行，使用已安装依赖的原理图环境。[设计草稿样例](examples/contract-DRAFT.md)

用 `eso` 整理需求、查询知识库、核验器件和电路计划。核对目标图页与授权后，通过桌面官方 CLI 绘图，保存重开并比对。下列离线演示只生成设计草稿。

先按下方安装说明准备原理图运行环境。

```sh
(cd 03-schematic/easyeda-schematic-orchestrator && python3 scripts/demo_workflow.py --out runs/offline-design-demo)
```

</details>

## 适合做什么

| 设计准备 | 绘图执行 | 验收与恢复 |
|---|---|---|
| 整理供电、接口、选型与默认状态 | 复用知识卡和原理图规范 | 核对器件、物理引脚和网络 |
| 获取官方手册，审阅应用电路图 | 绑定真实器件，放置、布局与连接 | 保存重开，逐脚回读并留存证据 |
| 生成可确认的设计与验收范围 | 检查已编码参数，比较布局候选 | 中断后补放缺件，恢复实测文字 |

当前执行适配嘉立创 EDA 专业版。首次放置可从测试空白页、[获准的本地空白页](references/design-contract.md#本地页授权)或[全在线个人默认版本的指定空白页](references/online-design.md)开始。续作前验证实例归属和保存后的回读结果。
通用工作流和知识库可先安装、检索及离线验证，具体项目开始时再确定模块、型号和工况。

```mermaid
flowchart LR
    A[需求与选型] --> B[官方手册与应用图]
    B --> C[设计核验与确认]
    C --> D[EDA 绘图与回读]
    D --> E[证据交付]
```

## 快速安装

### 交给 AI 安装

将下面的内容发送给 Codex 或支持本机命令与 Skill 的宿主 AI。

> 请读取 https://github.com/HXHakf/hardware-design-workflow ，按阶段 03 的 AGENTS.md 和
> docs/AI-SETUP.md 安装完整原理图 Skill。先检查 Python、eso、嘉立创桌面官方 CLI 和本地编译器，
> 复用兼容安装，运行离线烟雾测试，并给出官方会话探测和现场验收状态。

### 手动安装

<details open>
<summary><strong>macOS / Linux</strong></summary>

使用 Python ≥3.10，且支持 `venv` 与 `pip`。

```bash
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
python3 scripts/install.py --dry-run
python3 scripts/install.py
"$HOME/.local/bin/eso" --version
```

</details>

<details>
<summary><strong>Windows PowerShell</strong></summary>

先确认 `py -3 --version` ≥3.10。

```powershell
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
py -3 scripts/install.py --dry-run
py -3 scripts/install.py
& "$HOME\.local\bin\eso.cmd" --version
```

</details>

<details>
<summary><strong>安装位置、更新与自定义配置</strong></summary>

安装器部署完整 Skill、专用 Python 环境和命令入口，更新时保留旧 Skill 备份。
默认路径如下，命令入口也可直接使用完整路径运行。

| 内容 | 相对用户主目录的默认位置 |
|---|---|
| 完整 Skill | `.agents/skills/easyeda-schematic-orchestrator` |
| Python 环境 | `.local/share/easyeda-schematic-orchestrator/venv` |
| 命令入口 | `.local/bin/eso`，Windows 为 `eso.cmd` |

更新时在原 checkout 执行 `git pull --ff-only`，再重跑安装器。
完整 Skill 使用此安装器部署，单独安装 wheel 提供核心 CLI。
自定义路径、已有目录处理、上游安装和离线烟雾测试见[安装指南](docs/AI-SETUP.md)。

</details>

安装后可先检查本地能力与知识库。`doctor` 会分别列出通过、缺失和未检查项。

```bash
eso doctor
eso kb-check
eso kb-search '三极管低侧驱动'
```

## 开始设计

> 做一款 7.3 英寸墨水屏相框，联网版用单节锂电、能上传照片，离线版用四节 AAA、从 TF 卡读图，两款共用一块双层板。

<details>
<summary><strong>查看执行阶段与命令链</strong></summary>

```text
需求与选型 → 获取手册、审阅官方应用电路 → 匹配知识卡与参数核验
    → 中文设计确认 → 电路计划与真实库绑定
    → stage --collect 放置、实测与布局 → prepare / dry-run
    → execute --verify 写入、保存重开与回读 → 独立审图、选择或保留合格稿 → deliver
```

</details>

### 手册与设计依据

用户可以只提供型号和需求。宿主 AI 检索并下载缺少的官方手册，查看
Typical Application / Application Circuit / Reference Schematic 所在图页，
核对引脚表、供电条件、可选支路及脚注，保存来源、版本、内容哈希和页码／图号。
已有手册可直接提供，用于减少重复查找。

所选模块的官方应用电路是具体设计基线。成品模块先核对模块厂商接口、板载外围与原理图，
再补查底层芯片手册。修改阻容、接口、使能、保护或外围时记录原图依据和调整理由。
嘉立创知识卡补充通用方法，具体型号参数由对应官方资料核验。
获取与审图方法统一维护在[输入与官方应用电路指南](references/input-and-questions.md#官方手册与应用电路)。

### 确认与执行

用户可以委托助手查证普通辅助件。尚未选定的传感器会保留在待选清单，不能把“你定”填成型号。已独立验收的图纸如需保留固定布局、只做局部修正或没有明确改进项，可在[迭代记录](references/workflow-assistance.md)中说明理由并重新核验原件。明确要求的比较仍须完成。

宿主每轮最多提出三个需要用户决定的问题，能自行查到的手册和路径缺项先自行补齐。
正式绘图前生成中文 Design Contract，展示功能、型号、工况、设计依据、假设、目标页面与验收范围。
用户确认具体版本后进入执行，影响电路或目标的变更需要重新核验和确认。

方案确认后，宿主接续放置、测量、写入和保存重开。中断后用 `status` 查看停在哪一步，结合现场回读诊断后继续。
初始放置缺件时，`recover-stage` 保留已有实例并补放缺件。
最终交付通过 `deliver --reviews` 关联同轮几何和六项图面审阅。
同网无接点交叉、文字穿框、缺失审阅或未关闭问题会阻断交付，具体复盘见[图面可读性](references/live-recovery.md#图面可读性复盘)。
命令与证据要求见[工作流](docs/WORKFLOW.md)、[测量衔接](references/measurement-bridge.md)和[现场恢复](references/live-recovery.md)。

## 五阶段工作流

独立选型、PCB HTML 预览和 PCB Layout 的入口见 [EasyEDA Hardware Workflow](https://github.com/HXHakf/hardware-design-workflow)。原理图交付时提供同版网表、BOM、封装和已知的机械摆位约束。

## 常用元件知识库

**25 类基础卡 · 6 个应用主题 · 58 个唯一来源**

知识库以常用元件类别组织基础知识，再关联应用电路。采用本地结构化卡片与原始资料引用，
每类记录子类型、用途、常见接法、选型检查、公式条件与错误用法。嘉立创作为主来源，原厂资料补充核验。

| 类别 | 当前覆盖 |
|---|---|
| 无源与保护 | 电阻、电容、电感、磁珠、热敏电阻、过流保护器件 |
| 分立半导体 | 二极管、三极管、MOS 管 |
| 模拟与电源 | 运放、比较器、稳压与电源转换芯片、电压基准、ADC、DAC |
| 数字与时钟 | MCU、存储器、数字逻辑芯片、晶体与振荡器 |
| 接口与控制 | 接口收发器、连接器、按键、光耦、继电器、蜂鸣器 |

NPN、PNP 归入同一三极管条目，NMOS、PMOS 归入同一 MOS 条目。
应用卡引用元件规则与来源，按功能和拓扑去重。通用检索可在选型前进行，具体型号和工作条件在项目中核验。

```bash
eso kb-check
eso kb-search 三极管
eso kb-search 运放 --kind component
eso kb-search 共模电感 --kind component
eso kb-search RS485 --kind component
eso kb-search '三极管低侧驱动' --kind circuit
```

基础卡提供宿主设计参考，具体项目以所选模块官方应用电路为基线，按手册和真实器件库核对参数及物理脚。
可按名称、别名、子类型和用途检索，来源跨基础卡和应用卡复用。
用途、结构、资料差异与补缺记录见[元件知识库指南](references/component-knowledge.md)。

应用层已有低侧开关、防反接、ADC 分压、LED 指示和 I²C 电平转换等六个唯一主题。
其中 NPN/NMOS 静态电阻负载变体支持已编码的参数检查与计划生成，其余主题提供审阅参考。
支持条件见[应用电路指南](references/knowledge-base.md)，私有资料复用及有限 MCU 组合见[资料复用与组合](references/knowledge-v2.md)。

内置确定性参考计划另包括 STM32F103C8T6 最小系统及 BMP280 压力／温度传感器。
其他电路由宿主依据所选模块资料编写 plan，再经过现有校验和执行链。
原理图规范以嘉立创为核心，使用 `eso rules --stage design`、`layout` 或 `verify` 查看对应阶段清单。
规则来源和检查器映射见[原理图设计规范](references/schematic-design-rules.md)。

## 检查与验收

各层检查按实际覆盖范围报告，电气论证、EDA 实现与实物性能分别记录。

| 层次 | 当前覆盖 |
|---|---|
| 资料与方案 | 文件哈希、资料身份、适用条件、依赖版本、物理脚绑定和确认失效 |
| 已编码电气规则 | NPN/NMOS 驱动、导通负载电流、关断条件及电压／电流／功耗／温度适用性，MCU 组合的 GPIO 占用、电平和电流预算 |
| EDA 实现 | 器件与物理脚／网络／NC 对账，原生严格 DRC、结构与几何检查，保存、重开和新鲜回读 |
| 图面审阅 | 结合实测文字、间距、模块归属及最新原生导出图，由工具和宿主完成审阅 |
| 项目电气验证 | 整机 SPICE、启动过程、通信时序、瞬态与实物测量尚待按具体项目接入和执行 |

功能条件检查能拒绝“额定值未超限，但不能达到声明负载电流”的已支持开关方案。
手册参数和推导必须覆盖声明工况，缺少证明时返回缺项。用户确认的工程假设记录在对应项目证据中。
测试方法与交付要求见[验收指南](references/verification.md)。

### 已有验证记录

**304 项主测试 · 76 项附加审计 · 3 套离线演示**

- 软件验证包含完整回归、离线演示与独立打包检查。主测试为软件回归，真实上游离线集成为可选配置。[验证记录](docs/VALIDATION.md)
- 原理图模块的历史 CI 覆盖 Python 3.10 / 3.13 单元测试，以及 Linux、macOS、Windows 的独立安装、重复安装和安装后回归。[原理图独立版发布记录](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)
- NPN/NMOS、MCU 双支路及受控缺件恢复样例已完成限定 EDA 现场验收，包含真实器件、保存重开、连接回读与图面复核，过程中的宿主修订保留在报告中。[开关样例](docs/plans/npn-nmos-eda-acceptance.md) · [组合样例](docs/plans/mcu-switch-eda-acceptance.md) · [恢复样例](docs/plans/recovery-live-acceptance.md)

<details>
<summary><strong>上游版本与快照兼容性</strong></summary>

现场已验证配套上游 v1.17.0。v1.16.0 存在十类／十一类快照兼容问题，
写前使用实际快照与离线编译探针核验兼容性。环境诊断、具体目标验收和历史结果分别报告。
版本与兼容细节见[安装指南](docs/AI-SETUP.md)和[上游研究记录](docs/RESEARCH.md)。

</details>

## 现场样例与图面复核

从 [R19 审图示例](extras/schematic-verified-layout/README.md) 查看逐脚网络、图面和交叉点检查。[历史离线样例与恢复测试](docs/images/README.md)单独归档。

## 开发与离线验证

<details>
<summary><strong>展开开发环境、测试与离线演示命令</strong></summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
python scripts/demo_workflow.py --out runs/offline-demo
python scripts/demo_knowledge.py --out runs/knowledge-demo
python scripts/demo_knowledge_v2.py --out runs/knowledge-v2-demo
```

Windows 可使用 `.venv\Scripts\python.exe` 运行相同 Python 命令。
演示使用合成资料生成待确认草稿，输出目录需为新目录。
设置 `EASYEDA_BIN` 为现有上游 CLI 的绝对路径，可运行额外的真实上游离线计算／编译及 dry-run 集成。
开发约定与贡献方式见[CONTRIBUTING.md](CONTRIBUTING.md)。

</details>

## 文档导航

| 需要做什么 | 入口 |
|---|---|
| 让 AI 安装或更新 | [AI 安装指南](docs/AI-SETUP.md) · [AI 入口](AGENTS.md) |
| 了解完整使用流程 | [工作流](docs/WORKFLOW.md) · [主控 Skill](SKILL.md) |
| 核对模块资料和确认设计 | [输入与手册](references/input-and-questions.md) · [设计契约](references/design-contract.md) |
| 使用知识与规范 | [元件知识](references/component-knowledge.md) · [应用电路](references/knowledge-base.md) · [v2 资料与组合](references/knowledge-v2.md) · [设计规范](references/schematic-design-rules.md) |
| 接入绘图工具 | [上游适配](references/upstream-adapter.md) · [测量衔接](references/measurement-bridge.md) · [布局 Skill](extras/schematic-verified-layout/SKILL.md) |
| 处理失败与核对交付 | [现场恢复](references/live-recovery.md) · [辅助工具](references/workflow-assistance.md) · [验收](references/verification.md) |
| 查看实现和历史验证 | [架构](docs/ARCHITECTURE.md) · [可靠性](docs/RELIABILITY.md) · [验证记录](docs/VALIDATION.md) · [上游补丁](patches/README.md) |

---

[MIT License](LICENSE) · [上游归属与分发说明](NOTICE)

工程 UUID、本机路径、下载手册和原始运行证据保存在私有目录，发布材料须去标识。

[下一步 · 独立审图](extras/schematic-verified-layout/README.md)
