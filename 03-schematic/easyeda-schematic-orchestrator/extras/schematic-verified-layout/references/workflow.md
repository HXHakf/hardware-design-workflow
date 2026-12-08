# 执行、文字测量与验收

每次先读 [现场复盘与恢复协议](live-recovery.md)：写前能力预检、同 C 号库身份消歧、
元数据重置文字位置、部分 Apply 恢复及属性 ID 重建后的语义对账，都是本流程的前置约束。

## 1. 确认能力和输入

先用 `LCEDA-Pro --help`、`doctor` 和 `session list` 读取版本和目标会话。用 `eso` 的显式 `--mode`、会话或本地副本及目标文件绑定工程与页，云工程同时核对分支。留存官方报告与同版图。以下以已授权半离线副本为例。

```sh
eso --mode half_offline --project-path "$PROJECT_FILE" native-read --target "$TARGET" --out "$RUN/before.json"
eso --mode half_offline --project-path "$PROJECT_FILE" native-export --target "$TARGET" --kind svg --out "$RUN/before.svg"
```

`eso collect` 另保存专用位号几何、完整属性，以及从同份 SVG 本地计算的图框和绘图区。已联网选型使用 `eso native-library` 绑定实际库器件。更多入口见[官方 CLI 迁移复验](../../../../../docs/official-cli-verification.md)。

新电路先查询精确器件/完整物理引脚及数据手册。需要在 EDA 内放置真实器件测量时，用独立的测量页并记录 `measurement-only`；仅放件且保持未连接，不将测量页当成完成的电路，也不覆盖用户工作页。没有测量时可继续做明确标记的离线探索。

目标源保留：组件稳定 ID、库身份、全部引脚、net/NC、模块归属、核心/外围/串联关系、direct 引脚组、作用域、阅读顺序及已授权姿态。Python 审计格式只是同一目标的派生视图，必须逐 pin 核对转换与 canonical 1.4 数据完全一致；禁止独立维护两份不同的电路。

## 2. 原生 SVG 全部文字

`designator-geometry` 只给位号；型号、参数、标签、自由文字、模块标题需要补测。

```text
python <skill>/scripts/measure_svg_text.py <run>/before.svg --transform a b c d e f --out <run>/text-measurement.json
```

矩阵将 SVG 根用户坐标变换到 EDA raw：`X=a*x+c*y+e; Y=b*x+d*y+f`。
先用 SVG 中能按 ID 对应的至少三个不共线现场引脚/导线端点校准。常见原生导图可能仅需 `1 0 0 -1 0 0`，但不能不核对就套用。保存校准点和原始文件 SHA-256；不得用文字 bbox 反推自己的校准正确。

脚本在新的临时 Chromium profile 中离线渲染静态 SVG，等待字体加载，使用 `getBBox()` 并合并父层 transform；保留每条文字的 ID、原文、字体和 bbox，不靠字数估宽。需要本机 Edge/Chrome/Chromium；可用 `--browser <absolute-path>` 指定。

输出的 `unverified` 不是成功豁免：

- 对照原生 EDA 导图确认字体和形态，字体替换要处理后重测。含 stroke/filter 的文字须补上实际占位；本脚本只测填充几何。
- `<path>/<use>` 字形、嵌入图像中的字不能由 `<text>` 枚举证明完整，保留未覆盖项。商标/图框内固定内容可明确归为装饰；工程标签不能静默排除。
- 根据对象 ID/官方属性关联建立 owner/type/page 映射，**不要按最近位置或字符串相等猜归属**。采集全部文字清单，然后分类：位号、参数/型号、网络标签、自由文字、图签、符号内部脚名/脚号。
- 所有需要避让的文字均进入障碍表；符号内部脚名/图签结构的合法包含关系用明确对象关联处理。网络标签与其自己的承载线允许交叠时只豁免那根线，不豁免同网所有导线。
- 一张 SVG 的文字不能当另一字体、另一内容、另一旋转姿态的测量。若无法取得某一项，覆盖状态为 `unverified`。

有 bbox 后按宽度/受限程度降序安排标签，枚举网格合法位置；每次先检查所有文字、引脚出口、符号和线路，再接受移动。参数文字的碰撞不能靠隐藏显示来消除。若现有求解器不能接收这些障碍，增加外围间距/标签通道等源约束并重算，或扩展算法后测试；不将检查失败的数据交给 Apply。

## 3. 计算与独立审计

优先复用安装态支持的：

```text
easyeda sch lib-layout --from <run>/layout-input.json --out <run>/composition.json
easyeda sch layout-plan --help
easyeda sch layout-sheet-plan --help
easyeda sch compose --help
```

模板表达“核心、外围、端口、直连组和相对方向”；模块内部由实测几何计算。每个模块必须有独立框与标题（落成 `scene.moduleFrames`），模块之间只走标签/netport，框间留 ≥4g 空带；跨模块的连续导线是结构错误，不是风格问题。重复模块可参数化复制并重新分配 ID/ref/net，不能复制保留同名本地信号造成误连。模块装箱按整套合法几何平移（框与标题随块移动）；搜索过程固定枚举顺序、种子和预算。

页边界必须来自真实绘图区和图签；估算 A4 内缩边界仅作候选探索。多页保持标签作用域/层级含义；本附加检查器仅支持 global/page 两种简单作用域，层级端口/总线先用 canonical 和官方网表展开验证，不能强行改成 global。

目标、候选及原始测量保持独立：检查器从几何重建物理线岛，再按合法标签建立逻辑网络；分别核对 short/open/direct/NC。对生成器的新能力至少加入：正确例、删线、异网 T/端点接触、同名标签替代 direct、文字碰线、漏脚/漏测、平移保持不变量和预算耗尽反例。

本包的 Python 示例演示单个小电路参数化计算和独立验错。通用自动路由、有限搜索、多模块装箱由 easyeda-agent 工具执行；本包没有重新实现它们，更没有证明其任意复杂图的成功率。

## 4. 落图与持久化

1. 保存完整候选和新鲜 `before`。现有相同器件重排沿用本轮实例证明及 `eso prepare --revision-of`，连接变化按精确范围声明。
2. `eso prepare` 使用本地编译与 dry-run 产出绑定目标的队列。 `eso execute --verify` 逐步检查官方业务回执，在本地副本保存并打开新会话。
3. 逐页对照原生器件身份、物理脚 net/NC、导线几何、原生 DRC 与导出回执。用 `eso native-export --kind netlist` 取得原始 .enet，按 `netlist_diff.py --enet ... --expect ...` 对账冻结意图。
4. `readability_audit.py --target ... --scene ... --out ... --strict` 执行门 A。用新会话导出的原生 SVG/PNG 执行门 B，按图复核流向、锚点、模块归属和绕行。全部文字、可读性和保存重开仍是独立交付条件。[可读性门](readability-gate.md)
5. 业务失败或超时时用 `eso diagnose --live` 核对实际目标状态和已完成段，然后重新生成差异。保留原失败文件和日志。证实保存及持久化后才关闭为本轮创建的会话。

修复只改目标副本、测量或生成器，留存失败证据后重新生成。不要修改快照、SVG、journal 或生成队列来使报告变绿。边界清晰的局部修改可增量完成上述流程，不需要重新询问已授权动作。
