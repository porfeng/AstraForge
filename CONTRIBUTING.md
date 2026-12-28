# 验证与贡献 / Contributing

## 提交问题

请说明操作系统、Blender 或 Python 版本、最短复现步骤、预期值与实际值。优先提供合成样件。请勿上传个人模型、未授权原画、输入网格的标记页或含个人路径的完整日志。先确认自己有权按本仓库的 [GPL-3.0-or-later](LICENSE) 贡献相关内容。

Please include the OS, Blender or Python version, smallest reproduction and expected versus observed behavior. Use synthetic fixtures. Keep private assets, generated local inspection pages and personal paths out of issues and changes.

## 测试命令 / Test commands

From the repository root with the listed Python dependencies installed, use a regular interpreter with assertions enabled. Node.js is needed only for the second command. The Blender tests expect a local executable called `blender` or its full path. Use fresh directories for generated data.

~~~sh
python -m unittest discover -s tests -p "test_*.py" -v
python tests/check_web.py
python examples/compare_solvers.py
python tests/check_blender.py blender
python ViewForm/tests/test_core.py
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P ViewForm/tests/blender_rig.py
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P ViewForm/tests/blender_ui.py
python ViewForm/pack.py
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P ViewForm/examples/make_demo.py -- test-mask.blend
python ViewForm/tests/isolated_install.py blender ViewForm/dist/ViewForm-0.1.1.zip test-mask.blend
~~~

- `test_workflow.py` 检查几何身份、投影、接缝、曲线、法线、深度、文件保护和比例参数。
- `check_web.py` 比较 JS 与 Python 的权重核。`web/index.html` 还需手测拖动、慢转时切换中英文、复位、眨眼、不同分辨率和无 WebGL 2 的提示。
- `check_blender.py` 在临时目录生成网格、引导线和测试骨架，运行导出、修形、回写及重新打开。测试覆盖已有表情保护、过期报告拒绝、拓扑变更拒绝、六个骨架动作和原文件校验。
- ViewForm 在独立测试配置中安装。`blender_ui.py` 测试操作符和数据，无法代替对真实角色表演的人工审阅。
- `pack.py` 只收录列出的源文件。同名输出内容不符时会拒绝覆盖。使用干净副本构建新包，保留安装 ZIP 和配套源码。

## Changes

Keep Blender-only imports out of the numerical path. Add a failing synthetic example for each bug. Test the headless and browser paths for shared calculations. A change to a shape, color or rig should include matching angles for comparison. Document the untested cases. Keep generated model data out of commits.
