---
name: easyeda-pcb-layout
description: 用嘉立创桌面官方 CLI 采集 PCB 和写回已授权的摆位，保存重开并复验封装、禁布区和同面丝印。支持按网络分批规划、指定焊盘对的局部走线、批量重铺、原生 DRC、双层板 Gerber、钻孔和装配核对。
---

# 05 PCB Layout

从 `easyeda-pcb-preview` 接收原始 `board.json`、同轮 `preview/project.json` 和用户选中的摆位 JSON。用目标 PCB 的新鲜完整快照核对来源版本和写入范围，有变化时重新生成候选。需要补做预览时使用下文命令。现场读写使用本机嘉立创 EDA 专业版的官方 `LCEDA-Pro`。云工程按实际编辑分支绑定，只读核对时也需要明确目标。

## 通用设计与在线工程

按[PCB 设计规范](references/pcb-design.md)先核对原生外框、安装孔和连接器插拔位置，再安排电源回路和去耦。常规矩形板结合结构采用相切圆角，默认隐藏正反面位号丝印并保留装配信息。检查线宽、换宽、电感投影和地回流。默认人工逐网分批规划，自动布线需用户明确委托。

需要识别近邻器件时在 `preview.py` 命令加 `--auto-constraints`。先复核 `constraint-review.json` 的用途和归属，实际约束见 `constraints.json`。同网等距、脚号重复、已锁定或证据不足的器件不擅自改动。保留手工规则与原网表。换版重新生成。

在个人默认全在线工程中，用配套原理图技能的 `pcb-online` 对账、首次转入或导出制造文件。核实工程、Board、PCB、图页、账号、授权和最新保存版本。已有 PCB 不重复导入。版本分支或团队工程仍按其原生模式处理。

## 原理图转 PCB 前

查同版 BOM、网表、采购批量、费用范围和用户成本确认记录。确认前暂停转板、同步、试排、布局布线和铺铜。影响费用的变更先报告差额，未改成本的图面调整复核后沿用。只读核对已有 PCB、独立委托的 PCB 调整按原范围执行。写回和实际投板另核授权。

## 改版与图板一致性

按[改版、图板对账和铜皮核对](references/revision-checks.md)选择对应步骤。原理图交接使用当前 `.enet`，在下文 `preview.py` 和 `writeback.py plan / apply / verify` 命令中都加 `--netlist "$RUN/design.enet"`。预览会核对逐脚网络并把网表摘要绑定到候选。有历史网表时先比对变更。单独处理 PCB 时保留原入口，注明原理图核对范围。

沿用 04 生成候选的脚本目录。遇到入口缺少 `--netlist` 时先核对安装版本，修复后重新预览，保留原候选供对照。

## 方案核对与分批

先核对用户要解决的问题和本次终点。方向不够清楚时，按真实安装、插拔或使用情景展示最影响选择的取舍，并给出建议。只审图、查错或试排时不要求整板流程。

整板委托沿用原事项和同版决定。使用本地布线工具时，按[方案核对与分批](references/19-design-gate.md)把“全部”或“剩下的”落实为当前版具体网络。工具可集中核对同版方案，按优先级分批并逐批回读，无需逐网向用户索取名字或逐批索要确认。委托不替代真实约束、所选候选、现场写入授权或出厂验收。

用 `scripts/design_gate.py batches` 查看优先级和待补项，用 `scripts/route_lint.py gate` 核对本批线段与过孔。两者都不调用编辑器。检查用的 [plan.json](references/16-routing-constraints.md) 与预览器的焊盘对请求格式不同，不要把检查输出直接传给写回命令。板厂档案为随包快照，实际投板前核对最新工艺与报价。

## 从 PCB 打开可视化

1. 用 `LCEDA-Pro doctor` 和 `LCEDA-Pro session list` 找到目标会话，再在会话内核对运行模式、工程、PCB 和云分支。向已有板导入原理图变更时，先核对变更清单和原理图版本。布局 Skill 从一块已有封装、焊盘和板框的 PCB 接手。
2. 运行下面的命令。从客户工程取得的快照、HTML 和候选均留在该项目的私有运行目录。这里的命令从本 Skill 目录执行，输出目录使用新名称。
3. 从已确认的原理图和机械要求整理可选的 `constraints.json`。固定安装孔或连接器用 `locks`，外围件用相应位号和实际焊盘表示，例如 `"C1":{"parent":["U1","1"],"pad":"1","kind":"decoupling","maxDistanceMm":2}` 属于 `satellites`。距离由当前器件手册和项目要求确定。转换器验证该对焊盘的网络；同电源网上的不同电容仍需分别判断功能归属。完整样例见 [约束示例](examples/synthetic-constraints.json)。

```sh
python3 scripts/official_pcb.py snapshot --session "$SESSION_ID" --mode online \
  --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --branch-uuid "$BRANCH_UUID" --out "$RUN/board.json"
python3 scripts/preview.py --board "$RUN/board.json" --constraints "$RUN/constraints.json" --out "$RUN/preview"
```

公网个人工程使用默认可编辑分支时，可让 CLI 新建可见窗口并从官方默认入口打开已保存的 PCB。先保存并关闭该 PCB 在其它窗口中的标签，然后运行以下命令。程序只使用本次新建窗口的 PCB 标签。

```sh
python3 scripts/official_pcb.py snapshot --open-public-default --mode online \
  --project-name "$PROJECT_NAME" --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --out "$RUN/board.json"
```

公网默认入口采集成功后保留新窗口。将 `SESSION_ID` 设为该快照的 `capture.sessionId`，写回时省略 `--cloud-edit-proof`。写回和复验完成后，用官方 `LCEDA-Pro session close --session "$SESSION_ID" --destroy true` 清理本次 CLI 新建窗口。采集失败时，只有重新核对为同一个渲染器才自动关闭。

在授权的本地 `.eprj3` 副本上，把云分支和会话参数换成 `--open-local --project-path "$PROJECT_FILE" --mode half_offline`，并填入本地副本的工程 UUID。官方 CLI 不切换客户端全局模式。

没有约束文件时省略 `--constraints`。打开 `preview/layout.html`。2D、3D 和翻板共用一份摆位，飞线和拥挤提示随移动更新。示意 3D 本体的高度不足以判断外壳干涉。历史快照有时缺少铜形状，可预览的范围及影响写回的问题见模型的 `easyeda.writebackBlockers`。2D 图层菜单里的「丝印文字边界」显示当前面的可见位号、属性和手工文字。拖动和旋转会更新文字框，重叠时显示冲突双方。点问题可翻到对应板面并定位。隐藏属性不占丝印空间，顶底面分别检查。封装轮廓、极性图形和 Logo 在制造审阅页叠看相应丝印层。

试排结束，通过页面「导出」保存布局候选 JSON。自带五器件示例可直接用 `examples/synthetic-board.json` 和配套约束生成页面。

供电去程、地回流、近场 EMI 和温升可用本 Skill 的 `scripts/epro_to_verifier.py` 估算。运行 `python3 scripts/epro_to_verifier.py --help` 查看输入，并参照 [合成工况](examples/synthetic-verify.json) 核对同版 PCB 的电源、负载、干扰源和功耗。

### 查看立创原生 3D 装配

需要看连接器和器件的实际模型时，从同一已保存、重开的 PCB 导出官方 OBJ，然后在生成预览时加上 `--native-3d`。两个输出目录都用新名称。

```sh
python3 scripts/official_pcb.py assembly --board "$RUN/board.json" --out "$RUN/models"
python3 scripts/preview.py --board "$RUN/board.json" --constraints "$RUN/constraints.json" --native-3d "$RUN/models" --out "$RUN/preview-3d"
```

程序核对导出文件哈希、同版器件与焊盘以及板框。原生装配显示已保存的姿态；试移器件后，页面切回可编辑的示意模型。重新写回并保存后，可以再次导出该版的原生装配。

### 在布局页试走局部网络

默认逐段规划端点、层、线宽、过孔和回流路径。只有用户明确要求自动求解时才使用本节求解器。在已确定的布局上指定两端焊盘、网络、层和线宽。下面是一条顶层候选的需求格式。实际位号、焊盘号、线宽与网络专用规则从当前板读取，搜索步长和绕行范围以 mil 为单位。

    [{"schemaVersion":1,"units":"mil","net":"CC1","from":"J1.A5","to":"R1.1","layer":1,"widthMil":10,"stepMil":5,"maxDetourMil":80,"maxStates":100000}]

把一条或多条需求保存为 JSON 数组。在预览命令后加上 `--routes "$RUN/requests.json"`。程序用同一份原生 PCB 快照逐对调用本地 `pcb route solve` 与 `pcb route check`，再根据板级 Track↔Track 规则复核同层异网候选之间的铜边净距。打开 2D 页勾选网络或点击「放大候选走线」。移动任何器件后，页面会隐藏旧路径，恢复原摆位时可重新查看。

预览旁的 `routes/review.json` 包含逐网结果和最小净距，各条路径附原始需求、求解、复验报告与 SVG。净距冲突或几何缺测时保留报告，命令返回非零。此处核对指定焊盘对的单层、零过孔候选。写入实铜时还须核对适用的网络专用规则，保存重开后核对实际铜的连通路径、网络和两端焊盘，并运行官方原生 DRC。

### 查看板上实际走线和原生 DRC

在同一客户端保存重开 PCB 后，按前文的 `official_pcb.py snapshot` 命令采集当前板。生成预览时，2D 页会按层、网络、线宽画出该快照中的顶底层直线，可按网络放大。圆弧、过孔和覆铜的几何仍需在立创中查看。

若要把原生检查项定位到图上，让目标 PCB 处于客户端前台，执行下面两步。采集程序固定工程、文档和窗口，分别在 DRC 前后回读完整 PCB，与输入快照对照。它保存两份回读与原始报告的摘要；输出的“采集完成”表示报告可重放，DRC 结果另列为通过或未通过。

```sh
python3 scripts/capture_drc.py --board "$RUN/board.json" --out "$RUN/drc-run"
python3 scripts/preview.py --board "$RUN/board.json" --drc-run "$RUN/drc-run" --out "$RUN/inspection"
```

在「立创原生 DRC」按网络筛选并选择检查项。页面按图元 ID 和原生 mil 坐标定位焊盘，底面焊盘自动翻板，通孔可在两面查看。板级网表错误保留原始提示。试移器件时收起快照标记，撤销后恢复。交付打样前仍需复核整板 DRC 和实际制造文件。

### 同版几何和标记检查

先按原生封装核对连接器方向、最大实体、装配和插拔空间，再布线。试排、写回和保存重开后按任务选用[离线复核工具](references/pcb-quality.md)。用实际的同版快照重放走线，检查 `sourceStatus` 和 `reviewNeeded`，即使评分为 100 也要处理来源冲突。先比对原生快照和走线数据的版本，核对每网线宽计划、局部换宽、电感下方走线、同面封装间隙及需要保留的标记。特殊外框和允许显示位号的板按实际约束复核。把未检查、需复核和已验证的结果分开交付。

### 打样前核对制造文件

在本机专业版打开已明确的目标 PCB。用前文 `official_pcb.py snapshot` 采集已保存重开的当前版。双层板可从本 Skill 目录运行下列命令。首次运行用 uv 在独立的 Python 3.12 环境准备 Gerbonara，已有兼容环境可直接运行脚本。裸板只需第一条命令，核对装配坐标时在第一条末尾加 `--placement`。程序在已绑定会话内核对实际运行模式与文档。采购、打样和贴装申请从用户的独立放行节点进入。

```sh
uv run --no-project --python 3.12 --with-requirements requirements-fab.txt python scripts/fab_preflight.py capture --board "$RUN/board.json" --out "$RUN/fab"
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt python scripts/fab_preflight.py verify --run "$RUN/fab" --board "$RUN/board.json"
```

打开 `fab/review.html`，可断网查看顶底铜、阻焊开窗、焊膏、丝印、板框和钻孔。勾选图层可叠看，滚轮缩放，拖动平移，「全板」复位。两面默认从顶面观察。选择底面并勾选「镜像底面」可从板底观察。按网络选 DRC 检查项会放大已匹配的焊盘，通孔可在两面查看。Gerber 核对受阻时，页面列出原因并暂停定位。无坐标的板级检查项保留原文。

已有采集可在上面 `verify` 命令末尾加 `--review-out "$RUN/review.html"`，指定一个新文件即可在本机重建。原始 ZIP、CSV、回执、快照、顶底铜 SVG 和 `preflight.json` 保存在采集目录。返回码 0 表示所选检查通过，2 表示检查发现阻断项，1 表示采集、证据核验或输出失败。修板后用新目录重新采集。

在同一个 Gerbonara 环境生成布局页时，可给 `preview.py` 加 `--fab-run "$RUN/fab"`。布局页的「查看已保存版顶底丝印」打开对应制造图。试排后保存、重开并重新采集，才能检查新摆位的制造图。

在制造审阅页的「丝印文字与图形」选位号或手工文字，页面会翻到对应板面并放大。青色为文字，红色为文字与其他图形的共同墨迹。检查使用立创导出的文字与图形分段，按同面的原生文字框关联实际笔画。圆形光圈直线和圆点按实际线宽核对；曲线、填充图或其他光圈与笔画边界相遇时，打开局部确认。缺少分段、存在清除曝光、文字归属不唯一或缺少笔画时，报告给出复核原因。结论见 `silkGraphics`；重叠、待复核及缺测均计入打样预检。图形之间的重叠和最终印刷可读性仍需查看原始丝印层。

原生 DRC 超时时，查看 `drc/native-error.json` 和保存的 CLI 回执。用 `LCEDA-Pro session list` 重新识别同一工程、分支和 PCB，再用新快照采集。

- **裸板**核对顶底铜、双面阻焊、可见丝印、板框直线及圆弧、钻孔位置、刀径、金属化和槽孔方向。圆形挖槽按原生封装源及焊盘坐标关联。顶底铜逐层核对焊盘中心，直线走线逐段对位置和线宽。多层叠层、复杂内铣和特殊工艺须另核验。
- **装配**核对 CSV 全部位号、封装原点、板面和旋转，保留贴装中心与原点有偏移的位号，以及文件标为非 SMD 的器件。实际贴装清单需结合 BOM、装配变体和贴片厂方向约定确认。
- **工艺交接**同时交付板版本、原生 DRC 和文件检查结论。板厚、铜厚、表面处理、特殊公差及工厂 DFM 随具体订单确认。官方层名和命名见[嘉立创 EDA 制造文件说明](https://prodocs.lceda.cn/cn/pcb/export-pcb-fabrication-file-gerber/index.html)。
- **非默认装配变体**用 `official_pcb.py variant-capture` 固定同一原生 Board、图页、变体 ID 和设计版本，之后用 `assembly_review.py --official-variant-run` 逐位号对账。原生基础 BOM 和完整贴片坐标含空贴位号时，保留原件和摘要，有独立变体状态才生成标为本地筛选的副本。[装配变体与复验命令](../../docs/official-cli-verification.md#装配变体)

### 将选中的局部走线写入客户端

从 `routes/review.json` 确认本批网络、焊盘、线宽、顶底层和线段数，记录候选文件 SHA-256。使用同一目标的新鲜完整快照检查 `rules.netRules`、选中网络和原生 DRC 基线。针对已选候选，将 `pointsMil` 中的相邻两点作为一段。采集绑定已授权本地副本，保存后用新会话对账。若 CLI 未在 PATH，设置 `LCEDA_PRO_BIN`。

```sh
python3 scripts/online_copper.py --board "$RUN/board.json" --evidence-dir "$RUN/segment" \
  track --net "$NET" --layer "$LAYER" --width "$WIDTH" --x1 "$X1" --y1 "$Y1" --x2 "$X2" --y2 "$Y2"
```

一批点名网络可以用 `apply --review "$RUN/routes/review.json" --review-sha256 "$REVIEW_SHA"` 逐段写入。每次写入检查原生回执，保存后重新加载并回读。本地副本用新会话，云 PCB 在原会话只重开目标标签。`result.primitiveIds` 按写入顺序记录。中断时先按已记录的 ID、几何、网络和实际板状态核实已完成段。如需撤回，指定当前快照及确认要恢复的 ID，用同一入口的 `track-delete --ids "$IDS"` 移除对应线段。

已选铺铜边框可用同一入口的 `rebuild-pours --ids "$POUR_IDS"` 按逗号分隔的原生父 ID 批量重铺，并核对保存后的物化填充与 DRC。额外布线、丝印和装配几何可用 `official_pcb.py local-dfm --board "$RUN/board.json" --out "$RUN/local-dfm.json"` 检查。官方 DFM 的实际可用性和本地工程报告分别留证。[工程检查的覆盖与复跑](../../docs/official-cli-verification.md#额外-pcb-工程检查)

保存并重开同一 PCB 后，用下列命令核对铜线的端点、归属、层、线宽及其余图元。同时从新鲜原生铜快照核对目标焊盘路径，对比前后官方 DRC。报告中分别列明目标网的结果和整板剩余项。

    python3 scripts/verify_route_copper.py --board "$PREVIEW/routes/board.json" --review "$PREVIEW/routes/review.json" --review-sha256 "$REVIEW_SHA" --line-ids "$RUN/line-ids.json" --observed "$RUN/after-reload.json"

## 写回选中的摆位

用选定的候选、同一份源快照和 `preview/project.json` 生成差异，向用户说明要移动的位号、坐标和旋转。已有授权覆盖这批移动时直接执行。命令输出的 `candidateSha256` 识别本次选中的原始文件。

```sh
python3 scripts/writeback.py plan --board "$RUN/board.json" --project "$RUN/preview/project.json" --candidate "$RUN/selected.json"
python3 scripts/writeback.py apply --board "$RUN/board.json" --project "$RUN/preview/project.json" --candidate "$RUN/selected.json" --selected-sha256 "$CANDIDATE_SHA" --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --window "$SESSION_ID" --evidence-dir "$RUN/apply"
```

- 保留原顶底面，允许在来源角度基础上按 90° 旋转。按位号、封装原点及旋转后的真实焊盘对照，偏心连接器尤其要检查插口朝向。
- 写回前检查候选和逐件移动的中间位置。移动器件须避开同面封装、影响两面的通孔件、固定孔及相应板面的禁布区。移动涉及的可见丝印文字包围框须互不重叠。丝印清单或关联文字缺测时重新采集；历史快照仍可打开预览。原板其他位置的既有冲突可在问题列表查看。
- 每次操作前核对本机专业版会话、模式和目标标签。已授权本地副本保存后用新会话回读。公网个人默认入口写回用其快照和 `capture.sessionId`，省略 `--cloud-edit-proof`。按分支 UUID 绑定显式版本时，用 `--cloud-edit-proof "$PROOF_FILE"` 提供官方版本管理器的可编辑及已保存见证。云 PCB 保存后只重开原会话的目标标签。每步回读及重开后用原生丝印文字框复验，`silkText` 列出可测数量、未测项和现有重叠。整板丝印文字框通过时显示 `silkText.status=clear`。交付整板布局时，在顶底丝印制造层复核封装线条、极性标记和 Logo。[官方版本管理与限制](../../docs/official-cli-verification.md#官方版本管理与访问边界)
- 遇到已有铜的同名网络，先检查原位置、目标位置及两者之间的影响区。仅限完整的本地双层直线板，规则明确、普通贴片焊盘且能证明全部铜远离时，计划才会列出 `disjointTrackNets`。这种移动还需在移动前、保存前、重开后三次取得完整且无违规的原生 DRC。云板、已连接铜、过孔、铺铜、复杂焊盘或证据不足沿用保护拦截。只在既有授权允许时重布，缺少授权则说明受影响网络和建议。预览和候选导出可独立使用。
- 写回逐步回读。中途失败时读取该次日志和新鲜快照，核查已完成的动作，再生成剩余方案。现场完成须有保存、真实重开和逐焊盘回读证据。要恢复上一次摆位，保留原快照，从当前状态生成反向候选并走同一核验流程。
- 对外报告区分浏览器试摆、客户端持久化、原生 DRC 和生产文件验收。需要继续布线或打样时，沿用本次已保存的板版本，交给对应流程。

界面改编自 [donghuixin 的布局规划器](https://github.com/donghuixin/low-power-iot-hardware-design/tree/4fff957e5804de1078efa64dd1fb8edc8e7f66cc/assets/layout-planner)。生成的 HTML 内嵌上游和 Three.js 的许可。
交互摆位、保存重开及局部布线的实际验收范围见[样板验证记录](references/validation.md)。
