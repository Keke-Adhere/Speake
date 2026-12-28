# 从源码运行、测试与构建

对应 Speake 1.0.0。Windows x64 构建使用 Python 3.10.4；锁定依赖见源码根目录的 `requirements.txt`。

## 对应源码

仓库中的 `src/` 为应用源码，`tests/` 为回归测试，`manual/` 为内嵌帮助，`docs/` 和 `assets/` 为文档与配图。Release 另附 `Speake_1.0.0_source.zip`；便携包中的 `源代码与构建说明.zip` 与其一致。见[对应源码说明](SOURCE_DOWNLOADS.md)。

## 建立环境并运行

以下命令在仓库或源码解压后的根目录执行。Build.ps1 默认使用相邻父目录中的 `venv`：

```powershell
py -3.10 -m venv ..\venv
..\venv\Scripts\python.exe -m pip install -r .\requirements.txt
..\venv\Scripts\python.exe .\src\main.py
```

Windows 便携版无需另外安装 Python。依赖清单也包含测试和构建工具。

## 回归和流程检查

仍在源码根目录执行：

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
..\venv\Scripts\python.exe verification/run_isolated_tests.py
..\venv\Scripts\python.exe src/main.py --speake-test
..\venv\Scripts\python.exe src/main.py --worksheet-test
..\venv\Scripts\python.exe src/main.py --practical-test
..\venv\Scripts\python.exe src/main.py --workflow-test
..\venv\Scripts\python.exe src/main.py --tracking-test
..\venv\Scripts\python.exe src/main.py --guided-test
..\venv\Scripts\python.exe src/main.py --order-test
..\venv\Scripts\python.exe src/main.py --toolbar-test
..\venv\Scripts\python.exe src/main.py --fit-workspace-test
```

交互运行前恢复窗口显示：

```powershell
Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
..\venv\Scripts\python.exe .\src\main.py
```

完整回归按模块启动独立 Qt 进程，显式管理 QApplication 的释放；不能将隔离进程通过等同于所有长期单进程压力测试通过。回归报告在 `verification/`，流程检查报告在 `runtime/`；检查使用合成数据。

## 打包

```powershell
.\Build.ps1
```

脚本先执行九组源码流程检查、生成离线帮助，再用 PyInstaller 构建。暂存产物位于 `release_toolbar/Speake_1.0.0`，构建工作目录为 `build_toolbar_verified`，不会直接覆盖现有正式发布目录。

保留 `Speake_1.0.0.spec` 的 SVG/PDF 后端、工具栏 SVG、Qt SVG 图标插件、APP 图标和帮助资源；便携包必须完整携带 `_internal`。应用源码或构建配置更改后应重新构建，并用同一最终 EXE 复验。显示缩放按 100%、150%、200% 分别检查；当前结果见[验证记录](VERIFICATION.md)。

## 数据约定

- 科学数据、显示偏移、粗略标记与实际寻峰结果分别保存。
- 移除坏点只将工作 Y 置空，保留 X 和行数；计算跳过空值。
- 谱线、表列和图件使用固定 ID，显示字母与排列位置可变。
- 仅原始数据提供共享顺序调整；图件和结果按谱线身份跟随。
- 两种追踪方法保留独立草稿和结果；确认关联当前结果表。
- 实时结果表与独立快照分开，快照不随后续轨迹编辑回写。
- 保留[第三方声明](THIRD_PARTY_NOTICES.md)及许可文本；不提交用户项目、实验数据和运行缓存。

## 已知范围

完整 Excel 公式语法、任意双向链式表编辑与第一性原理专用文件比对不属于本版承诺。Voigt 使用高斯／洛伦兹混合近似。长期单进程 Qt 清理问题仍保留在验证范围说明中。
