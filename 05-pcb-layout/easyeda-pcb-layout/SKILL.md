---
name: easyeda-pcb-layout
description: 嘉立创专业版原生 PCB 快照、布局审核、摆位写回、多层布线和通孔、重铺、DRC、Gerber 与装配检查。
---

# PCB 设计

按目标选择工具，自行决定布局、网络优先级和验证方法。[命令参考](references/pcb-commands.md)按需查。仅查错、比较或预览时直接读相应原件。只保存项目决定、工程差异、验证结果和必要证据。方案需要改动时可回到选型或原理图。

## 打开工程与试摆

先核对工程、Board、PCB、运行模式、权限及已有改动。原理图转板前等本人确认保存重开后同版 BOM、批量和费用。转板、试排及写回沿用该决定，同一费用不重问。工艺、层数和换料影响费用时重报差额。

显式在线分支按下面的入口。原理图交接时给预览和摆位写回都加同版 `--netlist`。人工约束优先，`--auto-constraints` 只提供建议。

```sh
python3 scripts/official_pcb.py snapshot --session "$SESSION_ID" --mode online \
  --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --branch-uuid "$BRANCH_UUID" --out "$RUN/board.json"
python3 scripts/preview.py --board "$RUN/board.json" --constraints "$RUN/constraints.json" --out "$RUN/preview"
```

个人默认全在线工程由专用窗口采集。保留已有编辑窗口。

```sh
python3 scripts/official_pcb.py snapshot --open-public-default --mode online \
  --project-name "$PROJECT_NAME" --project-uuid "$PROJECT_UUID" --doc-uuid "$PCB_UUID" --out "$RUN/board.json"
```

## 写回选中的摆位

先用源快照、同轮项目及用户选定的候选核对[写入范围](references/pcb-commands.md#写回选中的摆位)，保护已有铜和手工改动。原生写入后保存、重开、回读。需要加层时看[原生层序](references/pcb-commands.md#获取新鲜叠层)。适用的器件和工艺要求优先于[经验规则](references/pcb-design.md)。

## 布线前停下

展示当前真实布局、接口朝向、安装与插拔空间、风险和变化。按需附 3D。浏览器临时移动过的摆位要以实际写回的结果复核。**等本人明确同意按这版布线**。只选摆位、确认成本、委托整板均不授权布线。不要提前试走线、放布线过孔或铺铜。只读分析现有铜不受影响。

```sh
python3 scripts/preview.py --board "$RUN/board.json" --out "$RUN/review"
```

将 `review/layout.html` 展示给本人。取得本版布线决定后，核对原消息和范围。用该预览 `layout-review.json` 的 `basis`、实际消息引用和原话登记。记录只用于核对范围，不认证身份。无原决定时停下，不生成记录。

```sh
python3 scripts/layout_review.py record --preview "$RUN/review" --basis "$BASIS" --source "$SOURCE" --quote "$QUOTE"
```

如果用户简答“可以”，须确实是在答预览命令给出的单一布线问题。此时加 `--question "$QUESTION"` 传入带该版标识的实际原问题，保留用户原话。简答不包含自动布线许可。

同版分批复用决定，每批用新快照。板框、孔位、摆位、封装、焊盘网络、禁布区或叠层变化后只展示受影响的差异，再确认。仅改丝印或分批加线不重复审布局。可用 `layout_review.py diff 旧快照 新快照` 查全板变更。

## 按已审布局布线

默认由模型逐段规划，自动求解另需明确委托。层号用原生启用的信号层 ID，位置、线宽和孔径用 mil。只在受控副本或已核实的可写在线会话执行。

```sh
python3 scripts/online_copper.py --board "$RUN/board.json" --evidence-dir "$RUN/segment" \
  --layout-approval "$RUN/review/layout-approval.json" track --net "$NET" --layer "$LAYER" --width "$WIDTH" --x1 "$X1" --y1 "$Y1" --x2 "$X2" --y2 "$Y2"
```

[通孔、重铺和恢复](references/pcb-commands.md#将选中的局部走线写入客户端) · [可选的工程方案复核](references/19-design-gate.md) · [自动求解的边界](references/pcb-commands.md#在布局页试走局部网络)

## 打样前核对制造文件

比较局部改动并复验整板。保存重开，核对原生 DRC、[图板网络和实铜](references/revision-checks.md)、[装配、线宽和回流](references/pcb-quality.md)、[各层 Gerber 和钻孔](references/pcb-commands.md#打样前核对制造文件)。缺测标明未验证。评分仅供比较。工程验收、实物实测、投板、付款与量产分别授权。
