# 离线合成样板

- `synthetic-board.json` 和 `synthetic-constraints.json` 用于 PCB 布局预览。
- `synthetic-board-pack.json` 将同一合成样板的板框、位号和焊盘从 mil 转成 mm，用于物理场预览。示例没有原生铜皮数据。
- `synthetic-verify.json` 提供教学用的电源源端、负载与环境参数。
- `synthetic-plan.json` 是独立的走线检查样例，包含两端焊盘和一条 45° 转折路径。

示例用于验证文件格式、预览与检查器行为。物理场页面中的示例值是估算，现场验证需要同一版原生采集、实际工况和样机数据。
