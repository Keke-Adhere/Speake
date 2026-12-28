# 第三方组件与说明

Speake 使用 Python 科学计算和桌面图形组件；当前锁定依赖包括 PyQt5／Qt5、Matplotlib、NumPy、SciPy、pandas、openpyxl、xlrd、Pillow，以及用于打包和测试的 PyInstaller、pytest。具体版本见对应源码包 `requirements.txt`。

发行包附带的[第三方依赖说明](THIRD_PARTY_LICENSES.txt)保留组件版权与许可文本。程序目录的 `第三方许可` 和运行库中还包含相应材料；发行时一并保留。Speake 原创应用代码由 Keke-Adhere（Zhouyiyang）设计和维护，按 [GNU GPLv3（GPL-3.0-only）](LICENSE) 发布；第三方组件保留各自的版权和许可。

项目保留先前 SpectraWorkbench 的加和、通用曲线、峰参数统计和 P–V 等模块。界面交互参考既有科学软件的操作习惯；本项目不以 Origin 的源码或组件作为所提供的应用源码。

Speake 的 GPLv3 授权已由软件作者明确选择；项目提供对应源码、构建材料、作者与版权说明。该选择不改变各依赖组件本身的许可。

随附依赖的版本与许可原文另见[第三方许可材料](docs/third_party/README.md)。
