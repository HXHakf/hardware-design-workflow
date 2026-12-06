# 硬件设计工作流入口

按 [README 的五阶段表](README.md#五阶段) 进入，先核对工程版本、用户的阶段目标和可用依赖。五阶段 Skill 既可通过本仓库读取，也可安装到宿主。短入口见 [hardware-design-workflow](skills/hardware-design-workflow/SKILL.md)。

现场原理图／PCB 操作走用户授权的 EasyEDA Pro 桌面会话。写入前确认目标、许可和可回退版本，写后保存重开并回读。代码验证优先使用离线合成测试数据。将实际工程、下载原厂资料及输出保存到独立项目目录。
