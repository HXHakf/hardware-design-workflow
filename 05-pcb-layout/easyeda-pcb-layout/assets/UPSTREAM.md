# 预览器来源

页面布局、交互、规则评估、卫星贴放、拥挤度估算和三维视图基于 [donghuixin/low-power-iot-hardware-design 的 layout-planner](https://github.com/donghuixin/low-power-iot-hardware-design/tree/4fff957e5804de1078efa64dd1fb8edc8e7f66cc/assets/layout-planner)，版本固定在 `4fff957e5804de1078efa64dd1fb8edc8e7f66cc`。原许可见 [UPSTREAM-LICENSE](UPSTREAM-LICENSE)。

本地适配读取嘉立创 EDA 专业版快照，在源板框内移动真实位号，显示铜焊盘、安装面和网络连接，并导出候选坐标。模型从快照起步，源码位于 `js/`。只需运行上级目录的项目生成流程即可得到单文件离线页面。

概念试排页 `layout-planner.html`、物理场验证器 `layout-verifier.html`、PCB 归档读取和项目校验逻辑源自同仓库的 `3b04fb20e1d52e23682a7ffae6347ec6d31f7cbe`，按 MIT 许可随包分发。概念试排页内置 BLE IMU 示例，转换入口可嵌入自定义概念项目、板级数据和工况。

三维渲染沿用该版本随附的 [Three.js](https://github.com/mrdoob/three.js/tree/r170) r170。本地副本和 MIT 许可位于 [vendor](vendor/)。生成的 HTML 内嵌两份许可。

## PCB 方案与布线工具

阶段 05 引用了 Huixin（donghuixin）的 [low-power-iot-hardware-design](https://github.com/donghuixin/low-power-iot-hardware-design/tree/3b04fb20e1d52e23682a7ffae6347ec6d31f7cbe)，使用 [MIT 许可](UPSTREAM-LICENSE)。

- 上游脚本包括 `design_gate.py`、`route_lint.py`、`route_principles.py`、`route_fix.py`、`length_match.py`、`layout_lint.py`、`finish_lint.py`、`fab_rules.py`、`extract_copper.py`、`power_copper.py` 和 `copper_area_review.py`。随附工艺与网络规则示例见 `assets/fab-profiles/` 和 `assets/routing/`，工艺档案按文件内日期记录。
- 布线参考资料 16–19 沿用或改编自该项目。第 14 篇介绍本工作流的双层板局部复核步骤。本仓库增加按方案版本复用决定、按具体网络分批、检查计划和修复范围、核对报告与截图变更的逻辑及合成测试。编辑器会话和摆位写回仍用本仓库的嘉立创 EDA 专业版适配器。
