# 同版 PCB 离线复核

改版时先核对工程、板、分支和保存版本。用同一次采集的原生 `board.json` 与走线 `copper-pack.json`，另存每轮输出。脚本只读输入，不调用客户端。选用与问题有关的检查即可。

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
