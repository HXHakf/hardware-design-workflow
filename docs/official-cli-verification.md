# 嘉立创官方 CLI 迁移复验

## 事项 72 复盘与复用检查

现场使用桌面 `4.1.126.e878aa07`。原生实现 `47d7f29` 的独立离线复验为原理图 327 项、图面 79 项、PCB 90 项，共 496 项通过。交付锚点 `12322bd` 另修了 PCB Skill 的两处 shell 续行。

### 迁移前核对常用现场入口

本次到收尾才实测常用全在线路径，重复探查了相同的窗口能力，后期独立复验仍发现窗口清理和云见证说明的问题。下次在开始替换前留一份前置回执，记录适用的桌面及 CLI 版本、目标权限、安装版 `--help` 和实际探测到的能力。用 `mode query` 核对客户端全局模式，用 `session list` 和窗口内的 `SYS_Environment` 核对实际作业会话，再单独回读目标 PCB 标签的 `ready`、所在分屏和源板摘要。把同版本、同入口的回执交给后续复验。

对一个已授权的常用合成样板，先走完正式入口的采集、一次小位移、保存、只重开目标标签、回读和反向恢复，留存原始回执与首尾对账。事项 72 的空 PCB 保存返回 `true`，摘要相同。离线模拟另留通过及拒绝条件。公网个人默认分支的真实位移沿 X 轴 200→210→200 mil，两次重开均回读坐标和焊盘，铜与板框对账一致，首尾板身摘要相等。

原生操作走官方 CLI。确需界面且在任务授权范围内时只用 Ego Lite，按当次探测确认能否操作所需界面。事项 72 的 Ego Lite 2.2.1 仅支持浏览器，安装版 CLI 在 `ONLINE` 下无法切换运行模式。遇到这类能力缺口就记录实际阻断，现场步骤按该用例的授权和验收范围安排。

### 已知返工及回归入口

| 现象 | 已知证据与预防 | 复验入口 |
| --- | --- | --- |
| 工程打开成功，PCB 仍未加载 | 官方项目打开和返回标签 ID 后，独立回读仍曾得到 `notLoaded`。公网个人默认入口先在旧测试窗保存并独立回读，再只关闭同一 PCB 标签。用本人专用的 CLI 注册可见窗口，从官方工程入口打开，将该窗口自己读得的分屏传给 PCB 打开调用，并回读同一会话内的 `ready`。关旧标签和显式传分屏是同轮控制的两个变量，单独作用尚未验证。 | `test_official_session.py` 的公网绑定回归及上面的现场闭环。 |
| 两种云路径的见证参数曾混用 | 公网个人默认入口用新开窗口的官方默认路由、本人归属、目标标签和 `capture.sessionId` 绑定。现场锚点有工程 `id`，无显式 `version`，协作字段缺失，写回省略 `--cloud-edit-proof`。显式版本核对 `id`、`version`、标签、原生 `FREE` 以及 `--cloud-edit-proof` 的官方版本管理器见证。显式分支正向写回仍待现场。 | `test_official_session.py` 的两种绑定、分支、协作及单标签重开回归，见[版本管理与访问边界](#官方版本管理与访问边界)。 |
| 临时会话失败后可能留窗 | 从首次 `open` 回执开始跟踪归属。失败时仅在重查确认同一 session 与 render ID、CLI 来源、可见且空路径时关闭本次窗口。身份变化、ID 复用或重查失败时保留窗口，原异常及清理诊断留证。采集成功保留该窗口作写回。 | `test_public_snapshot_lifecycle.py` 的首次清单、采集、身份变化与成功保留回归。 |
| 队列把用户字面文本当成图元引用 | 含 `${literal}` 的合法源场景和材料属性曾被拒绝。只解析声明的引用槽，沿正常 `sch apply` 入口保留冻结源和用户属性。 | `test_upstream_cli.py` 中 `test_official_revision_entry_preserves_the_literal_source_scene`。 |
| 独立铺铜误阻断非同网摆位 | 物化填充通过 `pourPrimitiveId` 唯一找回父铺铜及网络。父项缺失、冲突及会被移动影响的铺铜继续按保护条件检查。重铺按已点名父 ID 实测，保存重开后核对物化填充与 DRC。 | `test_pcb_layout_writeback.py` 中 `test_materialized_copper_resolves_only_its_exact_native_parent`，以及 [PCB 重铺入口](#pcb-复跑)。 |
| 单独安装 PCB Skill 缺官方适配器 | 开发树可借到同仓依赖，独立安装曾缺 `official_eda`。安装到新目录后清除用户 Python 搜索路径，复验官方 PCB、摆位及铜操作入口。 | `test_standalone_pcb.py` 和[独立安装复跑](#同一提交回归)。 |
| 两个 Markdown 命令粘贴后断开 | 行尾两个反斜杠把 `--project-uuid` 和 `track` 变成独立命令。直接从 `SKILL.md` 读取显式快照、单段走线和公网默认快照的代码块，用 shell 和参数替身核对完整参数。 | `test_skill_shell_examples.py`，随 PCB unittest 执行。 |

R19 保留原始、仅移 EPD 的对照和仅移 BAT 的修正版。实际 GTO 的 BAT 笔画交叠为 9、9、0 对，修正版仅平移 BAT 的 23 个笔画，其余 7 个 Gerber 层、3 份钻孔程序和原生贴片坐标均对账。继续保留原生 DRC 正常样和独立的 11 项已知违规样。用[批次 1 的原生烟测](#批次-1-实测)、`fab_preflight.py verify` 和 `test_pcb_fabrication.py` 复验实际制造输出及阻断判定。

按主人收窄的范围记录实测。默认 BOM/CPL 已对账。具名 BOM 的 CLI 请求曾超时，另有专用副本移除重复 DNP 分组挂接后的官方界面导出和已保存状态派生证据。公开构建的原生 DFM 返回 `NOT_PRIVATE`，本地工程 DFM 单列。替代料、嵌套复用和回收站还原保留已有证据及缺口。[装配变体](#装配变体) · [额外 PCB 工程检查](#额外-pcb-工程检查)

## 批次 1 实测

桌面 `4.1.126.e878aa07` 的半离线隐藏会话已用本地 R19 归档副本复验。正向和违规样板分别导入到不同的本地文件夹工程。原始归档 SHA-256 在运行前后相同。

| 检查 | 本地副本实测 |
| --- | --- |
| 打开、准备、身份 | 官方会话列表确认路径和会话，窗口内核对半离线模式、工程 UUID、PCB UUID 和标签页。就绪探测在新窗口启动时可短暂返回 false，轮询只覆盖读取和就绪 |
| 写入与持久化 | 顶面一处独立丝印向板内移动 10 mil，即 0.254 mm。原生保存返回 true，落盘队列通过，PCB 文件摘要变化。关闭隐藏窗口，新会话回读文字身份、坐标和其他同层文字 |
| DRC | 修改前后 `checkDetailed` 分别为 0 和 0，失败规则数均为 0。独立违规副本报告 11 项并包含新图元 ID |
| 制造语义 | GTO 有 26 个笔画对象按指定向量平移，其他文字和图形一致。其余 7 个 Gerber 层和 3 份钻孔程序的 493 个钻孔图元对照一致 |
| API 差异 | 当前客户端在隐藏会话能检查本地文件存在，但 `readFileFromFileSystem` 对所测路径返回 undefined。复验脚本用 CLI 的 stdin 分块在自建渲染器构造标准 File，再调用官方导入。文件导出采用官方文件系统 API，回读实际字节 |

### 复跑

`R19_ARCHIVE` 指向获准使用的 R19 本地归档。为每次复跑指定新的私有输出目录。只在客户端已处于半离线模式时执行下面的命令。

```sh
cd 05-pcb-layout/easyeda-pcb-layout
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt \
  python scripts/official_smoke.py --archive "$R19_ARCHIVE" \
  --archive-sha256 d48a5d959f4394ea7de0bcdf0423409882ed740498b935d03d7f3f9b6e9ef305 \
  --out "$PRIVATE_RUN" --mode half_offline --layer 3 --text EPD --dx 10 --negative-at -1700 900
```

检查输出目录的 `summary.json`、原生回执、DRC 明细和原始前后 Gerber。负样板只用于验证 DRC 门禁。实际制造还需按板的工艺和装配范围预检。

本机 CLI 以 `--help` 和 `doc api --class-name ... --method-name ...` 为接口准据。参考 [官方 CLI 用户指南](https://prodocs.easyeda.com/en/api/guide/cli.html)。

## PCB 阶段入口

| 功能 | 官方入口 | 证据 |
| --- | --- | --- |
| PCB 快照、布局 HTML | `official_pcb.py snapshot` 绑定 `DMT_Project`、`DMT_SelectControl` 和原生图元、焊盘、规则及铜清单。继续使用 `preview.py` | R19 副本回读 131 个器件、403 个焊盘、568 条丝印对象及 2 个铺铜边框、填充结果，生成 2D/3D 布局页 |
| 摆位和逐段布线 | `writeback.py apply` 与 `online_copper.py apply` 调用 `PCB_PrimitiveComponent.modify` 与 `PCB_PrimitiveLine.create`，保存、重开后核对 | 合成副本一件平移 100 mil，逐核 2 件和 4 焊盘，丝印文字清单通过。在另一本地副本经离线 solve/check 后写入指定两焊盘间 490.6 mil 单段顶层线。重开路径连通，原生 DRC 从 2 项降到 0 |
| 双层板制造 | `fab_preflight.py capture`、`verify`，官方 Gerber、贴装坐标和完整 DRC | 合成双层板完整预检通过，贴装顶面 2 件、底面 1 件。R19 原生 DRC 0，14 段板框含 6 段弧、1245 条直线铜线、焊盘中心和 258 个实际钻孔对账通过。两处 0.6 mm NPTH 对应封装圆形挖槽。顶面 13 个被复核的文字对象中，`BAT` 有一处图形交叠，打样预检因此阻断 |
| 默认装配坐标 | `getPickAndPlaceFile('placement','csv','mm')` | 文件为 UTF-16LE BOM + TAB，131 个位号的面、角度、Ref 均与快照吻合。P1 的 Mid X 相对 Ref X 偏移 −0.05 mm |
| 原生模型、IPC-D-356A、DFM | `official_pcb.py assembly`、`export` 和 `dfm` | R19 官方 OBJ/MTL 的整板装配可在 3D 布局页打开，STEP 和 IPC-D-356A 文件已导出。内置 DFM 返回 `available:false`、`NOT_PRIVATE`。公式尺寸及制造几何仍按本地报告留证 |

PCB 规则和坐标摘要带有本地来源标识。原生文件和回执原样保存。官方源文本在导出和新会话中可能重排，比较按同一目标的标准化观测、导出回执及原始文件摘要进行。出现写入失败、超时或比对失败时，用新的只读快照定位当前持久化状态。

### PCB 复跑

以下命令从 `05-pcb-layout/easyeda-pcb-layout` 执行。使用已保存且关闭的授权本地副本及其真实工程和 PCB UUID，输出目录名需新建。

```sh
python3 scripts/official_pcb.py --evidence "$RUN/snapshot-receipts" snapshot \
  --open-local --project-path "$PROJECT_FILE" --mode half_offline \
  --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --out "$RUN/board.json"
python3 scripts/official_pcb.py assembly --board "$RUN/board.json" --out "$RUN/models"
python3 scripts/preview.py --board "$RUN/board.json" --native-3d "$RUN/models" --out "$RUN/preview"
python3 scripts/capture_drc.py --board "$RUN/board.json" --out "$RUN/drc"
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt \
  python scripts/fab_preflight.py capture --board "$RUN/board.json" --placement --out "$RUN/fab"
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt \
  python scripts/fab_preflight.py verify --board "$RUN/board.json" --run "$RUN/fab"
python3 scripts/official_pcb.py export --board "$RUN/board.json" --kind ipc --out "$RUN/board.ipc"
python3 scripts/official_pcb.py dfm --board "$RUN/board.json" --out "$RUN/dfm.json"
```

使用已选结果实测摆位时，把源 `board.json`、`preview/project.json`、候选和原文 SHA-256 传给 `writeback.py plan` 和 `apply`，参数见 [PCB Layout](../05-pcb-layout/easyeda-pcb-layout/SKILL.md#写回选中的摆位)。布线从同一已保存的板和明确的两端焊盘生成 `preview.py --routes ...`。用 `routes/board.json`、`routes/review.json` 及后者的原文 SHA-256 运行 `online_copper.py ... apply`。留存独立 `*-check.json`、前后原生 DRC、线段 ID、持久化摘要与 `after-reload.json`。

本地布线实测覆盖受控单层、零过孔路线。真实 IMU 的逐段网络、约束、返回路径和 DFM 仍按具体板版独立复核。对已点名的原生铜边框执行 `online_copper.py --board "$RUN/board.json" --evidence-dir "$RUN/rebuild" rebuild-pours --ids "$POUR_IDS"`，其中 `POUR_IDS` 为逗号分隔的原生父铺铜 ID。程序核对父边框、实际物化填充、其他图元、重开结果及 DRC。安装版文档记录纯 API 创建区域后重铺可能报内核错误。若某个区域失败，先读取回执与当前状态。需要从「工具 → 铺铜管理器」处理时，按[现场入口检查](#迁移前核对常用现场入口)核对界面能力，操作后保存并重新采集。[铺铜管理器](https://prodocs.lceda.cn/cn/pcb/tools-copper-manager/index.html)

### 额外 PCB 工程检查

`dfm` 保留原生可用性回执。公开客户端 4.1.126 实测返回 `available:false`、`reason:NOT_PRIVATE`，退出码为 2。 `local-dfm` 从官方同版 PCB 快照执行独立工程检查。它有自己的来源、覆盖状态和退出码，和官方 `checkDfm` 分开出报告。默认在同一窗口对照检查前后的快照，录制后可加 `--offline` 离线复验。[官方 DFM API](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_dfm.checkdfm.html)

```sh
python3 scripts/official_pcb.py --evidence "$RUN/local-dfm-receipts" local-dfm \
  --board "$RUN/board.json" --out "$RUN/local-dfm.json" \
  --routing-pack-out "$RUN/route-input.json" --fab-input-out "$RUN/fab-input.json"
python3 scripts/official_pcb.py local-dfm --offline \
  --board "$RUN/board.json" --out "$RUN/local-dfm-replay.json"
```

| 旧独立检查 | 同版官方输入与现有复核 |
| --- | --- |
| 孤立端、锐角、非 45°、重复、3W 串扰、浮岛、两端线宽 | `local-dfm` 使用原生线、焊盘与过孔，圆弧参与端点连接。指定差分对可用本地 `diffPairs`。曲线、复杂焊盘、实铺连通标为需复核，由原生 DRC、`route_review.py` 及 `verify_route_copper.py` 衔接 |
| 线压异网焊盘、铜距、孔到铜、铜到板边 | `local-dfm` 使用直线、可解析焊盘形状和原生投影间距做筛查，异形、盲孔跨层、开槽和临界曲线需要原生 DRC 或 CAM。制造预检单独验证 Gerber 线宽/层、钻孔、轮廓及配准 |
| 重叠、单层过孔、同网 via-in-pad、无网络过孔 | `local-dfm` 从官方过孔和放置后焊盘读取；填孔和阻焊工艺仍以项目工艺资料为准 |
| 空网铺铜、供电未铺、跨内电层、供电线宽 | 原生边框归属与物化填充联合判断。跨层提示保留为工程复核项，未确认内电层网络时标为缺测。接地 0.5 mm 建议标为本地，其他使用可读取的 PCB 规则 |
| 丝印方向、文字压焊盘、越界 | 新检查只判断可见对象。文字框与焊盘框交叠为候选。实际印刷笔画和封装图形交叠见 `fab_preflight.py verify` 的原始 Gerber 几何 |
| 去耦距离与 Mark 点 | 最近同电源 IC 焊盘 100 mil 的几何筛查；SMT 规模板检查三枚不共线标记 |
| 天线禁铜、功能分区、连接器护套、插拔通道与方向 | 支持带板版的显式 `--policy`。以 `antennaRectsMil` 提供原厂包络及规则编号，`zonesMil` 提供分区，`connectors` 提供实际护套、通道和方向；未知硬件尺寸报告缺测，覆盖采用可验证的闭合轮廓。板壳复核仍使用布局的锁定、禁布区和 3D |

`--policy` 的几何使用官方板坐标 mil。 `zonesMil` 以位号映射 `[minX,minY,maxX,maxY]`。 `antennaRectsMil` 同样按位号提供 `rect` 与官方区域 `rules`。 `connectors` 的 `role` 为 `internal` 或 `external`，分别需要 `edgeMarginMil` 或 `plugWidthMil`、`clearanceMil`、`corridorMil`、`openingVector`。对于组装器件和板壳要使用确认的尺寸，官方 Gerber 和钻孔对账仍通过锁定的 Gerbonara 运行。

两个可选导出都带同版快照摘要。给已有纯本地 `route_lint.py lint` 传 `route-input.json`，可以继续检查净类、绕行、过孔预算、短折线、电源铜带以及明确约束的长度与成组规则。只读复用已有 `fab_rules.check(design, profile, layers, copper)` 时，将 `fab-input.json` 解析为 `design`，传入项目选定且可核验的工艺档案和铜重。它可继续对实际最小线宽、过孔外径/孔径及焊环、已测钻孔和设计规则工艺档位进行比较。未观测的阻焊桥、半孔工艺、公差、网络类工艺定价及完整孔位关系须另附对应工艺参数或制造层证据。纯本地工具不访问 EDA，会话读写和导出仍用官方入口。

### R19 丝印对照

原始副本及移动 EPD 文字的副本均在同版 GTO 中发现 `BAT` 的 9 对文字笔画与图形实际相交，两份预检均阻断。单独从原归档导入副本，运行 `official_smoke.py` 的 `--layer 3 --text BAT --dy=-10`，保存并关闭重开后原生 DRC 仍为零。对账识别 23 个 GTO 笔画向内平移 0.254 mm，其他 7 层和 3 份钻孔程序的 493 个图元一致。三份版次的完整原生贴片文件 SHA-256 相同，全部 131 位号的板面、角度和 Ref 通过。修正副本制造预检从阻断变为通过。

## 需求、选型与原理图

阶段 01 沿用功能、硬约束、选定状态和验收指标。阶段 02 继续依据商城与原厂资料核对供货和型号。现有 EDA 库身份查询转到 `eso native-library`。以 `LIB_Device.getByLcscIds` 取得原编号的全部候选，再以 `LIB_Device.get` 固定明确设备与库 UUID，获取关联符号和封装。C25804 实测返回一个匹配，已核对器件、符号与封装。

```sh
eso --mode half_offline --project-path "$PROJECT_FILE" --evidence "$RUN/sch-receipts" \
  native-library --target "$TARGET" --lcsc-id C25804 --out "$RUN/lookup.json"
eso --mode half_offline --project-path "$PROJECT_FILE" \
  doctor --live --target "$TARGET" --out "$RUN/readiness.json"
eso --mode half_offline --project-path "$PROJECT_FILE" \
  native-read --target "$TARGET" --out "$RUN/schematic.json"
eso --mode half_offline --project-path "$PROJECT_FILE" \
  native-export --target "$TARGET" --kind netlist --out "$RUN/design.enet"
```

`TARGET` JSON 含 `project_uuid`、`project_name`、`document_uuid`。本次现场验证使用独立 `ESO-TEST-*` 工程。另有[按文件和图页精确授权的本地入口](../03-schematic/easyeda-schematic-orchestrator/references/design-contract.md#本地页授权)，该入口目前仅完成离线验证。对照编辑器 `SCH_PrimitiveComponent` 物理脚和官方 `.enet` 的同位号、实例 Unique ID 及完整 pin map。工件附带不同的原始库 UUID 与嵌入副本 UUID，来自官方 `.epro2` 的关联元数据及活动原理图，分别保留。官方 DRC、原生 SVG 与本地电气、图面、主路径和文字审计各有独立回执。

使用另一个含空白原理图的已授权测试副本，从仓库根目录运行：

```sh
EASYEDA_BIN="$OFFLINE_PLANNER" python3 \
  03-schematic/easyeda-schematic-orchestrator/scripts/official_schematic_smoke.py \
  --mode half_offline --project-path "$PROJECT_FILE" --target "$TARGET" --out "$RUN/schematic-smoke"
```

保存 `offline-compatibility/report.json`、队列 JSONL、`readback.json`、`expected.json`、`checks.json` 及导出原件。合成电路用两个实际系统库电阻，逐脚核对 2 个接线脚和 2 个 NC，保存重开后检查器件、关联符号/封装、网络端口、导线、图框、图签与原生 DRC。同版 SVG、网表、BOM 和原理图归档已导出，另有 PNG 与 PDF 原生文件实测。原先 `stage → collect → prepare → execute --verify → deliver` 的数据、治具与独立审阅流程沿用。

另一份合成工程用 `DMT_Schematic.createSchematicPage` 建立同一原理图的三个图页，保存重开后逐页回读 4 个电阻的 8 个物理脚，4 个脚跨页使用同名端口网络，4 个脚为 NC。三次 `getNetlist` 和官方 ENET 文件的器件表逐项相同。现场大结果曾在 CLI 文本边界损坏一个中文料名，传输现在在编辑器侧转义非 ASCII 字符并保存原始 CLI 回执。

当前安装版的 `createCbbSymbol` 和 `placeCbbSchematicPage` 为 BETA，均要求已有的复用模块和库标识。本机半离线公用系统库的 `LIB_Cbb.search` 返回空清单，从文件新增复用模块的 ALPHA 接口在安装版帮助中没有可核对的签名。自建嵌套样板可用官方界面「放置 → 复用模块」，展开子图核对端口和模块符号，再在主图重新导出网表。多页合成回归覆盖平级图页和跨页网络，真实嵌套模块仍待复验。[多图页](https://prodocs.lceda.cn/cn/schematic/file-new-schematic-page/index.html) [复用模块](https://prodocs.lceda.cn/cn/schematic/place-reuse-block/) [复用模块系统库 API](https://prodocs.lceda.cn/cn/api/reference/pro-api.lib_cbb.html)

## 装配变体

在原理图「工具 → 装配变量」核对分组、变体、DNP 和替代器件。把分组选入目标变体，再核对该变体自己的装配列。4.1.126 合成样板中，加入已标为不装配的分组后，变体汇总行仍显示装配。在目标变体右键该行选择「设为不装配」，然后在「视图 → 装配变量视图模式」切到该变体，确认被选器件的「加入 BOM」为否。此版实测把直接状态与分组状态分别写入项目归档。校验器遇到只有分组覆盖、状态冲突、未支持的继承关系或无法唯一绑定的位号时会阻断。[装配变量](https://prodocs.lceda.cn/cn/schematic/tool-assembly-variants/) [官方工程文件格式](https://prodocs.lceda.cn/cn/format/project/variant/)

从同一板版用 `eso native-variants --target ... --out ...` 获取官方配置 ID。 `official_pcb.py variant-capture` 默认按确切 ID 请求原生变体 BOM。4.1.126 本地副本实测已配置的非默认变体在激活和重开后都未返回可用 BOM。重开后的单独请求中，默认字段和显式「加入 BOM」过滤均超时，指定列与过滤的请求没有文件字节。默认 `basis` BOM 成功。官方贴片接口只有名称、格式、单位三个参数，返回完整 PCB 坐标。 `--bom-source basis` 是明确选择保留原生基础 BOM 的入口。[BOM 导出](https://prodocs.lceda.cn/cn/schematic/export-bill-of-materials-bom/index.html) [贴片坐标导出](https://prodocs.lceda.cn/cn/pcb/export-pick-and-place-file/)

下面的命令要求已保存关闭的授权本地副本。采集程序在拥有的隐藏会话内核对 PCB 和原理图同属于一个原生 Board，保存导出前后两份原生归档、原始 BOM、贴片坐标与 SHA-256。验证时从官方归档重算每个位号的变体状态，核对原理图和 PCB 的实例 Unique ID、变体、图页、版次及文件摘要。

装配表 JSON 含 `schemaVersion:1`、确切的 `variant`、所用 `board.json` 的文件摘要 `boardSha256`、完整的 `designators` 字典。状态使用 `SMT`、`THT`、`DNP`、`MECHANICAL`； `materials` 可指定 BOM 列的完整目标值，例如 `{"R1":{"Manufacturer Part":"完整订货型号"}}`。

```sh
python3 scripts/official_pcb.py variant-capture --board "$RUN/board.json" \
  --page-uuid "$SCH_PAGE_UUID" --variant "$VARIANT_ID" --bom-source basis --out "$RUN/variant-capture"
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt \
  python scripts/assembly_review.py --board "$RUN/board.json" --assembly "$RUN/variant.json" \
  --official-variant-run "$RUN/variant-capture" --bom "$RUN/variant-capture/native-bom.tsv" \
  --placement "$RUN/variant-capture/native-placement.tsv" --variant-bom-out "$RUN/variant-bom-local.tsv" \
  --variant-placement-out "$RUN/variant-placement-local.tsv" --out "$RUN/variant-review.json"
```

本地筛选保留全部原始文件和摘要。BOM 筛选重算分组数量，CPL 筛选先核对原生文件的 UTF-16LE TAB、每一行板面、旋转与 Ref，并保留实际 Mid。 `SyntheticAssembly` 实测保留顶面 R9001（6.350 mm、12.700 mm、0°），剔除底面已确认 DNP 的 R9002（19.050 mm、13.208 mm、90°）。原生基础 BOM 仍含两位号，原生 CPL 仍含两行。已有同版且恰合装配计划的原生 BOM/CPL 可直接核对。按 DNP 排除位号生成本地派生文件须提供上述官方证据。现场覆盖 DNP，替代料仍通过同版原生 BOM 与明确型号对账。带属性替换的归档不进入此 DNP 筛选路径。

## 官方版本管理与访问边界

桌面用「文件 → 版本控制」打开管理器，核对同工程 UUID、「当前版本」、默认编辑分支和选定行。要留里程碑，保存并复核源分支后点该分支行的「创建节点」，核对名称、时间和父级。需要实验分支时，从该节点行「创建分支」，在新窗口打开该分支并核对实际工程和分支。要回到历史状态时，可从已核实的节点创建新分支。要恢复已删除的版本，从工作区「工程 → 目标工程 → 版本 → 回收站」定位准确条目并「还原」；如提示前置版本，同步核对依赖和恢复授权，恢复后复查树上的父子关系。[版本控制指南](https://prodocs.lceda.cn/cn/project/file-version-control/) [工程历史](https://prodocs.lceda.cn/cn/schematic/file-historical-records/)

已打开的云版本使用当前真实的 `--session`、`--mode online`、`--branch-uuid` 和工程、PCB UUID。每次调用核对窗口内的 `SYS_Environment`、`SYS_Window.getUrlAnchor` 与 `DMT_SelectControl`。锚点须唯一包含项目 `id` 与版本 `version`。缺少 `version` 的任意既有窗口无法通过该绑定。

按版本 UUID 写回时提供 `--cloud-edit-proof`。操作者在官方版本管理器核对当前版本确为可编辑分支，并确认目标 PCB 标签页在写回前已保存。收据需要 `schemaVersion:1`、`source:"official-desktop-version-manager"`、`kind:"editable-branch"`、`tabInitiallySaved:true`，及与官方快照逐项相同的 `sessionId`、`projectUuid`、`documentUuid`、`branchUuid`、`tabId`、`sourceBodySha256`。此入口要求原生协作模式明确为 `FREE`。严格协作、缺失协作模式、历史节点和不同窗口、图页或分支都会阻断。

公网个人空间指定工程的默认编辑分支使用 `official_pcb.py snapshot --open-public-default --mode online --project-name "$PROJECT_NAME" --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --out "$RUN/board.json"`。它从新建空白 CLI 窗口走官方默认入口，并在该窗口绑定实际就绪的 PCB 标签、个人归属及打开时已保存的源。协作模式在公网不适用，这条入口只接受公网个人工程中缺失的协作字段。若 PCB 在其它窗口中已经打开，需要先在那里保存并关闭该标签。候选和应用使用同一快照与同一 CLI 窗口，来源变化或窗口关闭后需要重新采集。 [默认编辑分支](https://prodocs.lceda.cn/cn/project/file-version-control/#默认编辑分支) · [工程协作模式](https://prodocs.lceda.cn/cn/project/project-collaboration/#工程协作模式)

已明确授权的云 PCB 用 `PCB_Document.save` 提交，再通过 `DMT_EditorControl.closeDocument`、`getDocumentReadyState` 和 `openDocument` 只关闭和重开原 PCB 标签。加载前再次证明锚点，回读后检查摆位、网络、铜和其他图元。公网个人默认分支已用未接线测试器件完成正向、保存重开、反向恢复和来源摘要对账。显式版本分支的正向写回仍待现场验证。版本节点、分支和还原使用官方版本管理器。

## 同一提交回归

从仓库根目录执行下列命令。用本机已核验的 `easyeda` 1.22.0 作为离线编译与候选求解器。独立网表复核用已有的官方检出，版本固定在 `b1b9ebe0970bf6241c2cf6f7d65acb087001a371`。[官方网表审查入口](../03-schematic/easyeda-schematic-orchestrator/references/native-netlist-review.md)

```sh
sch=03-schematic/easyeda-schematic-orchestrator
pcb=05-pcb-layout/easyeda-pcb-layout
git rev-parse HEAD
git diff --check
(cd "$sch" && EASYEDA_BIN="$OFFLINE_PLANNER" ESO_TEST_OFFICIAL_REVIEW="$REVIEW_CHECKOUT" \
  python3 -m unittest discover -s tests -v)
(cd "$sch/extras/schematic-verified-layout" && python3 -m unittest discover -s tests -v)
(cd "$pcb" && EASYEDA_BIN="$OFFLINE_PLANNER" \
  uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt \
  python -m unittest discover -s tests -v)
python3 "$sch/scripts/demo_workflow.py" --out "$RUN/requirements-offline"
python3 "$sch/scripts/demo_knowledge.py" --out "$RUN/knowledge-offline"
python3 "$sch/scripts/demo_knowledge_v2.py" --out "$RUN/knowledge-v2-offline"
python3 "$pcb/scripts/preview.py" --board "$pcb/examples/synthetic-board.json" \
  --constraints "$pcb/examples/synthetic-constraints.json" --out "$RUN/preview-offline"
```

用新目录复验 PCB 独立安装。已有写回收据可从安装目录运行 `writeback.py verify` 离线对账。

```sh
python3 "$pcb/scripts/install.py" --dest "$RUN/standalone-pcb"
(
  set -e
  cd "$RUN/standalone-pcb"
  unset PYTHONPATH PYTHONHOME
  python3 -s scripts/official_pcb.py snapshot --help
  python3 -s scripts/writeback.py apply --help
  python3 -s scripts/online_copper.py --help
)
```

阶段 01 的入口从原话产生规格与方案草稿，阶段 02 按真实 C 号与精确库 UUID 核对，阶段 03 用当前编译、故障回归、独立审图和本地原生副本复跑，阶段 04/05 各用当前快照与测试板对账。历史离线快照作为回归输入继续可读。回退保留本机 `main` 基线 `f56ac08f0cd64563d91bfcec20dc46cf50e7470e`，以及会话、PCB、原理图和制造/装配的独立提交。
