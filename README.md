# EasyEDA Hardware Workflow

面向嘉立创 EDA 专业版桌面客户端的硬件设计 Skill。可以从一句需求开始，也可以带着已有 BOM、原理图或 PCB，从对应阶段接手。

![Python](https://img.shields.io/badge/Python-%E2%89%A53.10-162823?style=flat-square&logo=python&logoColor=dbe893) ![Stages](https://img.shields.io/badge/%E9%98%B6%E6%AE%B5-5-162823?style=flat-square&logoColor=dbe893) ![EasyEDA Pro](https://img.shields.io/badge/EasyEDA_Pro_%E5%85%A8%E5%9C%A8%E7%BA%BF-162823?style=flat-square&logoColor=dbe893)

## 五阶段工作流

**用户需求 → 选型 → 原理图绘制 → PCB 布局 HTML 预览 → PCB Layout**

| 阶段 | Skill 入口 | 交给下一阶段 |
| --- | --- | --- |
| 01 用户需求 | [easyeda-hardware-requirements](01-requirements/easyeda-hardware-requirements/SKILL.md) | 功能、供电和接口、板框与装配约束、采购条件、验收指标、待决问题 |
| 02 选型 | [schematic-part-selection](02-part-selection/schematic-part-selection/SKILL.md) | 功能块对应的完整订货型号、立创编号、封装、资料依据和选定状态 |
| 03 原理图绘制 | [easyeda-schematic-orchestrator](03-schematic/easyeda-schematic-orchestrator/SKILL.md) | 已确认的设计方案、原理图、对应网表与 BOM、位号与封装、连接与读图验收 |
| 04 PCB 布局 HTML 预览 | [easyeda-pcb-preview](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) | 目标 PCB 快照、交互式 `layout.html`、同版 `project.json`、选中的摆位候选 |
| 05 PCB Layout | [easyeda-pcb-layout](05-pcb-layout/easyeda-pcb-layout/SKILL.md) | 嘉立创 PCB 持久化结果、丝印与原生 DRC 结果、授权范围内的局部布线和打样前检查 |

阶段 03 依据实际确认的型号绘制。阶段 04 从已建立板框并导入封装的 PCB 读取数据，在本地 HTML 里比较摆位。进入阶段 05 前，要核对用户选中的候选、对应 PCB 版本与写入范围。新增或调整布局后，用保存重开的版本复查实际位置、焊盘与顶底丝印。阶段 05 支持指定焊盘对的局部走线和双层板制造文件核对。整板布线、下单和实物验证按具体项目另行安排。

## 真实工程图

**EPD7.3 电子纸相框 · 双版本共用电源**

这块 7.3 英寸电子纸相框通用板为 Web 版和本地 TF 卡版共用。两版共用电池接口，按装配版本使用对应的 3.3 V 稳压支路。P1–P5 和 PCB1 来自嘉立创 EDA 的「双版本共用电源」分支。

[![P4 稳压原理图与 PCB1 顶面回读图](examples/epd73-dual-power/overview.webp)](examples/epd73-dual-power/README.md)

[查看完整工程图册](examples/epd73-dual-power/README.md) · [五页原理图](examples/epd73-dual-power/README.md#原理图) · [PCB 正反面](examples/epd73-dual-power/README.md#pcb1)

## 先体验 PCB 预览

克隆仓库后，在根目录用 Python 3.10 或更新版本生成五器件合成样板。此示例可完全离线运行。

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
pcb_skill=05-pcb-layout/easyeda-pcb-layout
python3 "$pcb_skill/scripts/preview.py" \
  --board "$pcb_skill/examples/synthetic-board.json" \
  --constraints "$pcb_skill/examples/synthetic-constraints.json" \
  --out runs/preview-demo
```

在浏览器打开 `runs/preview-demo/layout.html`。可以切换 2D 与 3D、翻到板底、拖动和旋转器件，查看飞线及同面丝印文字冲突，再导出候选 JSON。再次生成时请使用新的输出目录。

## 安装与使用

克隆仓库后，用支持 Agent Skills 的本机 AI 打开工作区，按 [AGENTS.md](AGENTS.md) 读取阶段入口。跨工作区使用时，阶段 03 和阶段 05 分别用下方安装器部署。其他阶段把各自含 `SKILL.md` 的完整目录注册到宿主。macOS 上的 Codex 使用 `~/.agents/skills/`，Antigravity 使用 `~/.gemini/config/skills/`。支持目录软链接的宿主可以直接链接仓库中的目录。同一宿主已有该 Skill 时，先核对现有路径和版本，再选择复用或更新。

原理图的 `eso` 需要独立 Python 环境，使用随包安装器。具体路径、Windows 入口和烟雾测试见[原理图安装指南](03-schematic/easyeda-schematic-orchestrator/docs/AI-SETUP.md)。

```sh
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
```

独立安装 PCB Skill 时，从同一检出打包阶段 05 和对应版本的 `official_eda`。把 `PCB_SKILL_DIR` 设为宿主下尚不存在的 Skill 路径。安装后，PCB 命令使用该目录内的适配包，Python 需为 3.10 或更新版本。

```sh
python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$PCB_SKILL_DIR"
python3 "$PCB_SKILL_DIR/scripts/official_pcb.py" --help
```

- 联网选型通过 Agent Reach 检索，按 [立创商城取证说明](02-part-selection/schematic-part-selection/references/lcsc-research.md) 和原厂资料核对。
- 现场读写使用桌面客户端自带的 `LCEDA-Pro` 和公开 `eda.*` API。先核对窗口内运行模式、工程和图页。已授权本地副本可以自动写入。全在线 PCB 写回还需要官方锚点和桌面版本管理器中已核实的编辑分支。云版节点、分支和恢复走官方版本管理器。
- 现有原理图编译与 PCB 候选走线可复用本机 `easyeda` 的离线算法。使用方式、实测范围和版本管理入口见[官方 CLI 迁移复验](docs/official-cli-verification.md)。
- HTML 预览和 PCB Layout 共用阶段 05 的 Python 脚本与页面资源。双层板 Gerber 分析使用其 `requirements-fab.txt` 中锁定的 Gerbonara。

可以直接对宿主说「按这个仓库的流程整理我的需求，再给我嘉立创选型」或「把已验收的 PCB 做成 HTML 预览，先给我试排」。工程快照、生成页面和写回证据保存在本地 `runs/` 或项目的私有目录。

## 来源与许可

原理图、选型和 PCB 代码基于 `easyeda-schematic-orchestrator` 的 `4a5e805`，其中包含 Gerber 丝印文字与图形交叠定位。原理图模块保留原有运行环境、知识库和审图工具。项目许可见 [LICENSE](LICENSE)。预览界面改编自 [low-power-iot-hardware-design 的布局规划器](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)，上游和 Three.js 许可随资源和生成页面分发。

原理图独立版的 [v0.2.1 历史发布](https://github.com/HXHakf/hardware-design-workflow/releases/tag/v0.2.1)保留原始源码压缩包、wheel 和校验和。当前五阶段版本按上面的源码安装。
