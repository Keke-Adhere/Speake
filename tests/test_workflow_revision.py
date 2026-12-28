from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.workflow_smoke import exercise
from PyQt5 import QtCore as QC,QtWidgets as QW


def test_edit_import_sort_and_persistence(tmp_path):
    window=SpeakeWorkbench();window.timer.stop();window.error=lambda e:(_ for _ in ()).throw(RuntimeError(str(e)))
    try:
        report=exercise(window,tmp_path)
        assert report['status']=='passed' and report['count']>=35
    finally:
        window.dirty=False;window.close();window.deleteLater();QW.QApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete)
