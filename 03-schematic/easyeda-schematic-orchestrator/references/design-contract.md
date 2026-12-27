# 用户确认与内部版本

contract 同时生成机器 JSON 和中文 .md 确认页。用户看到功能、型号/封装、供电、接口、
默认假设、约束、执行范围与验收项；Agent 内部管理 SHA256，不要求用户复制长哈希。

确实收到用户对该版本的确认后，Agent 才调用 confirm 记录已发生的确认。
记录不是身份认证或数字签名。供电、型号、功能、默认选择或目标 UUID 改变时旧确认失效。
一般布局取舍在同一授权范围内完成，不反复询问同一版本。

“只做方案/预览”可以产出草稿，不能由此进入 stage/execute。开发工作流时同样不生成真人 approval。

## 芯片落图前的确认

- 先核对用途和使用条件。所有核心 IC、含 IC 模块、关键保护器件及用户指定料，列出完整订货型号、封装和决定出处。同一条件下的明确决定直接沿用。新增保护功能先比较保护能力和同采购量的每板成本，包括专属外围与贴片附加费。报价写明来源、数量档、日期，缺价不承诺达标。
- 在已有委托内，普通辅助 IC 和可替代件由助手按工况选择，列出位号、型号、封装、库料号、成本、依据和风险，随同版设计集中确认。改变供电、接口、保护能力、装配、预算硬条件或原有决定时，给出影响和建议，只请用户决定变化的部分。已否决的料号移出待写清单。
- “你定”“帮我选”在所指范围内启动查证。用 `update` 将待选角色落实为实际型号，保留功能需求，复跑 `assess`。不能把委托语填成型号、删掉待选功能或替用户确认。BOM、手册和符号库逐件复核，独立审阅通过后展示完整版本。只有实际得到同版确认才运行 `confirm`。
- 逐位号比对实物身份、批准清单和库绑定，恢复和模板同样核对。有适用范围冲突的部分继续离线处理，已明确且独立的部分可以推进。

## 全在线个人页授权

`eso-online contract` 使用 `--online-write-ref`、`--board-uuid` 和 `--pcb-uuid` 绑定个人默认版本。输出 `approved-personal-page` 的合同草案，仍需实际确认。此入口不接受本地路径、现有窗口或显式分支。详见[全在线工程范围、窗口复核和 PCB 成本交接](online-design.md)。

## 本地页授权

使用授权的本地 `ESO-TEST-*` 空白页时沿用原入口。普通名称仅开放给具备 v1 设计依据和独立审阅的新设计。先从用户原话核实确实允许写该本地文件和页，检查工程名、工程 UUID 和图页 UUID，记录决定出处。`requirements.target_project` 必须与目标名一致。`target.json` 只列 `project_name`、`project_uuid`、`document_uuid`。以实际 `offline` 或 `half_offline` 模式执行，运行目录使用新文件名。

```sh
eso --mode "$MODE" --project-path "$PROJECT_FILE" contract "$RUN/requirements.json"   --target "$RUN/target.json" --local-write-ref "$DECISION_REF" --out "$RUN/contract.json"
```

`PROJECT_FILE` 为存在的本地 `.eprj3`。`DECISION_REF` 指向真实消息、原事项或授权原件，例如可追溯的 `chat:` 引用或绝对路径。脚本只校验引用形式，宿主核对原话、范围和对象。此命令仅生成待确认版本。核对中文确认页与现有决定，确认确实覆盖本版后再登记。文件、模式和页绑定在契约内，后续现场操作沿用同一模式、绝对路径和目标。

从新建且由本次工具持有的本地会话开始。首次放置要求空白页，后续只改已证明确属本轮的对象。已有用户会话、在线分支、非空未知内容及证据不一致均保持只读。出现占用或中断先查现场，避免覆盖和重试。每次关键保存后重开、回读并独立验收。没有实测证据时写清离线范围。

## 应用电路依据与调整记录

宿主在生成设计确认前，把所选模块、手册版本、应用电路的章节／页码／图号及调整摘要写入现有
`requirements.constraints`，随契约进入确认页。资料哈希和定位复用已有资料记录。
计划的 `evidence` 中用 `url` 与 `section` 保留原始资料和图页定位，`notes` 记录具体调整、保留或省略的外围及理由。

用户确认页展示本次采用的官方应用电路和关键改动，包含与需求有关的接口、电源、参数及已有模块外围。
读取手册和生成基线沿用[官方手册与应用电路](input-and-questions.md#官方手册与应用电路)。

## 新设计依据及独立电气审阅

`requirements.design_review` 保存 `policy_version`、`status`、`design`、`review` 和可选 `search_paths`。
`status` 可取 `pending` 或 `analyzed`，ready 根据实际资料与逐项审阅重新计算。
`design` 和 `review` 都是包含 `path`、`sha256` 的文件记录。
`contract.design_evidence` 固定 `policy_version`、这两项文件记录及 `electrical_intent_sha256`。
旧输入保持原先规则，核验返回 `review_mode = legacy`。孤立标记或旧新证据混用会拒绝。

私有设计文件的必填字段如下。

- `policy_version`、`requirements_sha256`、`function`、`operating_conditions`、`author_context_id`。
- `applicability` 为 `power`、`load`、`interfaces`、`assembly` 各保存 `applicable`、`reason`、`decision`。
- `assembly` 保存 `method`、`passive_package`，`passive_component_ids` 必须完整列出 R、RN、C、CP、L、FB 位号的被动件，无此类器件时明确使用空数组。
  被动件例外使用 `package_exceptions`，每项保存 `component_id/package/reason/source_ids`，随独立审阅和集中确认展示。
- `electrical_intent` 由 `electrical_intent(plan)` 生成，包含 `components`、`modules`、`nets`、`primary_paths`。
  components 保留 `id/ref/query/role/module/pins/attach`，modules 保留 `id/core_ref`。
- `sources` 每项保存 `id/path/sha256/url/section`，以原始文件内容及章节定位查证。
- `selections` 每项保存 `role/model/package/component_ids/source_ids/pinout_section/application_section/required_capabilities/capabilities`。
  功能能力必须覆盖所需能力，例如湿度采集必须声明并查证湿度能力。
  料表封装与库封装名称不同时，可用已核实的 `footprint_uuid` 或 `footprint_name` 表达对应关系。供应商另有明确别名时可沿用已核实的 `supplier_footprint`。对应关系随选型证据审阅，首转、预览和写回沿用同一份记录。仅名称相似或引脚数相同不足以证明等效。
- `required_parts` 每项保存 `role/component_ids/source_ids`。外接件可另加 `external_parts`，每项为 `model/package`。
- `defaults` 每项保存 `field/value/reason/depends_on/source_ids`，无默认值时使用空数组。
- `bom` 每项保存 `model/package/quantity/component_ids/source_ids/quote`。外接件使用空 component_ids 并声明 `external = true`。
  quote 未知时使用 null，已知时保存 `unit_price/purchase_quantity/tier_quantity/currency/queried_at/source_id`。
- `build_quantity` 为采购套数，`calculations` 保存电气计算、限值或不适用理由。
  可选 `binding_budget` 使用 `amount/currency`，`complete_cost_comparison` 为布尔值。

独立审阅由宿主实际调用另一上下文完成，向审阅者提供设计文件及原始来源。私有审阅文件使用以下字段。

- `policy_version = 1`、`subject_sha256 = review_subject(design)`。
- `reviewer` 保存 `id/context_id/independent`，上下文须区别于设计文件的 author_context_id。
- `invocation` 保存调用记录文件的 `path/sha256`。调用记录保存 `reviewer_id/context_id/author_context_id/subject_sha256/request/response`。
- `checks` 逐项保存 `id/status/conclusion/source_ids`，覆盖 `requirements/selection/pinout/peripherals/electrical/bom`，全部 closed。
- `issues` 通过时为空数组。有待解决问题时继续修订并重新审阅。

程序核对调用记录、身份声明、资料摘要、检查覆盖与关闭状态。宿主负责真实独立调用及原文审阅。
中文确认页展示功能模块、供电与接口、装配、选型、完整 BOM 成本状态、主路径、来源及假设。
独立电气审阅通过后集中取得一次用户确认，`plan` 再补入最终契约摘要。

`validate_design_evidence(contract, plan=None)` 可在任意阶段重核证据。
`eso design-evidence-check contract.json --plan plan.json --search-path <directory>` 提供只读 CLI 入口。
原路径缺失时可在明确指定目录的直接文件中按摘要重新定位。当前原文件内容变化会使待确认设计证据失效。
`stage` 和 `prepare` 在依赖写入前将文件原字节原子固定为运行目录的 `design-evidence--<sha256>`，并重核摘要。
这些文件进入 stage 记录或 bundle。历史核验优先使用指定运行目录中的固定副本，源文件后续变化与固定副本被篡改分别处理。
固定副本的核验失败会拒绝后续操作。

坐标、模块标题与 drawing_groups 变化保留电气确认。型号、物理脚、net/NC、功能归属、外围附件或主路径变化要求重新审阅。

新策略同时使用知识库时，固定清单自动包含全部知识库器件及组合控制器的手册。历史核验按 evidence_root 中的内容摘要读取固定副本，材料记录及撤回状态继续核验。契约生成和确认前，审阅意图须与有界知识库或组合计划的电气拓扑一致。

## 同版成本复核

选型阶段按方案估价。转板前，保存并重开原理图，从全部图页导出当前 BOM 和 `.enet`。逐项核对位号、完整型号、封装、用量和不贴件。板上物料按订货号合并同款，外接成品和线束单列，随套装附送的附件只计一次。记录批量、币种、询价时间、报价来源、预算范围及未核项。

同一立创订货号写在板料行的 `lcsc` 字段。工具按 C 号合并位号后计算一次起订量、购买倍数和余料，`items[].source_rows` 指向原始 BOM 行（从 0 起）。没有明确 C 号、只有相同型号或属于外接套件的行保留独立。合并后价格、来源、阶梯或数量依据不一致时，`missing_quotes` 列出待核项目，其他已知金额仍可使用。按合并实购量更新报价再比较预算。

`quote.minimum_order_quantity` 和 `quote.order_multiple` 分别表示起订量和购买倍数，省略时均为 1。实际购买量先满足净用量和起订量，再向上取整到购买倍数。`purchase_quantity` 必须与计算结果一致，`tier_quantity` 不能高于实购量。比如 10 套各用 1 件，起订 11 件，5 件一包，需买 15 件，余 5 件。单价 0.10 元时每套净耗 0.10 元，实购分摊 0.15 元。

`batch_fees` 可列裸板、贴片、校准、测试和运费等整批金额。每个 `category` 只列一次，已知项填写 `amount`、`currency`、`queried_at` 和 `source_id`，待询价项填写 `amount: null`。金额以整批为单位，`binding_budget` 也按整批核对。比较多个设计时，套数、币种和费用类别必须一致。仅列物料时，结果只代表物料范围。

```sh
eso design-evidence-check contract.json --plan plan.json --bom bom.tsv --netlist design.enet
```

结果里，`subtotals` 分列板料、外设和其他费用，`items` 列实购与余量，`known_net_per_unit` 为每套净用料，`known_allocated_per_unit` 含实购余量和已列费用，`known_subtotal` 为已知整批金额。不同币种分开列。`complete` 只表示所列条目均有报价。检查 `missing_quotes`，缺价不能按零元计。约束预算或完整成本比较要求所列报价齐全。

`cost_basis.sha256` 绑定导出文件、批量、BOM 报价、费用和预算。可传 `--previous-cost-basis` 加上原摘要检测变化。工具只比对文件与核价输入，器件是否与图纸一致仍需逐行核对，用户是否同意须查原任务。原理图保存重开后提交本版成本，等用户明确确认再转板、试排、布局和布线。记录确认出处、范围和金额。只是文件格式或图面变化时，核对内容及成本未变即可沿用原确认。换料或批量、价格、工艺变化影响费用时先重报差额。成本确认不授权采购、投板或生产。
