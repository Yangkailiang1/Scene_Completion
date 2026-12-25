Scene_completion_v2  |  Windows x64 内网便携版

一、首次启动

从 GitHub Release 取 Scene_completion_v2-win64-offline.zip，完整解压到可写的短路径，如 D:\SC\。
进入含 start_workbench.bat 的目录，双击该文件。看到服务已启动后，用浏览器打开 http://127.0.0.1:8765/ 。
服务只监听本机。保持窗口开启，使用 Ctrl+C 停止。不要在 ZIP 预览窗口直接运行。
无需管理员权限。严禁安装 Node、npm、系统 Python 或联网装包。不要执行 npm install 或 pip install。
Git 的 Source code 和 Scene_completion_v2.zip 不含 Windows 运行时，不能用于离线初始化。

二、给内网 Agent

在解压后的项目根目录执行以下 PowerShell 命令。所有文档和 Skill 示例中的 python 一律用包内
.\runtime\python\python.exe -X utf8 替代。不要调用系统 python、py，也不要依赖 PATH 或虚拟环境。

首次核对原始交付文件（修改代码前）
  .\start_workbench.bat --check
运行全部 Python 回归测试
  .\runtime\python\python.exe -X utf8 -m pytest -q
运行商城七步算法并计时
  .\runtime\python\python.exe -X utf8 -m observability.run run --input datasets/mini-mall/input --runs runs/mini-mall
验证某次运行（替换 RUN_ID）
  .\runtime\python\python.exe -X utf8 -m scene_completion.cli verify --input datasets/mini-mall/input --snapshot runs/mini-mall/RUN_ID
手动启动工作台或换端口
  .\runtime\python\python.exe -X utf8 -m workbench --port 8766

先阅读 skills/scene-input-mapping/SKILL.md 和 skills/scene-evaluation/SKILL.md。
各模块为明文 Python 源码，可直接调试。工作台代码改动后需重启。前端已经构建到 frontend/dist。
使用同目录辅助模块的独立脚本须自行加入脚本目录，示例见 datasets/mini-mall/tools/map_input.py。

三、离线恢复

包内已预装全部依赖。首次启动若缺失 site-packages 目录，会自动用 wheels 恢复。
若依赖损坏，先关闭工作台和其他包内 Python 进程，再执行
  .\start_workbench.bat --repair
该命令只重建 runtime\python\Lib\site-packages，不修改项目源码、业务数据或核验记录。
如果 wheels 或 Python 自身损坏，请从原 ZIP 解压到新目录。修改源码后 --check 会报告差异，正常启动无需通过原版文件校验。
若路径太长，请移至短目录。升级时保留原目录，先备份客户数据、运行快照、核验记录和导出文件。
