# PCB 方案核对、分批与布局检查

此页是可选的离线方案复核。原生铜操作另需[同版布局决定](../SKILL.md#布线前停下)，沿用同一条真实决定的原话与出处即可。分数默认只供比较，不替代实铜和制造验收。

## 1. 哪些事由谁决定

用户定用途、明确的取舍和交付范围。先从图纸、同版原始文件和已有决定核对可查事实。拿不准时用真实场景解释影响，例如接口移到短边会怎样影响外壳开孔。优先给出能保持已定约束的推荐做法。方向未定可先做只读检查或可回退样稿。

`design_gate.py` 服务于本地布线工具。整板任务接续和官方编辑器写入各自核对工程、目标、范围与证据。既有预览、只读 `lint/order`、`layout_lint.py`、`finish_lint.py` 和内部分析均可直接使用。这些脚本不能授权改原件、购买、投板或发布。

| 进度 | 需核实的依据 | 本地核对范围 |
|---|---|---|
| G0 需求与工艺 | 用途、峰值供电、无线、环境、层数、板厚、板厂 | 复用已知要求 |
| G1 机械 | 板框、外壳、限高、孔位、固定接口和禁布区 | `place` 覆盖 G0 至 G1 |
| G2 分区 | 功能块、信号流、用户看过的同版布局和截图原件 | 供布局检查 |
| G3 布局 | `layout_lint.py --brief` 通过，匹配 G0 至 G2，P0 清零，保留 P1/P2 有明确决定 | 供布线规划 |
| G4 布线 | 逐层用途、实际优先级、具体网络与方法、差分、等长和电源条件、项目另有约定时核对目标分 | `route` 覆盖 G0 至 G4 |
| G5 出图准备 | 丝印、极性、编号、泪滴、反标、截图和 `finish_lint.py` 结果。保留 P1 有独立依据 | `finish` 覆盖 G0 至 G5 |
| G6 交付 | 当版布线报告、P0 清零、核对项目硬约束，原生 DRC、最终截图和实际决定 | `deliver` 仍单独验收，不能由前面的决定推断 |

## 2. 复用决定与实际分批

新任务缺少记录时使用 `design_gate.py init`。`你定` 是对所讨论选择的委托，由助手查明约束、给出判断并记录依据，不能写入电流、尺寸、型号或完成状态。`ask … G5` 按建议、待查信息和证据分类。先查原件，极性、反标、截图和泪滴完成情况按真实结果填写。

```sh
python3 scripts/design_gate.py status "$BRIEF"
python3 scripts/design_gate.py ask "$BRIEF" G5
python3 scripts/design_gate.py proposal "$BRIEF" --stage route
```

优先复用覆盖本版的真实决定。若用户尚未看过方案，集中说明会影响交付的选择、例外和不确定性。只在已核对原话确实接受对应阶段的当版方案后登记。`proposal` 仅生成摘要和依据，不产生同意。`DECISION` 指向有以下六个字段的 JSON 文件。

- `stage` 取 `place`、`route` 或 `finish`，按实际同意范围选择。`basis_sha256` 取核对时的完整输出摘要。
- `direction` 记录用户要实现的结果、约束和停点。`source` 为可查的消息、事项引用或绝对路径。`quote` 保留对应阶段的原话。`decision` 仅在确认无误时填 `accepted-current-plan`。
- 脚本只能检查字段、版本和部分歧义，无法认证人或替人理解语义。含否定、仅委托选型、范围有疑义或没有依据时保留为草案，不拼接、改写或代填原话。优先查原决定，确有实质分歧才请用户判断。P1/P2 例外另附对应 `rule`、`refs`、`why` 和 `decision_ref`。

```sh
python3 scripts/design_gate.py record-plan "$BRIEF" --decision "$DECISION" --out "$REVIEWED"
python3 scripts/design_gate.py require "$REVIEWED" --stage route
python3 scripts/design_gate.py batches "$REVIEWED"
python3 scripts/design_gate.py batches "$REVIEWED" --remaining "$REMAINING"
python3 scripts/route_lint.py gate "$PLAN" --brief "$REVIEWED"
```

- `REVIEWED` 是同目录的新 JSON 文件。`reviewed` 记录集中核对，逐关模式的 `confirmed` 和逐档确认码保持独立。沿用原逐关习惯时，用 `summary`、`confirm` 和 `confirm-tier` 登记真实回复，旧模式布线仍用 `--nets` 指明本批网络。扩展面板或 MCP 有自身限制，此处只说明本地脚本。
- 仅改 G4 时保留仍匹配的 G0 至 G3，更新布局截图后重新核验 G2 证据，铜操作仍按实际布局判断授权。新旧记录并存时，失效的集中核对不能退回旧码放行。变更后先出受影响部分的差异，再核对新版本。
- `batches` 只输出计划和待补项。按已核对的清单顺序，每档每批最多 8 网。`REMAINING` 为从同版进度与实铜回读得到的剩余网络名称数组。使用前核实真实连通性。空数组只说明传入的清单为空。通配词不能替代具体网络。
- `PLAN` 只含本批实际线段和过孔，格式见[布线约束](16-routing-constraints.md)。集中核对后脚本可直接提取网络并检查范围。未通过不得写板。`route_fix.py --local` 将 JSON 修复结果另存，再复跑 `gate`。混合铜包、越界网络、空计划和无效几何不能作为写入计划。整块 KiCad 或整板等长改写仍沿用原有逐关路径。G6 核对时，集中模式也会按最终报告和截图内容更新确认码。
- 在已授权范围内完成一批就回读、验几何与连通性、跑原生 DRC 和布线检查，留存截图和结果。通过后继续。用户指定停点、要改变已定约束、有新增风险或例外时再请决定。最终实铜、回流、图板一致性、打样与正式放行仍需各自证据。

## 3. `design-brief.json` 关键字段约定

合成示例见 `tests/test_scoped_review.py`，只用于离线测试。
- `roles`（可选）：`{"U1": "mcu", "U3": "dcdc", "ANT1": "antenna"}`，覆盖按位号/型号推断的器件角色。
- `G1_mechanical.fixed[]`：`{ref, what, edge: "left|right|top|bottom|inner", along_mm, tol_mm, side, reason}`（上下边从左量，左右边从下量）。
- `G1_mechanical.keepouts[]`：`{rect_frac: [fx0, fy0, fx1, fy1], reason}`（左下角原点比例）或 `{rect_mm: [x0, y0, x1, y1], reason}`。
- `G2_partition.blocks[]`：`{name, parts: [...], region, why}`（`region` 支持 `left/right/top/bottom/center/top-left/.../left-third` 或比例矩形；天线匹配件归入天线所在块即不误判占净空）。
- `G4_routing_plan`：先用 `design_gate.py priorities <brief> --board 板子 --write` 生成草稿并结合电路功能修正（如芯片内部稳压去耦归入电源档）；`method` 取 `手工 / 工具辅助 / 铺铜`；`length_groups` 由用户指定需等长的网络组（不要替几 MHz 的烧录口或低速 SPI 强加等长）。
- `G5_finish`：字段与规则对应丝印/位号/泪滴检查（`finish_lint.py`；旧版以 G5 为验收的文件加载时自动迁移至 `G6_acceptance`）。

---

## 4. 实板布局检查规则（`layout_lint.py`）

补充 EDA 原生 DRC 不检查的物理合理性（同时执行 [`17-routing-principles.md`](17-routing-principles.md) 的 `RTP-01…08` 就近检查）：

| 规则编号 | 级别 | 检查内容 |
|---|---|---|
| **LAY-01** | **P0** | 器件超出板框（连接器、板边天线允许伸出） |
| **LAY-02** | **P0** | 同面器件焊盘区域重叠 |
| **LAY-03** | **P0** / P1 | 固定件未贴指定板边（P0），或沿边位置超出 `tol_mm`（P1） |
| **LAY-04** | P1 | 功能块内器件落在该块声明的 `region` 之外 |
| **LAY-05** | P2 | 两个功能块的主器件包络交叠超过 30% |
| **LAY-06** | P1 | 天线未贴板边，或天线 3 mm 净空区内有其他功能块的器件 |
| **LAY-07** | P1 / P2 | 天线距电池/连接器 `< 5 mm`（P1），电感距天线 `< 8 mm`（P1），晶振距电感/天线 `< 4 mm`（P2） |
| **LAY-08** | **P0** | 器件落入 `keepouts` 禁布区 |
| **LAY-09** | P2 | 主器件（IC/接口/晶振/电感/天线/电池/按键）未分配进任何功能块 |
| **LAY-10** | P1 | `design-brief.json` 中填写的位号在实板上不存在 |
| **LAY-11** | P2 | IMU 距板边 `< 3 mm`，或距接口/按键/固定孔 `< 5 mm`（机械应力） |
| **LAY-12** | P2 | 怕热件靠近热源（DCDC/LDO/充电 IC）：温湿度 `< 8 mm`、IMU `< 5 mm`、晶振 `< 4 mm`、电池 `< 5 mm` |
| **LAY-13** | P1 | 磁力计距电感、电池或磁性器件 `< 10 mm` |
| **LAY-14** | P2 | 功率电感距 IMU、温湿度、麦克风、气压计 `< 4 mm` |
| **LAY-15** | P3 | 电源流向折返（稳压器距主控比上游充电芯片更远） |
