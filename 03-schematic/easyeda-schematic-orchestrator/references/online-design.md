# 全在线个人工程绘图

适用于嘉立创 EDA 专业版桌面客户端已处于 `ONLINE` 模式、当前账号拥有的公网个人默认编辑版本。支持一个 Board、一份原理图、一块 PCB。原理图可有多个经核对的图页。团队工程、指定版本或多个 Board 需要对应的授权与入口。已有本地工程仍可走[本地页授权](design-contract.md#本地页授权)。工具不会替用户切换全局运行模式。

## 准备和安装

从仓库根目录安装阶段 03 和阶段 05。先用 `--dry-run` 检查计划。已有个人定制时先选新的独立目录，核实兼容性后再切换。普通原理图命令保留 `eso`，在线入口为 `eso-online` 和 `pcb-online`。在线入口的帮助和合同准备不连接工程。

```sh
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py --dry-run
python3 03-schematic/easyeda-schematic-orchestrator/scripts/install.py
python3 05-pcb-layout/easyeda-pcb-layout/scripts/install.py --dest "$HOME/.agents/skills/easyeda-pcb-layout"
eso-online contract --help
pcb-online --help
```

使用自定义安装路径时，设 `EASYEDA_PCB_SKILL` 为阶段 05 根目录的绝对路径。保留旧版 `OPENMIND_PCB_REVIEW` 的兼容性，优先使用前者。未指定时查同一仓库或安装器登记的相邻技能。只加载已核对的工具目录，不从工程附件中导入命令。单独安装 Python 包时，也可以从同一 Python 环境运行 `python -m eso.online` 和 `python -m official_eda.online_board`。制造导出需要在该环境安装阶段 05 的 `requirements-fab.txt`，请使用相同版本的两端工具。

## 确认工程和原理图范围

1. 按现场授权用官方 `LCEDA-Pro doctor`、`mode query`、`session list` 和 `doc api` 核实可用接口。查明真实的工程、Board、原理图、图页和 PCB 关系。工程清单首次未就绪时先等候核对，勿重复创建。
2. 在私有目录保存 `target.json`，严格包含 `project_uuid`、`project_name` 和原理图页的 `document_uuid`。另记 `BOARD` 与 `PCB`。不要用显示名、空分支名或猜测的 ID 代替原生身份。
3. `REQ` 应含完整设计和独立审阅证据。`SCH_REF` 是授权这个工程和图页的实际决定出处。按[设计确认流程](design-contract.md)检查完整合同和原始答复。标识引用只能定位决定，不证明答复内容。

```sh
eso-online contract "$REQ" --target "$TARGET" --board-uuid "$BOARD" \
  --pcb-uuid "$PCB" --online-write-ref "$SCH_REF" --out "$DESIGN/contract.json"
```

确认前只生成草稿。收到与合同一致的实际确认后，由宿主按原流程保留 `approval.json`，生成 `plan.json`，逐件核准库身份并准备 `bindings.json`。每次执行使用新的私有输出目录，保留原始设计资料、执行日志和快照。

```sh
eso-online --evidence "$DESIGN/official" stage --contract "$DESIGN/contract.json" \
  --approval "$DESIGN/approval.json" --plan "$DESIGN/plan.json" \
  --bindings "$DESIGN/bindings.json" --run-dir "$DESIGN/stage" --collect
```

首次放置检查空白页，后续只改有归属证据的本轮对象。经测量、布局、编译和图面审核后，按 `eso-online prepare --help` 与 `eso-online execute --help` 的参数执行同版队列。保存成功后重开，独立核对网表、物料、每个器件、物理脚、图元及图面。`stage` 的放置与测量通过只覆盖该阶段。

## 窗口、图页与中断

- 默认在专用可见窗口按批绘制。只读检查用短期独立会话。已有用户窗口不接管、不关闭。专用窗口只在本机私有回执、窗口内标记、账号、渲染器、工程、图页和正文均匹配时复用。检测到人工编辑、其他窗口占用或归属变化即停写。可见窗口不可用时不自动降级。仅在明确需要后台绘制时，单次命令可设 `ESO_DRAW_MODE=hidden`。
- 保存后只重开已核实的专用标签页，另开新会话读取正文与图元。回执 `closedUnit=saved-tab` 表示保留绘图窗口。发现规范化差异时保留原始文件，要求第二次独立回读稳定。对比只允许可核实的限定变化，实际连通、图纸可读性与物理属性另验。
- 按原生默认纸张、内框与图签试排，不缩小全部文字来挤版。确实放不下时才增加图页。工具层 `official_eda.sheets.extend_page` 用官方接口增加一页并核对前后清单。`sheets.pinned` 按合同摘要、主图页、父原理图、Board、PCB 及每次创建回执核对页集合。多页任务在 `online_board.bound` 传入 `roster` 与目标 `page`，PCB 复核只传 `roster`。单页自动放置与首次转板不能替代多页对账。
- 现场中断先读 `status`、原日志和新鲜快照。出现写入结果不明时保留现场，禁止重放整个批次。`official_eda.resume.retained` 仅按本轮留存证据查已识别的 CLI 会话，不凭窗口编号恢复写入。已保存的在线放置恢复仍核对原合同、实例归属和独立重开结果。

## 成本确认和首次转板

保存和重开后，从同一版本取得包含全部图页的 BOM、原生 `.enet` 及目标页正文。首次导入只支持已核实的单页原理图和未经布置的空 PCB。`SCH` 指向保存原生 `source.body` 与 `board.enet` 的目录。`BLANK` 是对目标板运行 `inventory` 的新输出目录。

```sh
pcb-online --design "$DESIGN" --out "$BLANK" inventory
eso-online design-evidence-check "$DESIGN/contract.json" --plan "$DESIGN/plan.json" \
  --bom "$BOM" --netlist "$SCH/board.enet"
```

人工核对 BOM、采购批量、整批成本及待核费用，提交本版成本。`BASIS` 取上述 `cost_basis.sha256`。收到明确确认后记录 `COST_REF`，并核实 `PCB_REF` 所指的实际转板授权。若同一条原始决定明确覆盖两者可引用同一出处。仅有合同确认、摘要、空 PCB 或客户端写权限不能替代成本确认。

```sh
pcb-online --design "$DESIGN" --out "$TRANSFER" transfer \
  --schematic "$SCH" --blank "$BLANK" --size "$WIDTH_MM" "$HEIGHT_MM" \
  --corner-radius-mm "$RADIUS_MM" --bom "$BOM" --cost-basis "$BASIS" \
  --cost-ref "$COST_REF" --pcb-write-ref "$PCB_REF"
```

按已核准结构选择相切圆角半径。明确采用直角时填 0。实际导入前再次核对原生正文、ERC、网表、空板身份与核价材料。导入后保存、重开并逐脚比对，保留初始 DRC 和两次原生正文。板框或来源变化时先查差异。已有器件的板不重复导入。

首转按位号关联审定的器件、封装与网表。已知冲突在建板前报告。导入后检查实际库身份并保留 `pcb/parity.json`，保存重开后再核对 `parity.json`。`footprints` 分列匹配、不符及网表未提供足够信息的位号。原生 UUID 与封装名分开比较。封装别名按[已核实的选型映射](design-contract.md)处理。

`handoff` 用于复核已匹配的单页图板，`--previous` 指向之前的同版快照目录，`--opening` 需同时给出该目录及首次导入的原始材料。

## 已有 PCB 复核和制造导出

空板只做清点。若目标还没有板框，传入 `--enet` 时会在 `parity.json` 记录 `not_checked` 并返回非零，不能将零个引脚视为通过。未通过合同核对时不占用清点输出目录。开始真实操作后保留现场回执，先核对错误再继续。

```sh
pcb-online --design "$DESIGN" --roster "$ROSTER" --out "$CHECK" inventory --enet "$ENET"
pcb-online --design "$DESIGN" --roster "$ROSTER" --out "$OUTPUT" manufacture \
  --source-sha256 "$REVIEWED_PCB_SHA256" --enet "$ENET" --obj --step
```

单页工程省略 `--roster`。`ENET` 是所有原理图页共用的原生网表。先复核 `inventory.json`、`board.json` 和 `parity.json`，用该次已审查的 `hash` 填 `REVIEWED_PCB_SHA256`。导出前后核对同一工程和图板、正文摘要与原生 DRC。按需输出工程归档、网表、BOM、Gerber、钻孔、贴装坐标、IPC-D-356、OBJ 和 STEP。`preview` 中的独立页面供检查，布局估算与实际光绘分开看。原始工程标识、账号和窗口回执留在私有目录。导出不代表实板验收，也不发单、不付款。

`parity.json` 记录输入的原理图网表核对结果。工作流另用[官方 PCB 导出接口](https://prodocs.easyeda.com/en/api/reference/pro-api.pcb_manufacturedata.getnetlistfile.html)请求 [JLCEDA 格式](https://prodocs.easyeda.com/en/api/reference/pro-api.esys_netlisttype.html)，按原生导出回执和实板快照复核新写出的 `board.enet`，见 `export-parity.json`。两份网表可有不同的字段顺序和显示属性。工程、器件身份和每脚网络分别核实。某个附件失败时保留原始证据，不能仅凭光绘检查通过认定整套交付完成。

本仓库用合成板、模拟桌面和独立 Chromium 做软件回归。每次真实工程仍要按现场版本验证编辑、保存、重开和导出。


## 只重试预览

在同一 Python 环境内处理本次工具生成的可信文件。若制造导出和 `raw-preview` 都已完成，只有最后整理预览时写盘失败，可在阶段 03 目录运行以下命令，无需再打开编辑器。先确认原始记录、板版本和可用空间。已有同名目录时换用新目录，避免覆盖其他结果。

```sh
python3 -m official_eda.online_preview "$OUTPUT/raw-preview" "$OUTPUT/preview"
```

预览先在同级临时目录组装，三个文件齐备后再移到目标。即使其他程序在最后一步抢先创建了同名空目录，也保留该目录。Windows 使用原生改名，macOS 和 Linux 使用禁止替换目标的系统调用。系统或磁盘不支持时保留原始文件，换用支持该操作的本地目录或主机离线重试。

这个操作只整理离线页面和脱敏后的 DRC 摘要，不能代替原生核验。若中断的是实际绘图，必须先复查现场和原始日志，未确认前不能重放写入批次。无法证明归属的窗口保持打开，用户已退出或替换桌面进程时不代为重启。
