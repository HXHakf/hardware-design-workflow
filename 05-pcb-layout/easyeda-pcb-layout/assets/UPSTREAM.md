# 预览器来源

页面布局、交互、规则评估、卫星贴放、拥挤度估算和三维视图基于 [donghuixin/low-power-iot-hardware-design 的 layout-planner](https://github.com/donghuixin/low-power-iot-hardware-design/tree/4fff957e5804de1078efa64dd1fb8edc8e7f66cc/assets/layout-planner)，版本固定在 `4fff957e5804de1078efa64dd1fb8edc8e7f66cc`。原许可见 [UPSTREAM-LICENSE](UPSTREAM-LICENSE)。

本地适配读取嘉立创 EDA 专业版快照，在源板框内移动真实位号，显示铜焊盘、安装面和网络连接，并导出候选坐标。模型从快照起步，源码位于 `js/`。只需运行上级目录的项目生成流程即可得到单文件离线页面。

物理场验证器 `layout-verifier.html` 与 PCB 归档读取和项目校验逻辑源自同仓库的 `3b04fb20e1d52e23682a7ffae6347ec6d31f7cbe`，按 MIT 许可随包分发。转换入口将板级数据和工况嵌入同一个离线页面。

三维渲染沿用该版本随附的 [Three.js](https://github.com/mrdoob/three.js/tree/r170) r170。本地副本和 MIT 许可位于 [vendor](vendor/)。生成的 HTML 内嵌两份许可。
