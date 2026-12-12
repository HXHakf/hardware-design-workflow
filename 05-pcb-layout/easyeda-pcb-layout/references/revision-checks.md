# 改版、图板对账和铜皮核对

先用本次已保存并重开的工程文件。原生 JLCEDA 网表是 `.enet`，PCB 官方快照是 `board.json`。`board-pack.json` 是物理场分析输入，和官方快照格式不同。以下命令从 PCB 布局技能目录执行，`RUN` 指向本项目的新运行目录。工程文件和报告留在私有目录。

## 改了什么

有上一版原生网表时先比较，无旧版时直接核对当前版。

```sh
python3 scripts/schematic_delta.py --before "$PREVIOUS/design.enet" \
  --after "$RUN/design.enet" > "$RUN/delta.json"
```

按位号列出增删、唯一标识、制造商与料号、采购编号、封装、符号、数值、装配标志和物理脚网络变化。改名显示为旧位号移除、新位号增加。`changedNets` 和 `connectedRefs` 只追踪网络变更。只换料时也要查看 `changes[].fields` 和 `recheck`。同封装换料须重新核对手册引脚、电气边界及已确认的完整型号。

返回 0 表示比较完成。`unchanged_in_scope` 仅覆盖上述字段，缺失的物料属性见 `missingMaterialFields`。两次都没有记录的料号仍须查原始 BOM。变体、空贴和实际贴装清单继续由 `assembly_review.py` 复核。同一变体可以用 `materials` 对指定列逐位号复查。输入错误返回 1。

## 从原理图接手 PCB

```sh
python3 scripts/schematic_parity.py --board "$RUN/board.json" \
  --netlist "$RUN/design.enet" > "$RUN/parity.json"
```

返回 0 代表核对范围内的位号、唯一标识、物理脚号和网络名一致。返回 2 代表发现差异，按 `issues` 的 `at / schematic / pcb` 定位。返回 1 代表证据不足或输入损坏。核对原生网表 `components` 字典和 `pinInfoMap`，脚号按字符串比较，保留前导零。同号同网的多个焊盘合并成一个脚号。重复位号、歧义及缺失网络不作推测。

- `blankNetworks` 表示两边均明确记录空网名。仍需从原图核对故意悬空标记。`schematicOnly` 列出明确不转 PCB 的位号。BOM 不装配的器件仍核对焊盘。独立焊盘另核。
- 该项只比逻辑网络归属。实际铜线连通、短路、地回流和电气适用性分别依靠铜几何、DRC 与电气审查。工程 ID 相同仍需确认同一分支、版次和实施范围。
- 图板差异先查原生变更清单，修订后重新采集。可单独预览历史 PCB，须注明原理图未核对。

```sh
python3 scripts/preview.py --board "$RUN/board.json" --netlist "$RUN/design.enet" \
  --constraints "$RUN/constraints.json" --out "$RUN/preview"
# 从浏览器导出 selected.json 后，离线核对摆位差异
python3 scripts/writeback.py plan --board "$RUN/board.json" --netlist "$RUN/design.enet" \
  --project "$RUN/preview/project.json" --candidate "$RUN/selected.json"
```

没有机械约束文件时省略 `--constraints`。预览会自己复核并保存 `preview/parity.json`，只需预览时可以直接跑这条命令。带网表的候选沿用原有约束摘要，同时绑定网表原始字节。`plan / apply / verify` 都要提供同一份 `--netlist`。若重新导出使摘要改变，重新比较、生成预览并导出候选。原先仅 PCB 的候选沿用原流程。操作授权、现场会话、保存重开和逐脚回读不变。

## 铜皮与工况

```sh
python3 scripts/epro_to_verifier.py "$BOARD_INPUT" --verify-json "$RUN/verify.json" \
  --layout-out "$RUN/field-project.json" -o "$RUN/verifier.html"
```

没有可信铜包时使用上面的无铜皮估算。以 `examples/synthetic-verify.json` 查看工况格式。供电和地的 `pin` 标识是转换后的引脚组名，等于对应网络名。逐脚电气核对仍用原生网表。工况缺失时，估计值只可用于早期比较。

要加 `--copper "$RUN/copper.json"`，由同轮出图程序或已核对的导出记录提供源板文件和铜包文件的原始 SHA-256，填入 `verify.json` 的 `inputs.boardSha256` 与 `inputs.copperSha256`。多板归档同时保存 `inputs.pcb`，与 `--pcb` 同名。应用程序核对 `gnd_net`、`sources`、`loads` 的引脚组、负载平均及峰值电流、电压。报告带源板、工况、铜皮摘要和模型假设。摘要用于检测交接后文件变化，无法证明原始导出过程。来源未核实的文件不可事后凑成一对。

铜包使用毫米、从零开始的层索引和同一坐标原点。检查板框顺序、层叠、位号、板面、位置、焊盘和电源/地覆盖数据。源板含线段和过孔记录时一起比较。不同导出器的坐标、层名或线段切分不一致时会拒绝叠加，先核对导出基准。布线检查用的非栅格 `copper-pack` 缺少 `grid/cov`，不能作此输入。

页面只接受生成时校验过的组合。更换 PCB、铜包或工况后从原始输入重新生成。浏览器拒绝错版文件时保留上一视图，查看页头与报告中的摘要确认当前数据。估算结果不能替代板厂 DFM、射频或电源实测。
