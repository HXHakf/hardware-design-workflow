# 嘉立创硬件设计

按当前项目和委托终点推进。可从任一入口接手，也可回到上游调整方案。不要求固定顺序、多份方案、通用知识卡或统一分数。自行选择方法，用当前工程测量、器件原厂要求、实际工况和工艺验证设计。

[需求](01-requirements/easyeda-hardware-requirements/SKILL.md) · [选型](02-part-selection/schematic-part-selection/SKILL.md) · [原理图](03-schematic/easyeda-schematic-orchestrator/SKILL.md) · [布局预览](04-pcb-html-preview/easyeda-pcb-preview/SKILL.md) · [PCB 与制造核对](05-pcb-layout/easyeda-pcb-layout/SKILL.md)

## 人的决定

- 核心型号、封装、产品取舍按原委托确认。板料与外设分列，按采购批量核实起订、装配、运费和待报价项。原理图保存重开后，从全部图页核对同版 BOM 与网表。本人确认该版成本后才转板、同步、试排、画板框或铺铜。已有 PCB 的只读核对按原范围进行。
- **先展示实际布局，等本人明确同意按该版布线。** 核对接口、板面、安装孔、外壳和关键风险。[布局决定](05-pcb-layout/easyeda-pcb-layout/SKILL.md#布线前停下)绑定本版摆位、焊盘网络和叠层。选中摆位不代表同意布线。默认逐段规划，自动布线需明确委托。
- 已确认且未改变的事项沿用。改动影响成本或布局时，只提交对应差异重审。丝印或走线变化不重复审摆位。采购、打样和量产另行放行。

## 工程事实

用桌面官方 LCEDA-Pro。核对模式、账号、工程、Board、图页、分支和授权。保护已有编辑和手工修改。原生写入后保存重开、独立回读。个人默认在线工程按[在线入口](03-schematic/easyeda-schematic-orchestrator/references/online-design.md)处理。

给人看变化和待决问题，工具复查整板。预览、原生 DRC、制造文件与实测分开，不把缺测当通过。记录工程版本、决定出处、关键取舍、实测与返工原因。项目原件和现场数据放私有运行目录，仓库只用合成测试。
