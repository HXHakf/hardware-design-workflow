# 哪些硬件工作流值得借鉴

2026-12-12 · 面向嘉立创 EDA 专业版五阶段工作流。外部产品依据公开文档与仓库查阅，验证数据来自本仓离线样例。没有上传设计文件，也未对这些商业产品做性能排名。

## 选取依据

优先解决能复现、能定位到器件或输入文件、修正后可以复跑的问题。原工作流已有原厂取证、库绑定、图面复核、保存重开、摆位与逐段写回、Gerber 丝印检查。下面的改动复用这些入口。

| 参考对象 | 值得借鉴的做法 | 本次取舍 |
|---|---|---|
| [嘉立创官方审图 Skill](https://github.com/easyeda/easyeda-schematic-review-skill) 和 [网表对比](https://prodocs.lceda.cn/cn/faq/schematic/) | 用原生网表做离线审查，按网络定位脚号差异 | 继续使用已有 `eso review-netlist`。同一份 `.enet` 直接交给 PCB 复核，减少一次人工抄表 |
| [KiCad CLI](https://docs.kicad.org/10.0/en/cli/cli.html) 和 [KiBot DRC](https://kibot.readthedocs.io/en/latest/configuration/preflights/drc.html) | 把原理图与 PCB 一致性作为可自动执行的检查，结果可被后续命令读取 | 增加逐脚对账、明确返回码和候选绑定。保留原生 DRC 和 Gerber 预检 |
| [Altium 365 设计数据比较](https://www.altium.com/documentation/altium-365/design-data-comparison) 和 [Altium 同步机制](https://www.altium.com/documentation/altium-designer/sch-pcb/keeping-synchronized) | 分开看料号、网络、布局及制造数据，先看差异再执行变更 | `schematic_delta.py` 先报物料和逐脚变化。PCB 视觉差异仍用[嘉立创 PCB 对比](https://prodocs.lceda.cn/cn/pcb/tool-pcb-comparison/)。本次未实现跨版本 Gerber 图像叠加 |
| [Flux](https://docs.flux.ai/flux/reference/copilot) | 用工程内的器件、网络、规则和手册提供审图上下文 | 继续沿用本地知识库、原厂页码和实际工程。复核换料时把变化的物料属性与受影响电路一起查 |
| [Nordic PPK2](https://www.nordicsemi.com/Products/Development-hardware/Power-Profiler-Kit-2) | 同步观察代码活动与电流波形 | 估算阶段先记录动作时间窗，样机阶段按板版和固件版本用波形反查。没有依赖特定仪器，也未接入仪器采集 |
| [开物](https://github.com/donghuixin/low-power-iot-hardware-design) 及后续 [EdgeWright](https://github.com/donghuixin/EdgeWright)、[TraceSurgeon](https://github.com/leeechsh/TraceSurgeon) | 原仓声明停止增加功能，后续分别探索跨域约束和局部改线 | 现有布局和场验证器继续沿用固定来源。让脚本复核数据，设计者判断取舍。后续项目的设计方向与计划不作为已经验证的功能，不接入自动布线 |

## 从哪里用起

- **新板与电源改版**。按[需求技能](../01-requirements/easyeda-hardware-requirements/SKILL.md)记录工作周期、常开负载和并发动作。电流、电压、内阻、温度和工作时序有一项变化就重算对应条件。把峰值窗口和裕量交给电源选型。
- **改料、改脚、转板**。直接使用[改版与图板对账命令](../05-pcb-layout/easyeda-pcb-layout/references/revision-checks.md)。更换器件只要型号、封装或供应商编号变了，即使网络没变，也复核该位号。模型推断不改变已确认的料号。
- **布线和出图**。只改确认范围内的线段。检查本次与前版的板框、焊盘、回流路径、丝印、阻焊和钻孔差异。保留现有针对“DRC 无报错但丝印相交”的制造测试。仅有概念几何时交付估算。
- **交给固件和样机**。以板版、固件版本和工况为单位，带上本次更改的位号、引脚和网络，给出最值得测的一段时间。比如在 Wi-Fi 发射和刷屏重叠的 5 ms，同步采输入端最低电压与两个动作的时序。复测记录测点、仪器、温度、源条件和波形，换板或固件后重新判断适用性。

## 合成回归的预期结果

| 故意改变的条件 | 应观察到的结果 |
|---|---|
| 1 秒周期内，两次 10 ms 动作分别为 240 mA 和 160 mA，末期开路 3.30 V，总串阻 1 Ω | 重叠 5 ms 时 400 mA、2.90 V。两段首尾相接时 240 mA、3.06 V。两者均为 4 mA 平均电流 |
| 只改 U1 采购编号和封装 | 单列 U1 两个变化字段，网络差异为空 |
| U1 第 3 脚在原理图为 SDA，PCB 改为 SCL | 差异报告定位 `U1.3`，带网表的预览拒绝导出错误候选 |
| 错版铜包把 U1 水平移 6 mm | 命令行拒绝生成。浏览器单独导入和成对导入都拒绝，保留当前视图 |
| 更改已经生成的铜皮验证页内的负载值 | 页面检测到组合变化，停止计算。重新核对工况再生成 |

## 离线复跑

从仓库根目录运行。使用已装好原理图依赖的 Python，制造测试按 PCB 技能锁定的 Gerbonara 环境执行。完整离线求解用已有的 `EASYEDA_BIN`，官方补充审图用 `ESO_TEST_OFFICIAL_REVIEW` 指向已核验的独立检出。浏览器脚本另用具备 Playwright 和 Edge 的本机环境。

```sh
python3 -m unittest discover -s 01-requirements/easyeda-hardware-requirements/scripts -v
(cd 03-schematic/easyeda-schematic-orchestrator && python3 -m unittest discover -s tests -v)
pcb=05-pcb-layout/easyeda-pcb-layout
uv run --no-project --python 3.12 --with-requirements "$pcb/requirements-fab.txt" python -m unittest discover -s "$pcb/tests" -v
python3 "$pcb/tests/browser_review_smoke.py"
```

测试数据仅用于验证识别错误和交接行为。电源参数、铜覆盖率以及器件不代表可投板设计。现场仍需官方客户端会话、保存重开、回读与当前候选的实测证据。
