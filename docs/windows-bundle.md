# Windows x64 发行构建与验收

以下操作仅在发行机执行。客户环境使用 [Windows 离线操作手册](../README_WINDOWS.txt)。

1. 在有 Git、Python 3.12+ 和 pip 的构建机上准备代码。仅前端源文件变化时才需在联网开发机执行前端测试与构建，并一起提交 frontend/dist 的新增和删除。
2. 提交所有待发代码。脚本从 Git HEAD 取白名单内的文件，不读取未提交的改动。除 mini-mall 外不收集其他数据集。不要把任何客户材料放进受版本控制的商城目录。
3. 首次执行下列第一条命令下载锁定依赖。缓存齐备后，第二条命令可在断网的发行机重建。可用 --cache 和 --output-dir 指定位置。

~~~sh
python tools/build_windows_bundle.py
python tools/build_windows_bundle.py --offline
~~~

脚本生成 Scene_completion_v2.zip 与 Scene_completion_v2-win64-offline.zip，打印源码提交和文件摘要。便携版增加 runtime/python、wheels 和 PORTABLE.json。对照 PORTABLE.json 的摘要可判断不同构建机打出的便携版内容是否一致。ZIP 压缩字节可能随构建环境不同。

## 依赖与边界

- Python 取自 python.org 的 CPython 3.12.10 Windows x64 embeddable ZIP，构建脚本固定其 SHA-256。保留官方许可。python312._pth 按运行时相对位置加入项目根目录和随包依赖。
- requirements-windows.lock 固定全部 wheel 版本与字节摘要。用 pip download 指定 win_amd64、cp312、3.12 和 only-binary。单独按 Windows 环境标记校验 requirements-workbench.txt、pytest、httpx2、PyYAML 及传递依赖，避免漏收仅 Windows 需要的 colorama。
- 当前锁定的 wheel 都直接展开到 site-packages。构建和恢复使用相同的解包逻辑，拒绝需单独安装的 .data 目录、重复文件和越界路径。使用 python -m 入口，无需 pip 或脚本启动器。
- 更新依赖时，在干净目录重新下载目标平台 wheel，核对来源和发行摘要，更新 lock，再运行完整构建和 Windows 测试。禁止把缓存、运行时、wheel、用户目录或发行 ZIP 加进 Git。
- 工作台和 Python 测试可离线运行。前端开发工具、浏览器自动化环境只在发行机维护。

## 验收

分支的 Windows 工作流检查解压后的原版文件，隔离 PATH 后调用自带 Python，实测依赖恢复、商城校验、工作台 HTTP 服务和 pytest。运行时只需回环地址，不从公网装包。正式发布以通过验收的同一提交打标签，上传两个 ZIP 到 GitHub Release。
