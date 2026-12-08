# ![硬件设计工作流，右侧为合成 PCB 样板的俯视示意](assets/readme/hero.svg)

面向嘉立创 EDA 专业版的 Agent Skills。从一句需求、已有 BOM、原理图或 PCB 接手，把设计条件、图纸版本和检查记录交给下一阶段。

[![Python](https://img.shields.io/badge/Python-%E2%89%A53.10-162823?style=flat-square&logo=python&logoColor=dbe893)](https://www.python.org/) [![Skills](https://img.shields.io/badge/Skills-6-162823?style=flat-square&logoColor=dbe893)](skills/hardware-design-workflow/SKILL.md) [![PCB 回归](https://img.shields.io/badge/PCB_%E5%9B%9E%E5%BD%92-70_%E9%A1%B9-162823?style=flat-square&logoColor=dbe893)](docs/validation.md) [![EasyEDA Pro](https://img.shields.io/badge/EasyEDA_Pro-162823?style=flat-square&logoColor=dbe893)](https://pro.lceda.cn/) [![License](https://img.shields.io/badge/license-MIT-162823?style=flat-square)](LICENSE)

[跑一次离线演示](#离线体验) · [查看五阶段](#五阶段) · [安装 Skill](#安装与项目依赖) · [验证记录](#验证记录)

## 合成板实录

下图使用仓库自带的同一块合成样板。布局页记录器件和候选摆位，物理场页按给定的电源、负载和环境条件显示估算结果。

### 布局预览

![合成板的 2D 布局预览，显示板框、器件、网络飞线与布局检查](assets/readme/layout.webp)

在浏览器试排、旋转或翻板，确认候选后可导出 JSON，供后续写入检查。

### 物理场预览

![同一合成板的物理场预览，显示供电和回流估算以及右侧检查报告](assets/readme/verifier.webp)

供电与回流、电磁、温度三类视图辅助定位复核点。该示例采用布线前估算模式。

## 从哪里开始

- **先体验工具**。克隆仓库，用 Python 生成同一合成板的两张离线预览。准备 Python 3.10+ 和浏览器即可。
- **从已有项目接手**。带上当前版本的需求、BOM、原理图或 PCB，按[五阶段](#五阶段)选择入口。向 Agent 说明已有材料、想交付到哪一阶段，以及要核对的条件。

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
```

## 离线体验

在仓库根目录执行。两个脚本使用 Python 标准库，生成的网页可以直接离线打开。

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
run=$(mktemp -d)
python3 "$pcb/scripts/preview.py" \
  --board "$pcb/examples/synthetic-board.json" \
  --constraints "$pcb/examples/synthetic-constraints.json" \
  --out "$run/preview"
python3 "$pcb/scripts/epro_to_verifier.py" "$pcb/examples/synthetic-board-pack.json" \
  --verify-json "$pcb/examples/synthetic-verify.json" -o "$run/verifier.html"
printf '%s\n' "$run/preview/layout.html" "$run/verifier.html"
```

| 打开生成的文件 | 可以查看或操作 |
| --- | --- |
| `preview/layout.html` | 切换 2D／3D 和顶底面，核对器件位置、接口、安装孔及丝印，试排后导出摆位候选。 |
| `verifier.html` | 在合成负载和环境条件下查看电流与回流路径、EMI 和温升的估算，定位值得复核的区域。 |

合成板使用教学用的电源和负载条件，未提供原生铜皮。实际项目应核对同版板卡、真实电源树和负载，按需叠加已核对的铜皮，再结合原生 DRC、独立分析和样机实测验收。[合成样板与走线示例](05-pcb-layout/easyeda-pcb-layout/examples/README.md) · [PCB 操作细则](05-pcb-layout/easyeda-pcb-layout/references/procedures.md)

### 顺手跑一次布线检查

仓库还提供一个独立的走线样例。它用于演示约束生成、布线优先级和 14 项评分。沿用上一段的 `pcb` 和 `run`，在同一个终端执行。

```sh
plan="$pcb/examples/synthetic-plan.json"
rules="$run/route-constraints.json"
python3 "$pcb/scripts/route_lint.py" constraints "$plan" -o "$rules"
python3 "$pcb/scripts/route_lint.py" order "$plan" --constraints "$rules"
python3 "$pcb/scripts/route_lint.py" lint "$plan" --constraints "$rules"
```

## 五阶段

| 阶段与入口 | 下一阶段接收并核对 |
| --- | --- |
| 01 [需求梳理](01-requirements/easyeda-hardware-requirements/SKILL.md) | 供电与峰值负载、接口电平、板框与机械限制、采购和验收条件。 |
| 02 [器件选型](02-part-selection/schematic-part-selection/SKILL.md) | 完整订货型号、立创 C 号、封装、原厂依据及选定状态。 |
| 03 [原理图与审图](03-schematic/hardware-workflow-schematic/SKILL.md) | 对应版本的图纸、网表和 BOM，以及保存重开、逐脚回读和审图记录。 |
| 04 [PCB 双预览](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) | 同版 PCB 快照、两张预览、约束和选中的摆位候选。 |
| 05 [布线与打样预检](05-pcb-layout/easyeda-pcb-layout/SKILL.md) | 分批布线的写入与回读记录、14 项布线评分、原生 DRC、Gerber／钻孔／贴片坐标。 |

交给固件时，以版号对齐物理引脚、GPIO／复用、原理图网络、电平、峰值负载和上电顺序，并记录上板条件、测量结果和未决事项。[软硬接口交接模板](templates/firmware-handoff.md)

### 从预览进入实板写回

保留同版的 `board.json`、`preview/project.json`、导出的摆位候选和约束。需要复核物理场时一并保留电源树和负载条件。板版本或候选有变化时先重新核对，再确认写入范围和回退点。写入后保存、重开、回读，以当前板的原生 DRC 和制造文件继续验收。

## 安装与项目依赖

安装需要 Python 3.10+ 和支持 Agent Skills 的宿主。将 `--dest` 指向宿主实际读取的用户级或项目级目录。以下以 macOS／Linux 的用户级目录为例。

```sh
python3 scripts/install_skills.py --dest "$HOME/.agents/skills" --dry-run
python3 scripts/install_skills.py --dest "$HOME/.agents/skills"
```

重新打开宿主后，调用 `hardware-design-workflow`。安装器会报告同名异版冲突并保留现有 Skill。也可从克隆目录直接按仓库说明进入对应阶段。[统一入口](skills/hardware-design-workflow/SKILL.md) · [仓库导航](AGENTS.md)

- **在线选型**需要访问立创商城国内站和器件原厂资料，可复用宿主已有的网页检索工具。
- **原理图**通过 `eso` 运行编排流程。现场读写还需要 `easyeda-agent`、配套 CLI／Connector，以及处于「全在线」模式的嘉立创 EDA 专业版桌面客户端。[原理图安装指南](https://github.com/HXHakf/easyeda-schematic-orchestrator/blob/bb19a6196600ef1d5d05e2175bd33c931358decf/docs/AI-SETUP.md) · [easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent)
- **实际 PCB 工程**按任务准备原生快照或 `.epro2`。导入、实铜分析和制造预检的依赖与命令见各操作章节。现场写入前确认工程、版本、授权和回退点，写后保存重开并回读。[PCB 操作细则](05-pcb-layout/easyeda-pcb-layout/references/procedures.md)

## 验证记录

首发记录覆盖全部 **6 个 Skill 入口**的安装检查和 **70 项 PCB 离线回归**。记录中的回归启用了本机 EasyEDA CLI 的离线合成测试。真实工程仍需逐项目核对桌面客户端回读、原生 DRC 和制造文件，并在样机上记录测量条件与结果。[验证记录与复跑命令](docs/validation.md)

## 来源与许可

项目采用 MIT 许可。原理图流程复用 EasyEDA Schematic Orchestrator 和 easyeda-agent。PCB 工具沿用 donghuixin/low-power-iot-hardware-design 的布局预览器、布线和工艺规则及物理场验证器，并随附 Three.js r170。上游版本、许可文本和署名见项目记录。[MIT 许可](LICENSE) · [NOTICE](NOTICE) · [PCB 上游来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)
