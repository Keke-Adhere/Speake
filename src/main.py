import os
import sys
from pathlib import Path
runtime=(Path(sys.executable).resolve().parent.parent/'z_过程文件'/'Speake_1.0.0_source'/'runtime' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]/'runtime')
runtime.mkdir(parents=True,exist_ok=True)
os.environ.setdefault('MPLCONFIGDIR',str(runtime/'matplotlib'))
os.environ.setdefault('QT_API','pyqt5')
os.environ.setdefault('QT_OPENGL','software')
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
log=(runtime/'运行日志.log').open('a',encoding='utf-8',buffering=1)
sys.stdout=sys.stderr=log
import faulthandler
faulthandler.enable(log)
print('开始启动',flush=True)
import PyQt5
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
QC.QCoreApplication.addLibraryPath(str(Path(PyQt5.__file__).resolve().parent/'Qt5'/'plugins'))
QG.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(QC.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
QC.QCoreApplication.setAttribute(QC.Qt.AA_EnableHighDpiScaling,True)
QC.QCoreApplication.setAttribute(QC.Qt.AA_UseHighDpiPixmaps,True)
QC.QCoreApplication.setAttribute(QC.Qt.AA_UseSoftwareOpenGL,True)
from spectra_workbench.speake import SpeakeWorkbench as Workbench,APP_STYLE,STYLE

def main():
    print('初始化 Qt',flush=True)
    if sys.platform=='win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Speake.Workbench.Ghost.1.0.0')
    app=QW.QApplication(sys.argv);app.setApplicationName('Speake');app.setApplicationVersion('1.0.0');app.setOrganizationName('Speake');app.setStyle('Fusion');app.setStyleSheet(APP_STYLE+STYLE)
    from PyQt5.QtGui import QFont
    app.setFont(QFont('Microsoft YaHei UI',9))
    print('构造主窗口',flush=True)
    window=Workbench()
    def exception_hook(kind,value,tb):
        import traceback
        report=''.join(traceback.format_exception(kind,value,tb))
        try:
            folder=runtime
            folder.mkdir(parents=True,exist_ok=True)
            with (folder/'errors.log').open('a',encoding='utf-8') as f:f.write(report+'\n')
        except OSError:pass
        window.error(value)
    sys.excepthook=exception_hook
    if '--demo' in sys.argv or '--self-test' in sys.argv or '--layout-test' in sys.argv:
        from spectra_workbench.demo import make_demo
        window.project=make_demo();window.reset_workspace()
    else:
        files=[arg for arg in sys.argv[1:] if Path(arg).suffix.lower() in ('.spectra','.bak')]
        if files:window.open_project(files[0])
    window.show()
    print('窗口已显示',flush=True)
    if '--self-test' in sys.argv:
        from spectra_workbench.smoke import smoke
        QC.QTimer.singleShot(600,lambda:smoke(app,window,runtime))
    if '--layout-test' in sys.argv:
        from spectra_workbench.layout_smoke import verify_layout
        QC.QTimer.singleShot(600,lambda:verify_layout(app,window,runtime))
    if '--mapping-test' in sys.argv:
        from spectra_workbench.mapping_smoke import verify_mapping
        QC.QTimer.singleShot(600,lambda:verify_mapping(app,window,runtime))
    if '--postprocess-test' in sys.argv:
        from spectra_workbench.postprocess_smoke import verify_postprocess
        QC.QTimer.singleShot(600,lambda:verify_postprocess(app,window,runtime))
    if '--shared-test' in sys.argv:
        from spectra_workbench.shared_smoke import verify_shared
        QC.QTimer.singleShot(600,lambda:verify_shared(app,window,runtime))
    if '--statistics-test' in sys.argv:
        from spectra_workbench.statistics_smoke import verify_statistics
        QC.QTimer.singleShot(600,lambda:verify_statistics(app,window,runtime))
    if '--speake-test' in sys.argv:
        from spectra_workbench.speake_smoke import verify_speake
        QC.QTimer.singleShot(300,lambda:verify_speake(app,window,runtime))
    if '--worksheet-test' in sys.argv:
        from spectra_workbench.worksheet_smoke import verify_worksheet
        QC.QTimer.singleShot(300,lambda:verify_worksheet(app,window,runtime))
    if '--practical-test' in sys.argv:
        from spectra_workbench.practical_smoke import verify_practical
        QC.QTimer.singleShot(300,lambda:verify_practical(app,window,runtime))
    if '--workflow-test' in sys.argv:
        from spectra_workbench.workflow_smoke import verify_workflow
        QC.QTimer.singleShot(300,lambda:verify_workflow(app,window,runtime))
    if '--tracking-test' in sys.argv:
        from spectra_workbench.tracking_smoke import verify_tracking
        QC.QTimer.singleShot(300,lambda:verify_tracking(app,window,runtime))
    if '--guided-test' in sys.argv:
        from spectra_workbench.guided_smoke import verify_guided
        QC.QTimer.singleShot(300,lambda:verify_guided(app,window,runtime))
    if '--order-test' in sys.argv:
        from spectra_workbench.order_smoke import verify_order
        QC.QTimer.singleShot(300,lambda:verify_order(app,window,runtime))
    if '--toolbar-test' in sys.argv:
        from spectra_workbench.toolbar_smoke import verify_toolbar
        QC.QTimer.singleShot(300,lambda:verify_toolbar(app,window,runtime))
    if '--fit-workspace-test' in sys.argv:
        from spectra_workbench.fitting_smoke import verify_fitting
        QC.QTimer.singleShot(300,lambda:verify_fitting(app,window,runtime))
    result=app.exec_()
    # Release native widgets before the interpreter unloads Qt/Matplotlib.
    from PyQt5 import sip
    if not sip.isdeleted(window):
        window.timer.stop()
        if window.worker:window.worker.wait(5000)
        sip.delete(window)
    app.processEvents();QC.QCoreApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete)
    sip.delete(app)
    return result

if __name__=='__main__':sys.exit(main())
