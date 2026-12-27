# 同版 PCB 离线复核

改版时先核对工程、板、分支和保存版本。用同一次采集的原生 `board.json` 与走线 `copper-pack.json`，另存每轮输出。脚本只读输入，不调用客户端。选用与问题有关的检查即可。

器件摆位、功率电感、圆角板框与丝印的默认做法见[PCB 设计规范](pcb-design.md)。预览用的 `roles/satellites` 约束与走线复核用的 `nets/roles` 网络分类用途不同。请分别保存。

## 走线、线宽与电感

在 `05-pcb-layout/easyeda-pcb-layout` 运行。使用 `scripts/official_pcb.py local-dfm` 的 `--offline` 和 `--routing-pack-out` 获取配套输入。同版核验会比对原生来源摘要，并从原生板重建网络、层序、已知限制和封装。旧版官方包缺失封装时仅在重建匹配后补全。来源未知或不一致时 `sourceStatus` 为 `unverified` 或 `mismatch`，装配检查保留待复核项。`limitations` 记录未覆盖的图元及其他限制。`constraints.json` 沿用 `route_lint.py` 的网络分类，每个网络都应有 `class`。`widths.json` 列出本板各网允许的线宽，单位毫米。例如一张只有 X 网的测试板可以用 `{"X":[0.2]}`，对应的分类文件为 `{"nets":{"X":{"class":"SIG"}}}`。实际数值取自本版设计要求。

```sh
python3 scripts/check_board.py copper-pack.json constraints.json widths.json review-01 --native-board board.json
```

- `summary.json` 记录走线、分类与线宽计划的输入摘要，提供原生板时也记录其摘要、几何目标和待复核状态。`geometryTargetMet` 只概括线宽与基础布线规则。程序退出码 0 仍可能有待复核项，请读 `reviewNeeded`、`p1Review` 和各分项状态。
- `routing.json` 记录基础规则。`width.json` 单列中途突变、反复换宽、超计划宽度和未处理的圆弧。焊盘、分支、过孔与短颈缩单列在 `widthReview`，即使几何通过也会标记 `reviewNeeded`，请复核电流与回流。只有较窄一侧直接接到近端焊盘才算引出候选，宽焊盘后变窄的情况仍需排查。支持 `extract_copper.py` 的六字段直线与紧凑焊盘格式。只查线宽时可运行 `python3 scripts/pcb_width.py copper-pack.json --plan widths.json --out width-01.json`。
- `inductors.json` 按元件、网络和层列出电感投影下的走线与过孔。`inductorHits` 只统计与封装投影相交的命中。框外开关网过孔另列在 `outsideSwitchVias`，保留待复核提示。对照器件布局要求复查命中项和识别不全的器件。`no_candidate` 表示没有识别到适用对象。
- 传入 `--native-board` 时写出 `assembly.json`，含原生输入摘要和两份数据的几何比对。摆位或板框不一致时，先重新采集同一版本。省略快照会标为 `not_checked`。原生比对需要含旋转信息且同一原点定义的封装数据。只从焊盘推算范围、缺少角度的导出不能证明原生摆位一致。

## 装配与标记

```sh
python3 scripts/check_assembly.py board.json assembly-01.json
python3 scripts/check_markings.py board.json required.json markings-01.json
```

原生包围框采用 mil。同面投影相交、接触、缺测或低于 `--clearance-mm` 指定的净距时列出位号。可用 `--translate-mm moves.json` 在内存中试移器件，格式如 `{"C1":[0.2,-0.1]}`，正 Y 向上，旋转和翻面请重新取快照。另查最大实体、通孔、板边、插拔和机壳空间。

标记检查适用于四段 90° 圆弧、隐藏双面位号的板。`required.json` 是应可见的文字列表，例如 `["IN","OUT"]`，同一文字需要两处就写两次。脚本核对闭合、圆弧数量、可见文字和属性。位号的键和值可见性、普通文字的可见性需有原生可用标记，缺测项列入 `unverified`。另查切线方向、图案、极性和实际光绘。异形板或需保留位号时按其真实要求检查。

## 复验

使用 `python3 -m unittest discover -s tests -p 'test_board_quality.py'` 运行合成板例。工程交付前仍需保存重开、回读本版网络与图元，按委托范围核对原生 DRC、制造输出及样机。该报告不授权下单或生产。

## 判断两份数据能否合用

从同一次保存重开后的原生回读生成输入。工程、文档和会话编号应为非空字符串，窗口与会话应一致，正文摘要须为 64 位十六进制。原生快照缺失这些证据时拒绝导出，不能用旧包补字段。发现重复 JSON 键时应核对原始采集并重新导出。以下两条命令全程离线。`--offline` 仅读取快照。先检查 `dfm.json` 中的发现和缺测，再看走线、摆位与装配。

```sh
python3 scripts/official_pcb.py local-dfm --offline --board board.json --routing-pack-out copper-pack.json --out dfm.json
python3 scripts/check_board.py copper-pack.json constraints.json widths.json review-02 --native-board board.json
```

- `sourceStatus=matched` 表示原生项目、文档、正文摘要、板内容和完整走线投影匹配。`unverified` 表示缺少可信来源，`mismatch` 表示重放时发现差异。装配报告同时保留来源状态，`packMismatch` 只记录封装几何问题。旧版缺封装数据时，只有其余来源、格式、层序、限制与走线均相符才从原生板补全，并标记 `partsReconstructed=true`。
- `sourceDifferences` 定位具体差异。`source.documentUuid` 指向图板身份，`source.localBoardContentSha256` 涉及板框、器件或其他板内容，`nets` 指向走线和焊盘，`parts` 指向封装位置和外框。`mismatch` 或 `unverified` 不通过同版核对。保留原文件，重新采集配套数据，勿手改摘要。
- 省略原生快照时只做局部检查，`sourceStatus=not_checked`。几何评分再高也不能替代同版核验。`reviewNeeded` 仍为真时请逐条复核。按原生外框和结构要求另查插拔、线束与装配净距，底层标记在制造审阅页切换到底面确认观察方向。

## 核对保存与重开的正文

在原理图模块的 Python 环境中，对同一工程和 PCB 的两次原生正文执行 `python -m official_eda.pcb_serialization saved.body reopened.body`。输入是去掉文档头的原生记录，保留原始文件和身份信息。每条记录包含 `||` 分隔的头与数据，最后一条也应有结束符 `|`。正文末尾缺失时取回完整原件，不能手工补齐。只有同一器件内的焊盘网络记录换序、铺铜路径数值尾差不超过 1e-9 原单位等受限差异可进入复核。遇到正文规范化，另开独立会话再读一次，附 `--repeat repeated.body`，要求与首次重开正文完全一致。此命令只比较传入内容，不能核实会话独立性或代替原生复验。

`tools/check_pcb_entry.py --skill <安装目录>` 使用仓库内固定的合成输入，调用指定目录实际安装的导出、检查和写回计划命令。这样可以比较不同安装版本，也能覆盖未分发测试夹具的安装包。制造预览中的版次按原生正文、本地板内容、历史语义摘要的顺序选用。比较摘要前先核对属于哪一类。
