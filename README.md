# 硬件设计工作流

面向嘉立创 EDA 专业版的 AI Agent Skills。可从一句需求开始，也可带着已有 BOM、原理图或 PCB，从对应阶段接手。每阶段都交付下一阶段能核对的文件、版本和验收记录。

## 安装

需要 Python 3.10 或更新版本，以及支持 Agent Skills 的宿主。把 `--dest` 指向宿主实际读取的用户级或项目级 Skills 目录。下面以 macOS／Linux 上的用户级安装为例。

```sh
git clone https://github.com/HXHakf/hardware-design-workflow.git
cd hardware-design-workflow
python3 scripts/install_skills.py --dest "$HOME/.agents/skills" --dry-run
python3 scripts/install_skills.py --dest "$HOME/.agents/skills"
```

重新打开宿主后，调用 `hardware-design-workflow`，说明已有材料和希望交付到哪个阶段。也可直接在克隆目录中使用 [AGENTS.md](AGENTS.md) 导航。安装器在发现同名但内容不同的 Skill 时会报告冲突，避免覆盖已有安装。

**各阶段的额外依赖**

- 在线选型需要立创商城国内站和原厂资料。已配置的网页检索工具可复用。
- 原理图阶段按 [EasyEDA Schematic Orchestrator 的安装指南](https://github.com/HXHakf/easyeda-schematic-orchestrator/blob/bb19a6196600ef1d5d05e2175bd33c931358decf/docs/AI-SETUP.md) 安装 `eso`。现场读写还需要 [easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent)、配套 CLI／Connector 和处于「全在线」模式的嘉立创 EDA 专业版桌面客户端。
- 直接从合成 JSON 生成双预览使用 Python 标准库。导入原生 `.epro2`、铜皮分析和制造预检的依赖见 [PCB 操作细则](05-pcb-layout/easyeda-pcb-layout/references/procedures.md)。

## 五阶段

| 阶段 | 入口 | 下一阶段核对的内容 |
| --- | --- | --- |
| 01 需求梳理 | [需求 Skill](01-requirements/easyeda-hardware-requirements/SKILL.md) | 功耗与峰值负载、接口电平、板框、采购与验收条件 |
| 02 器件选型 | [选型 Skill](02-part-selection/schematic-part-selection/SKILL.md) | 完整型号、C 号、封装、原厂依据、选定状态 |
| 03 原理图 | [原理图交接 Skill](03-schematic/hardware-workflow-schematic/SKILL.md) | 设计确认、图纸、网表、BOM、保存重开与新鲜回读 |
| 04 PCB 双预览 | [PCB 预览 Skill](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) | 同版快照、2D／3D 布局页、回流／EMI／温升估算页和候选摆位 |
| 05 布线与打样预检 | [PCB 布局 Skill](05-pcb-layout/easyeda-pcb-layout/SKILL.md) | 分批布线和写入门禁、14 项评分、原生 DRC、Gerber／钻孔／贴片坐标 |

固件联调可使用[软硬接口交接模板](templates/firmware-handoff.md)，对齐物理引脚、网络、电平、峰值负载与上电时序，再记录上板和实测结果。

## 离线体验

以下命令在克隆后的仓库根目录运行。每次预览使用新的运行目录。

```sh
pcb=05-pcb-layout/easyeda-pcb-layout
run=$(mktemp -d)
python3 "$pcb/scripts/preview.py" \
  --board "$pcb/examples/synthetic-board.json" \
  --constraints "$pcb/examples/synthetic-constraints.json" \
  --out "$run/preview"
python3 "$pcb/scripts/epro_to_verifier.py" "$pcb/examples/synthetic-board-pack.json" \
  --verify-json "$pcb/examples/synthetic-verify.json" -o "$run/verifier.html"
python3 "$pcb/scripts/route_lint.py" constraints "$pcb/examples/synthetic-plan.json" \
  -o "$run/route-constraints.json"
python3 "$pcb/scripts/route_lint.py" order "$pcb/examples/synthetic-plan.json" \
  --constraints "$run/route-constraints.json"
python3 "$pcb/scripts/route_lint.py" lint "$pcb/examples/synthetic-plan.json" \
  --constraints "$run/route-constraints.json"
printf '%s\n' "$run/preview/layout.html" "$run/verifier.html"
```

打开 `layout.html` 查看顶底面、切换 2D／3D 并导出候选。在 `verifier.html` 查看带合成负载条件的分析。物理场页面用于工程估算和问题定位，最终结论以原生检查、独立分析及实测为依据。[样板说明](05-pcb-layout/easyeda-pcb-layout/examples/README.md) · [验证范围](docs/validation.md)

## 来源与许可

项目使用 [MIT](LICENSE)。PCB 工具沿用上游规划器、工艺规则及 Three.js 的许可与署名。组件版本和许可证见 [NOTICE](NOTICE) 及 [PCB 上游来源](05-pcb-layout/easyeda-pcb-layout/assets/UPSTREAM.md)。
