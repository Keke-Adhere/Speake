$ErrorActionPreference = 'Stop'
$taskRoot = $PSScriptRoot
$python = Join-Path (Split-Path $taskRoot -Parent) 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw '需要现有 z_过程文件/venv，或修改 $python 为具有 requirements.txt 依赖的 Python。' }
Set-Location -LiteralPath $taskRoot
$env:PYTHONUTF8 = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_FONT_DPI = '96'
$env:QT_SCALE_FACTOR = '1'
& $python 'src/main.py' '--speake-test'
if ($LASTEXITCODE -ne 0) { throw 'Speake 原生工作流验证未通过。' }
& $python 'src/main.py' '--worksheet-test'
if ($LASTEXITCODE -ne 0) { throw '工作表验证未通过。' }
& $python 'src/main.py' '--practical-test'
if ($LASTEXITCODE -ne 0) { throw '交互与追踪验证未通过。' }
& $python 'src/main.py' '--workflow-test'
if ($LASTEXITCODE -ne 0) { throw '导入与表格验证未通过。' }
& $python 'src/main.py' '--tracking-test'
if ($LASTEXITCODE -ne 0) { throw '追踪序列验证未通过。' }
& $python 'src/main.py' '--guided-test'
if ($LASTEXITCODE -ne 0) { throw '引导线三步流程验证未通过。' }
& $python 'src/main.py' '--order-test'
if ($LASTEXITCODE -ne 0) { throw '共享排序与轨迹锁定验证未通过。' }
& $python 'src/main.py' '--toolbar-test'
if ($LASTEXITCODE -ne 0) { throw '工具条、视区平移与追踪显示样式验证未通过。' }
& $python 'src/main.py' '--fit-workspace-test'
if ($LASTEXITCODE -ne 0) { throw '拟合、参数锁定与参考峰位导入验证未通过。' }
& $python 'prepare_release.py'
if ($LASTEXITCODE -ne 0) { throw '发布资料准备失败。' }
$env:PYINSTALLER_CONFIG_DIR = Join-Path $taskRoot 'build_config'
$env:MPLCONFIGDIR = Join-Path $taskRoot 'mpl_cache'
& $python -m PyInstaller '--noconfirm' '--workpath' (Join-Path $taskRoot 'build_toolbar_verified') '--distpath' (Join-Path $taskRoot 'release_toolbar') 'Speake_1.0.0.spec'
if ($LASTEXITCODE -ne 0) { throw '构建未通过。' }
