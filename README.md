# EasyEDA Hardware Workflow

简体中文 · [English](README.en.md)

面向嘉立创 EDA 专业版的五阶段 Agent Skills。从一句需求、已有 BOM、原理图或 PCB 接手，把可复核的设计条件与工程文件交给下一阶段。

[离线体验](#离线体验) · [五阶段与技能](#五阶段与技能) · [安装与使用](#安装与使用)

![五阶段交接，从需求表、已核对料号和原理图，到 PCB 摆位候选和写回复验](assets/readme/workflow.svg)

## 离线体验

在克隆后的仓库根目录执行以下命令，用 Python 3.10 或更新版本从五器件合成样板生成交互预览。

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/preview.py" \
  --board "$pcb_skill/examples/synthetic-board.json" \
  --constraints "$pcb_skill/examples/synthetic-constraints.json" \
  --out runs/preview-demo
```

在浏览器打开 `runs/preview-demo/layout.html`。可以切换 2D 与 3D、查看底面、试排器件并导出候选 JSON。再次运行时用新的输出目录。

## 五阶段与技能

按手上的资料进入对应阶段。有待定条件时把状态随文件交给下一阶段。

### 01 需求整理

![需求样例，给 STM32 和 BMP280 记录 3.3 V 供电、100 kHz I²C 与 SWD 调试接口](01-requirements/easyeda-hardware-requirements/assets/readme/requirements.svg)

从用户原话和已有资料提取供电、接口、板框和装配约束，写明哪些条件待确认、每项如何验收。交付需求表 `requirements.md` 或任务内需求表。 [需求整理 Skill](01-requirements/easyeda-hardware-requirements/README.md) · [样例输入](03-schematic/easyeda-schematic-orchestrator/examples/requirements.json)

### 02 器件选型

![选型示意，按功能、完整订货型号、封装和采购依据收录主控与传感器](02-part-selection/schematic-part-selection/assets/readme/part-selection.svg)

按工况筛选完整订货型号与封装，用原厂资料核对电气条件，并在立创商城国内站核对同一 SKU 的采购信息。交付已选型号和待决项。 [器件选型 Skill](02-part-selection/schematic-part-selection/README.md)

### 03 原理图绘制

[![STM32F103C8T6 与 BMP280 公共测试工程的原生导出图](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png)](03-schematic/easyeda-schematic-orchestrator/docs/images/stm32-bmp280-native.png)

用已确认的电路方案和实际器件库绘制。保存重开后核对位号、物理引脚和网络，交付同版原理图、网表、BOM 及图面审阅记录。图中为仓库已有的原生测试图纸。 [原理图绘制 Skill](03-schematic/easyeda-schematic-orchestrator/README.md)

#### 独立原理图审查

![以示例中的 I2C_SCL 连接为例，从同版图纸核对物理引脚、网络和图面可读性](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/assets/readme/schematic-review.svg)

配合阶段 03，从同一版图纸独立追踪物理线树与逻辑网络，再检查交叉、文字和模块阅读顺序。 [独立原理图审查 Skill](03-schematic/easyeda-schematic-orchestrator/extras/schematic-verified-layout/README.md)

### 04 PCB 布局预览

![离线合成板的 3D 布局界面，显示板框、器件、焊盘与安装孔](04-pcb-html-preview/easyeda-pcb-preview/assets/readme/pcb-preview.webp)

从包含板框和封装的 PCB 快照生成可离线打开的 `layout.html`。检查机械净空、飞线和同面丝印，再导出候选。交付同一版本的 `board.json`、`project.json` 和候选 JSON。 [PCB 布局预览 Skill](04-pcb-html-preview/easyeda-pcb-preview/README.md)

同一版 PCB 还可生成 `verifier.html`，查看供电与回流、近场 EMI、平面谐振和散热对比。建板前可用 `layout-planner.html` 试排板框与外围件，查看拥挤热力图。 [Web 图例与复跑说明](04-pcb-html-preview/easyeda-pcb-preview/README.md#物理场验证)

### 05 PCB 写回与制造预检

![PCB 写回流程，从已选摆位校验源板后写入，再保存重开并回读制造证据](05-pcb-layout/easyeda-pcb-layout/assets/readme/pcb-writeback.svg)

核对已选候选、源板版本和授权写入范围，写入后保存重开，复查实际摆位、焊盘和顶底丝印。可在授权范围内执行指定焊盘对的局部布线，并核对原生 DRC 与双层板 Gerber、钻孔和装配文件。 [PCB 布局 Skill](05-pcb-layout/easyeda-pcb-layout/README.md)

## 安装与使用

在支持 Agent Skills 的本机宿主中打开克隆的工作区，按 [AGENTS.md](AGENTS.md) 进入阶段。可先把一句需求、现有 BOM 或 PCB 快照交给对应 Skill。跨工作区使用时，按宿主配置 Skill 目录，例如 Codex 的 `~/.agents/skills/` 或 Antigravity 的 `~/.gemini/config/skills/`。

- **需求、选型和 PCB 预览**可将各自含 `SKILL.md` 的完整目录注册到宿主。预览还使用阶段 05 的 Python 脚本和页面资源。联网选型使用 Agent Reach。 [立创商城取证说明](02-part-selection/schematic-part-selection/references/lcsc-research.md)
- **原理图**使用安装器部署完整 Skill 和独立 `eso` 运行环境。

  ```sh
  python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
  python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
  ```

  默认路径、Windows 安装和烟雾测试见[原理图安装指南](03-schematic/easyeda-schematic-orchestrator/docs/AI-SETUP.md)。

- **PCB 布局**可独立安装。将 `PCB_SKILL_DIR` 设为宿主支持且尚不存在的 Skill 目录。

  ```sh
  python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$PCB_SKILL_DIR"
  python3 "$PCB_SKILL_DIR/scripts/official_pcb.py" --help
  ```

上机读写使用嘉立创桌面客户端自带的 `LCEDA-Pro` 和公开 `eda.*` API。先核对运行模式、工程、图页与编辑分支。现有原理图编译和候选走线可复用 `easyeda` 离线算法。双层板 Gerber 分析依赖阶段 05 锁定的 Gerbonara。 [现场验证记录](docs/official-cli-verification.md)

## 来源与许可

仓库使用 MIT 许可证。原理图、选型和 PCB 代码来自 `easyeda-schematic-orchestrator` 的 `4a5e805`。预览改编自布局规划器 `low-power-iot-hardware-design`，上游和 Three.js 许可随资源分发。 [项目许可](LICENSE) · [上游说明](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)

独立原理图版本 `v0.2.1` 的源代码压缩包、wheel 和校验和可从历史发布下载。 [v0.2.1 历史发布](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)
