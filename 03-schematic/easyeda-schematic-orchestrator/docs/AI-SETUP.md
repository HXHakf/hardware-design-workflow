# 从 GitHub 链接安装并使用：给 AI 的执行指南

仓库：https://github.com/HXHakf/hardware-design-workflow

本项目在本机部署 Skill 和 Python CLI，无须额外模型密钥。原理图安装器提供 `eso`、`eso-online` 与 `pcb-online` 三个入口。全在线工程仍通过已登录的官方桌面客户端操作。使用前按[全在线绘图](../references/online-design.md)核实模式和目标。安装阶段 05 后用 `EASYEDA_PCB_SKILL` 指定非默认工具目录。
宿主 AI（例如 Codex）理解自然语言、查资料、发问和确认；`eso` 管理结构化输入、规则和执行证据。
现场读写使用嘉立创桌面客户端自带的官方 `LCEDA-Pro` 和公开 `eda.*` API。现有编译器用于本地布局和编译。

通用工作流的安装与发布检查覆盖知识库、设计规范、软件和代表性 EDA 执行流程。
具体项目开始后，再依据需求确定型号与工况。用户只提供型号时，宿主按
[官方手册与应用电路](../references/input-and-questions.md#官方手册与应用电路)获取手册并审阅参考电路。
安装后可先按[常用元件类别](../references/component-knowledge.md)查阅 25 类基础卡，再关联具体应用电路。

## 1. 安装前只读检查

- 检查 Git、Python ≥3.10（包括 `venv` 和 `pip`）；部分 Linux 发行版需另装对应的 python3-venv。
- 检查既有 `eso --version`、`LCEDA-Pro --help` 和本地编译器 `easyeda --version`。
- 无 Python ≥3.10 时先选择可用的新解释器；不要假设系统默认 `python3` 足够新。
- 安装与离线验证阶段可在工程关闭时进行。

## 2. 获取源码并安装

macOS/Linux（`python3` 须满足版本；若不满足，换成已安装的具体解释器）：

```bash
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
python3 scripts/install.py --dry-run
python3 scripts/install.py
"$HOME/.local/bin/eso" --version
```

Windows PowerShell（先确认 `py -3 --version` ≥3.10）：

```powershell
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow/03-schematic/easyeda-schematic-orchestrator
py -3 scripts/install.py --dry-run
py -3 scripts/install.py
& "$HOME\.local\bin\eso.cmd" --version
```

安装脚本仅复制明确列出的源码/参考文件，创建专用虚拟环境，通过 pip 安装项目及依赖，
并生成 launcher。桌面客户端与本地编译器沿用独立安装。
完整 Skill 包含 `extras/schematic-verified-layout` 的布局规范及附加审计工具，文字测量复用
随 Python 包分发的 `eso.svg_text`。wheel 单独提供核心 CLI；完整 Skill 使用本安装器。
安装器生成的 launcher 使用 Python 隔离模式，从专用环境加载已安装版本。开发仓库源码时使用
`PYTHONPATH=. python -m eso.cli`；检查部署版本时调用安装器输出的 launcher。依据见
[Python 隔离模式文档](https://docs.python.org/3.13/using/cmdline.html#cmdoption-I)。
默认输出位置为下表。

| 内容 | 位置（相对用户主目录） |
|---|---|
| 完整 Skill | `.agents/skills/easyeda-schematic-orchestrator` |
| 专用 Python 环境 | `.local/share/easyeda-schematic-orchestrator/venv` |
| 命令入口 | `.local/bin/eso`；Windows 为 `eso.cmd` |

不在 PATH 时直接使用完整 launcher 路径，不必先改全局环境。
可通过 `--skill-dir`、`--runtime-dir`、`--bin-dir` 指定互不包含且在源码外的目录。
更新时在原 checkout 执行 `git pull --ff-only` 后重跑安装器；保留旧 Skill 备份，不删除用户文件。
遇到已有未标记的 Skill/命令时先检查；确认是应替换的副本后才加 `--replace`，旧副本会备份。
未标记的既有 runtime 不接管，请选新 `--runtime-dir`。安装失败不代表已整体回滚，依据错误重试或恢复备份。
卸载时仅删除安装输出中列出的专用目录/launcher；用户的运行证据与上游组件分别保留。

Codex 应发现原理图编排入口 `easyeda-schematic-orchestrator`。
需求、选型、HTML 预览和 PCB 布局按 [五阶段工作流](https://github.com/HXHakf/hardware-design-workflow) 分别注册。
若未发现新 Skill，让客户端重新加载或重启；不要为了测试发现机制创建用户聊天或修改模型设置。
其他宿主可用 `--skill-dir` 指向其支持的 Skill 位置。原理图独立版的历史 CI 覆盖 Linux、macOS、Windows 的
独立安装、重复安装和安装后回归，Codex Skill 发现与 EDA 现场验收已在 macOS 实测。
其他宿主的 Skill 发现方式仍需按该宿主核验。

## 3. 离线烟雾测试（无 EDA 写入）

使用安装输出中的专用 Python（macOS/Linux 示例）：

```bash
"$HOME/.local/share/easyeda-schematic-orchestrator/venv/bin/python" scripts/demo_workflow.py --out runs/offline-demo
"$HOME/.local/bin/eso" intake --text '我要画一个STM32最小系统' --out runs/intake.json
"$HOME/.local/bin/eso" assess runs/intake.json
"$HOME/.local/share/easyeda-schematic-orchestrator/venv/bin/python" -m unittest discover -s tests -v
```

Windows 将上述 Python 换为 `.local\share\easyeda-schematic-orchestrator\venv\Scripts\python.exe`，
命令入口换为 `eso.cmd`，PowerShell 用 `& "完整路径" 参数` 执行。
自定义目录时使用安装器实际输出，不能继续抄默认路径。
成功条件：版本输出、出现缺参问题、demo 产生中文 Contract **草稿**和电路计划，
状态仍待用户确认；不得出现 approval 或 EDA 调用。上游离线集成需要设置 `EASYEDA_BIN`，
未设置时对应测试显示跳过，具体数量以当前测试输出为准。

## 4. 现场能力检查

用客户端自带的 `LCEDA-Pro --help`、`LCEDA-Pro doctor` 与 `LCEDA-Pro session list` 核验安装和会话。设置 `LCEDA_PRO_BIN` 或在 `eso` 使用 `--lceda` 可选择已核实的官方程序。通过 `doc api --class-name ... --method-name ...` 核对本机支持的方法和参数。[官方 CLI 文档](https://prodocs.easyeda.com/en/api/guide/cli.html)

本地编译器通过 `--offline-planner` 或 `ESO_OFFLINE_PLANNER_BIN` 指定。可选用环境变量 `EASYEDA_BIN` 跑真实离线 materialize、lib-layout、compose 和 Apply dry-run 集成测试。历史安装和兼容性记录见[验证记录](VALIDATION.md)。

## 5. 用户开始设计时

读取 [SKILL.md](../SKILL.md)。自然语言触发示例：

> 我要画一个 STM32 + I2C 传感器原理图，缺什么先问我。

分类 → 每轮最多三问/选型 → 重算默认 → 中文 Design Contract → 用户确认 → 完整 plan 与真实库绑定。
用户只要方案或正在安装/开发工作流时，可停留离线，不追问测试工程。

实际绘图使用明确授权的本地 `ESO-TEST-*` 文件夹工程空白页或[绑定授权的本地空白页](../references/design-contract.md#本地页授权)。用 `eso discover --out ...` 记录官方 CLI 和会话，`eso --mode half_offline --project-path ... doctor --live --target ...` 核对该页的完整观测和本地编译兼容性。命令、模式和分支参数见[官方 CLI 迁移复验](../../../docs/official-cli-verification.md)。

完整入口、参数、测量与重放约束见 [README](../README.md)、[工作流](WORKFLOW.md) 和
[测量衔接](../references/measurement-bridge.md)。内置 MCU／传感器参考包含 STM32F103C8T6 最小系统与 BMP280，
知识库另支持受限 NPN/NMOS 开关计划。通用元件卡提供宿主审阅资料，LDO 等其他电路由宿主依据原厂证据编写 plan。

## 6. 向用户报告安装结果

分别报告已安装路径、实际版本、离线测试结果、本地编译器是否可用、官方会话是否实测、现场绘图是否验收，
以及下一项具体阻断。不要用一个笼统“成功”覆盖这些状态。禁止将本机绝对路径/工程 UUID/运行记录提交公共仓库。
