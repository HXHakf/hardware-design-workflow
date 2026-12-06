# EasyEDA PCB 布局、走线与打样核对操作细则

> 本文由 `SKILL.md` 按渐进式披露拆分，包含五项 PCB 操作的完整步骤、命令参数与验收要求。

## 1. 从 PCB 打开 2D/3D HTML 预览

1. 在客户端读取「全在线」标记和个人/团队空间，运行 `easyeda health`，用 `easyeda doc ls` 核对目标 PCB。向已有板导入原理图变更时先核对变更清单与原理图版本；本 Skill 从已有封装、焊盘与板框的 PCB 接手。
2. 所有快照、HTML 与候选保留在项目私有 `$RUN` 目录，每次输出使用新目录。
3. 可选整理 `constraints.json`：安装孔/固定连接器用 `locks`，外围件用实际位号与焊盘写 `satellites`（例如 `{"parent":["U1","1"],"pad":"1","kind":"decoupling","maxDistanceMm":2}`，转换器核对该对焊盘网络，同网多电容仍须人工核对归属），完整样例见 [约束示例](../examples/synthetic-constraints.json)。
4. 执行采集与生成（无手工约束文件时可先用 `auto_constraints.py` 从 `board.json` 自动识别主器件与卫星归属，激活 2D/3D 卫星环绕效果）：
   ```sh
   easyeda pcb dump --project "$PROJECT_UUID" --doc "$PCB_UUID" --window "$WINDOW_ID" --include-copper --out "$RUN/board.json"
   python3 scripts/auto_constraints.py "$RUN/board.json" -o "$RUN/constraints.json"
   python3 scripts/preview.py --board "$RUN/board.json" --constraints "$RUN/constraints.json" --out "$RUN/preview"
   ```
5. 默认用 Edge 打开 `preview/layout.html`（`open -a "Microsoft Edge" "$RUN/preview/layout.html"`，离线可用 `examples/synthetic-board.json` 体验）。2D 图层开启「丝印文字边界」检查可见位号、属性和手工文字同面重叠；历史快照可能缺铜形状，写回阻断项见 `easyeda.writebackBlockers`。试排后点击「导出」保存候选 JSON。

## 2. 查看立创原生 3D 装配

从同一已保存、重开的 PCB 导出官方 OBJ，加上 `--native-3d` 生成预览（新输出目录）：
```sh
easyeda pcb export-3d --format obj --model-mode Parts --project "$PROJECT_UUID" --doc "$PCB_UUID" --window "$WINDOW_ID" --out "$RUN/models"
python3 scripts/preview.py --board "$RUN/board.json" --constraints "$RUN/constraints.json" --native-3d "$RUN/models" --out "$RUN/preview-3d"
```
程序校验文件哈希、器件/焊盘与板框一致性；试移器件后界面切回可编辑示意模型，写回保存后可重新导出核对实际外壳干涉。

## 3. 局部候选走线预览与实铜写入

### 3.1 HTML 试走局部网络
需求 JSON 数组示例（单位 mil，单层零过孔候选）：
`[{"schemaVersion":1,"units":"mil","net":"CC1","from":"J1.A5","to":"R1.1","layer":1,"widthMil":10,"stepMil":5,"maxDetourMil":80,"maxStates":100000}]`
在 `preview.py` 命令后追加 `--routes "$RUN/requests.json"`。程序逐对调用 `pcb route solve` / `pcb route check` 并复核同层异网铜边净距；净距冲突或几何缺测时保留 `routes/review.json` 并返回非零。

### 3.2 写入客户端实铜并复验
1. 先记录 `routes/review.json` SHA-256，用目标板新鲜快照核对 `pcb net-class list` 与原生 DRC 基线。
2. 针对选中候选将 `pointsMil` 相邻两点分段写入，每段留新回执记录 `result.primitiveId`，最后 `save` + `reload`（自定义配置加 `--client-config` / `--easyeda`）：
   ```sh
   python3 scripts/online_copper.py --board "$RUN/board.json" track --net "$NET" --layer "$LAYER" --width "$WIDTH" --x1 "$X1" --y1 "$Y1" --x2 "$X2" --y2 "$Y2" > "$RUN/segment-receipt.json"
   python3 scripts/online_copper.py --board "$RUN/board.json" save
   python3 scripts/online_copper.py --board "$RUN/board.json" reload
   ```
   若需撤回用 `track-delete --ids "$IDS"`。
3. 保存重开后执行线段与连贯性复验：
   ```sh
   python3 scripts/verify_route_copper.py --board "$PREVIEW/routes/board.json" --review "$PREVIEW/routes/review.json" --review-sha256 "$REVIEW_SHA" --line-ids "$RUN/line-ids.json" --observed "$RUN/after-reload.json"
   ```
   并对目标焊盘对执行 `pcb net-path --from … --to … --net … --layer … --json` 与整板 `pcb drc --json` 对比。

## 4. 查看板上实际走线与原生 DRC 定位

确保目标 PCB 处于客户端前台：
```sh
python3 scripts/capture_drc.py --board "$RUN/board.json" --out "$RUN/drc-run"
python3 scripts/preview.py --board "$RUN/board.json" --drc-run "$RUN/drc-run" --out "$RUN/inspection"
```
在「立创原生 DRC」面板按网络筛选定位焊盘与通孔。若原生 DRC 超时，检查 `drc/report.json`，用 `easyeda health` 重新定位窗口后重新采集快照。

## 5. 双层板制造文件（Gerber / 钻孔 / 贴片 / 丝印笔画）预检

在全在线窗口打开已保存重开的当前 PCB，采集含铜快照后从本 Skill 目录运行 `fab_preflight.py`（首次 `uv` 自动准备 Python 3.12 + Gerbonara；仅裸板省略 `--placement`；需同时生成审阅 HTML 时加 `--review-out`）：
```sh
uv run --no-project --python 3.12 --with-requirements requirements-fab.txt python scripts/fab_preflight.py capture --board "$RUN/board.json" --out "$RUN/fab" --placement
uv run --offline --no-project --python 3.12 --with-requirements requirements-fab.txt python scripts/fab_preflight.py verify --run "$RUN/fab" --board "$RUN/board.json" --review-out "$RUN/review.html"
```
- 退出码语义：`0` 通过；`2` 检查发现阻断项；`1` 采集/核验/输出失败。修板后必须用新目录重采。
- `preview.py` 可附加 `--fab-run "$RUN/fab"` 在布局页叠看制造图；打开 `fab/review.html` 核对顶底铜、阻焊、焊膏、闭合多边形板框、钻孔、装配坐标，以及「丝印文字与图形」`silkGraphics`（青色文字 / 红色共同墨迹）。
- 制造交接必须同时标明板版本、原生 DRC 与文件检查结论；多层叠层、弧形板框、内部铣槽与板厂工艺/DFM 随实际订单确认，层名规范见 [嘉立创 EDA 制造文件说明](https://prodocs.lceda.cn/cn/pcb/export-pcb-fabrication-file-gerber/index.html)。

## 6. 写回选中的摆位（plan → apply）

用选定候选、同版 `board.json` 与 `preview/project.json` 生成移动清单，说明位号、坐标与旋转后按授权写回：
```sh
python3 scripts/writeback.py plan --board "$RUN/board.json" --project "$RUN/preview/project.json" --candidate "$RUN/selected.json"
python3 scripts/writeback.py apply --board "$RUN/board.json" --project "$RUN/preview/project.json" --candidate "$RUN/selected.json" --selected-sha256 "$CANDIDATE_SHA" --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --window "$WINDOW_ID" --evidence-dir "$RUN/apply"
```
- **核心校验**：保留原顶底面、90° 旋转、检查偏心连接器朝向与通孔/禁布区；逐步回读并保存重开。
- 仅当 `silkText.status=clear` 时整板可见丝印文字包围框通过；交付整板布局时另核对顶底丝印制造层图形与极性标记。已有走线/铺铜受移动影响被保护拦截时保留现场，由用户明确改线范围。
- 界面与检验组件改编自 [donghuixin/low-power-iot-hardware-design](../assets/UPSTREAM.md)，生成 HTML 内嵌上游与 Three.js 许可。

## 7. 嘉立创工艺档位与加价预警

布线设定规则前与下单前运行 `fab_rules.py`，核对当前板子落在嘉立创**经济 / 标准 / 加价 / 极限**哪一档、由哪个参数触发加价及如何降档省钱（内置 `assets/fab-profiles/jlcpcb.json`，纯 Python 标准库）：
```sh
python3 scripts/fab_rules.py show --profile assets/fab-profiles/jlcpcb.json
python3 scripts/fab_rules.py check <board_or_rules>
```
（完整子命令见 `python3 scripts/fab_rules.py -h`，支持 `show` / `check` / `emit` / `import`。）

## 8. 代码化布线评分、铜皮反作弊与丝印习惯对齐

- **布局确认前与 `easyeda v1.22` 新能力联动**：
  - 细间距焊盘逃逸体检：`easyeda pcb routability --board "$RUN/board.json" --out "$RUN/routability.json"`；
  - 离线重算移动主件后的卫星贴放与需清布线：`easyeda pcb layout simulate --spread ...`；
  - 离线布线方案幂等写回与自动清扫残线：`easyeda pcb plan-apply --plan "$RUN/plan.json" --project-uuid "$PROJECT_UUID" [--dry-run]`；
  - 逐网解释未布通原因：`easyeda pcb route-diagnose`；单网定向扇出/自动布线：`easyeda pcb fanout`、`easyeda pcb autoroute --net <NET>`（每批 ≤ 8 网，越界新铜即失败）；删除单条自由丝印：`easyeda pcb silk-delete --id <PRIMITIVE_ID>`。
- **与知识库 PCB 审图规则的分工**：本节脚本与 `16–18` 号详规负责**代码化几何、铜皮反作弊与局部修线硬指标**；整板审查仍需根据当前项目的原理图、电源与回流路径、机械要求及制造规则人工复核。
- **9 档关键信号布线优先级**：射频 → 晶振 → 开关回路/高压 → 高速差分 → 单端时钟 → 模拟敏感 → 电源 → 一般信号 → 地。
- **按需详规字典（查具体 `RTG`/`RTW`/`RTO`/`RTP`/`RTD`/`RTS`/`VF` 规则定义与阈值时加载）**：[布线硬约束与规则表](16-routing-constraints.md) · [9 档布线优先级与原则详规](17-routing-principles.md) · [ADI/TI 按块布线闭环方法](18-routing-philosophy.md) · [2L 基准与逐网升级阶梯](14-routing-practice.md) · [design-brief 闸门格式](19-design-gate.md)。
- **代码化四步闭环与硬检命令**（纯标准库脚本直接用 `python3`；涉及多边形或栅格提取的脚本走 `uv run --no-project`）：
  ```sh
  # 0) 从嘉立创 .epro2 导出矢量布线包与丝印模型（依赖 numpy/pillow/scipy）
  uv run --no-project --with numpy,pillow,scipy python scripts/epro_import.py "$RUN/project.epro2" -o "$RUN/board-pack.json" --finish "$RUN/finish-model.json"

  # 1) 布线前：导出布线约束文件 & 生成 9 档关键信号布线顺序
  python3 scripts/route_lint.py constraints "$RUN/board-pack.json" -o "$RUN/routing-constraints.json"
  python3 scripts/route_lint.py order "$RUN/board-pack.json" --constraints "$RUN/routing-constraints.json"

  # 2) 写入前：生成/确认 design-brief.json → 过写入闸门（每批 <= 8 网）；有直角/锐角先 135° 斜切局部修复
  python3 scripts/design_gate.py status "$RUN/design-brief.json"
  python3 scripts/route_lint.py gate "$RUN/plan.json" --constraints "$RUN/routing-constraints.json" --brief "$RUN/design-brief.json" --nets "NET1,NET2"
  python3 scripts/route_fix.py "$RUN/plan.json" --constraints "$RUN/routing-constraints.json" --brief "$RUN/design-brief.json" --local -o "$RUN/plan-fixed.json"

  # 3) 写后评分与铜皮反作弊：目标 P0 = 0 且 14 项百分制得分 >= 75
  python3 scripts/route_lint.py lint "$RUN/board-pack.json" --constraints "$RUN/routing-constraints.json"
  uv run --no-project --with shapely python scripts/power_copper.py "$RUN/board-pack.json" --width-steps
  python3 scripts/length_match.py "$RUN/board-pack.json" --brief "$RUN/design-brief.json"

  # 4) 实铜多边形连通性、孤铜、窄颈与净距（依赖 shapely）
  uv run --no-project --with shapely python scripts/copper_area_review.py "$RUN/copper-geometry.json"

  # 5) 丝印/位号/泪滴核查（依赖 numpy/pillow/scipy）
  uv run --no-project --with numpy,pillow,scipy python scripts/finish_lint.py "$RUN/finish-model.json" --brief "$RUN/design-brief.json"
  ```
- **个人丝印习惯对齐**：运行 `finish_lint.py` 时，**默认遵循《个人 PCB 丝印习惯》**——常规器件位号在顶/底丝印层默认隐藏（仅在装配图/BOM/贴片坐标保留对应关系），只保留外设识别字（如 `BAT`/`TF`/`SPK`）、极性/防呆标记与空贴框；遇到仅因“常规位号隐藏”触发的提示项按个人基线豁免，不强行恢复满板位号。

## 9. 2D/3D 物理场验证器（电流回流 / EMI / 温升）

用于布线前概率通道估计或布线后基于真实铜皮求解（`assets/layout-verifier.html`，离线单文件 Web Worker 求解，覆盖规则 `VF-01…VF-30`：细颈压降、射频参考地开槽、地孔围栏过稀、模数长距并行、顶层孤立地铜、电源/地平面谐振与散热片温升对比）：
- **先核对真实电源树再生成**：生成前先对照目标板网络与原理图，区分**供电输入口 vs 外设座**、**0Ω 选贴桥接入口**、**高边 PMOS 开关**与**实际功耗负载**，整理 `$RUN/verify.json` 后通过 `--verify-json` 传入（不传则由 `epro_to_verifier.py` 自动推断）。
- **铜皮参数边界**：默认走「布线前 · 估计」物理场模式；**仅当传入 `extract_copper.py` 生成的 `kind=copper-pack` 时才加 `--copper`**，严禁把 `epro_import.py` 的 `board-pack.json` 传给 `--copper`。生成后默认用 Edge 打开并用 `LP.analysis` 确认无加载阻塞。
```sh
# 方式 A（推荐，一键从嘉立创 .epro2 或 board-pack.json 直出 2D/3D 物理场验证器）：
python3 scripts/epro_to_verifier.py "$RUN/project.epro2" --name "我的板子" --verify-json "$RUN/verify.json" -o "$RUN/verifier.html"
open -a "Microsoft Edge" "$RUN/verifier.html"

# 方式 B（Gerber + IPC-D-356 提取栅格铜皮包后做布线后真实铜皮求解）：
uv run --no-project --with numpy,pillow,scipy python scripts/extract_copper.py --gerber "$RUN/fab" --outline "$RUN/fab/outline.gbr" -o "$RUN/copper-pack.json"
python3 scripts/epro_to_verifier.py "$RUN/board-pack.json" --verify-json "$RUN/verify.json" --copper "$RUN/copper-pack.json" -o "$RUN/verifier.html"
```
- **上游快照/约束防漂移**：在 `$RUN` 交接 JSON 中记录 `board.json` 与 `constraints.json` 的 SHA-256；一旦上游板框、固定孔或核心 IC 变更，旧布局/布线/物理场验证结论自动失效，须重新采集复算。
