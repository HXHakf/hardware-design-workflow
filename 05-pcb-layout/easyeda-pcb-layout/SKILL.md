---
name: easyeda-pcb-layout
description: 在本机嘉立创 EDA 专业版全在线模式读取 PCB，生成 2D／3D 布局页，试排并写回摆位，检查封装、禁布区和同面丝印文字重叠，复验局部走线。打样前核对双层板 Gerber、钻孔和贴片坐标，定位文字笔画与丝印图形的交叠及原生 DRC 焊盘。
---

# 嘉立创 PCB 布局与打样预检

先确认用户要**离线预览比较**还是**写回已选摆位 / 局部走线**。所有云工程读写通过本机「全在线」嘉立创 EDA 专业版客户端执行，工程操作复用已安装的 `easyeda-agent`。

修改已有工程前，记录目标 PCB、当前版本及可恢复的版本节点。写入范围和恢复方式以项目记录为准。

## 个人 PCB 逐段布线标准

- 新板初布和已有板改线均按网络逐段规划，覆盖普通信号、电源、地和差分对。**能力边界**：拒绝“整板一键自动布完”，每次仅按已确认优先级分批布线（**每批 ≤ 8 个点名网络**）或做局部几何修复；仅在用户明确指定自动布线时调用 `easyeda pcb autoroute --net` 或 EDA 自动布线器。从当前 PCB 读取焊盘形状、旋转角、现有铜、禁布区和网络规则，确定各段端点、层、线宽及过孔位置，再通过连接器（或 `easyeda pcb plan-apply` / `pcb fanout`）写入并回读对账。
- 有明确长轴的矩形或圆角矩形贴片焊盘，沿实际长轴从端面中心直出，第一处转折落在焊盘外。圆形、正方形等无唯一长轴的焊盘按封装和接入方向检查。逐段核对相对板轴的方向，只用水平、垂直和 ±45° 线段，连续路径每次转向 45°。若旋转封装导致长轴出线与板轴角度冲突，指出具体焊盘和冲突后再决定处理方式。
- 按焊盘、过孔和分支点切分路径，逐条查先远离目标再折回、连续微短折线和不必要的 U 形绕行。两端仅有小错位时，优先沿轴直出，用一段 45° 斜线消化偏移后顺向接入。过孔附近绕行时，试将孔对准焊盘长轴，同时复核两层来线、邻脚净距、电源回路和换层次数，再选较短可行路径。
- **同一网络线宽保持一致。** 布线前按当前工程规则为每个网络选定一个标称线宽。同一连续路径等宽，普通换层延续原线宽。细间距焊盘净距、支路载流或受控阻抗确有要求时，才允许在焊盘扇出、实际分支点或有阻抗依据的换层点过渡。焊盘缩颈只保留满足净距所需的长度。保存重开后按网络核对各档实际线宽，定位每处变宽点并记录保留依据。
- USB 等差分对按工程规则成对规划，核对耦合段间距和实际正负线长度差。净距与过孔尺寸取当前工程对应网络的规则。
- 既有布线按模块检查，在授权范围内保留合格段，局部重走违规段。用户指定先看一处时，先交付该样例，获准推广后按已验收的几何特征扫描其余路径。角度检查须切分同层线段中途交点，分别统计普通转角、外露分支与焊盘或过孔铜内汇合。每个改动模块完成后重铺铜、保存、重开，回读实际铜线、过孔和焊盘。分别核对出线中心与方向、首折位置、各段角度与转角、目标焊盘间连通性以及原生 DRC。依靠铺铜接地的焊盘按实际铜面核验。记录核查范围和未通过项。
- **代码化布线约束与 14 项质量评分硬闭环**：布线前先跑 `route_lint.py constraints`（导出约束 JSON）与 `route_lint.py order`（按 9 档关键信号优先级排定每批 ≤ 8 网顺序）；写入 EDA 前须过 `route_lint.py gate`，有直角 P0 / 锐角 / 任意角先用 `route_fix.py --local` 做 135° 斜切局部修复；写后导出 `.epro2` / `board-pack.json` 跑 `route_lint.py lint` + `power_copper.py --width-steps`（目标 **P0 = 0 且 14 项百分制得分 ≥ 75**，未达标逐项列出扣分点与保留依据）。

## 局部补铜与机械布局

- 从顶底层实际铜面筛查大片空区，覆盖模组和卡座投影。扣除已有焊盘（含裸露地焊盘）、走线、板槽、安装孔、天线净空及封装禁布区，再检查另一层是否有连续接地铜面、两面孔环和钻孔是否满足净距。符合条件时沿用项目尺寸设置 GND 缝合过孔。
- 重铺、保存重开后逐孔核对两层实际铜面、目标空区的局部增铜和到主地网的物理连通。无改善时定位禁布、间距、已有铜或对层缺铜，调整落点或撤回无效孔。整板铜面积变化仅作辅助证据。
- 边缘操作件分别量壳体、拨柄和固定脚／电气脚到成品板边的距离，用外壳开口、行程和装配公差确定伸出量。移动通孔器件后检查两层已有走线，按固定脚、相邻铜线及位置归并 DRC 报错。
- 利用卡座下方空间前，按所选封装剖面核对底部净高、金属壳和插拔行程，对照拟放器件最大装配高度及余量。截图标注用于定位，坐标、孔径、线宽与机械尺寸取本工程实测或规格。

## 个人 PCB 丝印习惯

板面文字默认只保留有助于识别和使用外设的名称，如 BAT、TF、SPK。常规器件位号在顶、底丝印层默认隐藏，保留器件自身的位号以及装配图、BOM 和贴片坐标中的对应关系。必要的极性、方向或防误插标识按实际器件保留。多版本共板按装配表画简短空贴框；摆位变化后逐位号检查，框内覆盖对应版本空贴件，共用件留在框外。局部改板时保持本次范围外的既有丝印；整板出图时核对顶底丝印 Gerber，确认实际印出的名称、标识和位号例外。

## 硬性边界

- **启动核对**：先查客户端「全在线」标记、运行 `easyeda health` 与 `easyeda doc ls` 核对目标工程、PCB 文档与窗口 ID；向已有板导入原理图变更前先核对变更清单与版本。
- **数据同版与私有目录**：每次采集/导出使用项目私有 `$RUN` 新目录，不覆写旧快照；原生 3D OBJ、DRC 与 Gerber 预检均严格校验与 `board.json` 的哈希同版性。
- **摆位与丝印安全**：写回保留原顶底面，只允许 90° 旋转，避开安装孔、禁布区与通孔两面干涉；写回及保存重开后仅 `silkText.status=clear` 才算可见丝印框检查通过，整板交付还需叠看顶底丝印制造层（`silkGraphics`）。
- **报告区分边界**：对外汇报必须明确区分浏览器试摆、客户端持久化（`save → reload → readback`）、原生 `pcb drc` 与双层板制造文件（`fab_preflight`）四者的各自验收范围。

## 八大场景与操作入口（详规按需读 [操作细则](references/procedures.md)）

| 场景 | 核心命令（在 `$RUN` 私有输出目录运行，详参按章节读取） | 目标产物 |
| --- | --- | --- |
| **1. 2D/3D 布局预览与概念试排** | 未建 PCB 概念试排：`make_layout_project.py <project.json>`（`assets/layout-planner.html` 3D 卫星轨道）；已有 PCB：`easyeda pcb dump --include-copper --out "$RUN/board.json"` → `auto_constraints.py` → `preview.py` | 概念 3D 卫星环绕试排 / 实板交互 `layout.html`、丝印重叠高亮与候选 JSON（[§1](references/procedures.md#1-从-pcb-打开-2d3d-html-预览)） |
| **2. 立创原生 3D 装配** | `easyeda pcb export-3d --format obj --model-mode Parts ...` → `preview.py --native-3d "$RUN/models"` | 真实器件 OBJ 3D 装配与外壳干涉检查（[§2](references/procedures.md#2-查看立创原生-3d-装配)） |
| **3. 局部走线与原生 DRC** | `preview.py --routes` / `easyeda pcb routability` / `pcb layout simulate --spread` / `pcb plan-apply` / `pcb route-diagnose` / `online_copper.py` + `verify_route_copper.py` | 焊盘逃逸体检、候选净距报告、对账写铜、原生 DRC 焊盘定位（[§3–4](references/procedures.md#3-局部候选走线预览与实铜写入)） |
| **4. 写回选中摆位** | `writeback.py plan ...` → `writeback.py apply --selected-sha256 ... --evidence-dir "$RUN/apply"` | 逐件持久化、`save → reload → readback`、`silkText.status=clear`（[§6](references/procedures.md#6-写回选中的摆位plan-apply)） |
| **5. 双层板制造预检** | `uv run --no-project --python 3.12 --with-requirements requirements-fab.txt python scripts/fab_preflight.py capture\|verify ...` | `fab/review.html`、Gerber/钻孔/贴片坐标、`silkGraphics` 笔画交叠报告（[§5](references/procedures.md#5-双层板制造文件gerber-钻孔-贴片-丝印笔画预检)） |
| **6. 嘉立创工艺加价核查** | `python3 scripts/fab_rules.py show\|check ...`（内置 `assets/fab-profiles/jlcpcb.json`） | 判定经济/标准/加价/极限档位与降档省钱改法（[§7](references/procedures.md#7-嘉立创工艺档位与加价预警)） |
| **7. 代码化布线评分与铜皮核查** | `route_lint.py constraints\|order\|gate\|lint` / `route_fix.py --local` / `power_copper.py` / `length_match.py` / `uv run --with shapely ... copper_area_review.py` / `finish_lint.py` | 约束模板、9 档顺序、写入闸门、14 项百分制评分（P0=0 & ≥75）、135° 斜切修复与 RTW-11 反作弊（[§8](references/procedures.md#8-代码化布线评分铜皮反作弊与丝印习惯对齐)） |
| **8. 2D/3D 物理场验证器** | `easyeda project export --window ... --project-uuid ... --out "$RUN/project.epro2"` → 核对实板电源树 `$RUN/verify.json` → `python3 scripts/epro_to_verifier.py "$RUN/project.epro2" --verify-json "$RUN/verify.json" --name "<板名>" -o "$RUN/verifier.html"` | 离线 2D/3D `verifier.html`：暖色供电去程/冷色地回流、EMI 受扰/谐振、温升对比、真实铜皮 `VF-01…30`（[§9](references/procedures.md#9-2d3d-物理场验证器电流回流-emi-温升)） |

- **默认可视化开发闭环**：新板进 PCB 布局前优先用概念规划器（`layout-planner.html`）以 3D 卫星轨道试排主芯片与板框；已有 PCB 在摆位、改线或打样前，**默认联动生成并打开 `layout.html`（经 `auto_constraints.py` 自动绑定卫星）+ `verifier.html`（经 `epro_to_verifier.py` 一键直出 2D/3D 电流回流/EMI/温升）**，用可用的 Chromium 浏览器查看，经用户确认后再写回客户端。
- 需要模块约束、功耗预算或封装依据时，先读项目文档、实测和原厂资料，再将已确认条件带入预览。
- 用户说“改选中的这几个/这里”时，先运行 `easyeda selection --project <名>` 只读定位 `primitiveId`；删单条自由丝印用 `easyeda pcb silk-delete --id <id>`。
- 涉及 `constraints.json` 格式见 [约束示例](examples/synthetic-constraints.json)，布线约束 Schema/示例见 [constraints.schema.json](assets/routing/constraints.schema.json) 与 [constraints-example.json](assets/routing/constraints-example.json)，2L 升级阶梯与闸门格式见 [14-routing-practice.md](references/14-routing-practice.md) / [19-design-gate.md](references/19-design-gate.md)，离线五器件样板见 [synthetic-board.json](examples/synthetic-board.json)。
