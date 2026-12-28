import json
from PyQt5 import QtWidgets as QW
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.speake_smoke import exercise

def test_native_workflow(tmp_path,monkeypatch):
    app=QW.QApplication.instance() or QW.QApplication([])
    failures=[]
    monkeypatch.setattr(QW.QMessageBox,'warning',lambda *a,**kw:failures.append(str(a[2])))
    window=SpeakeWorkbench()
    try:
        report=exercise(window,tmp_path)
        (tmp_path/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        assert not failures,failures
        assert report['count']>=60
    finally:
        window.dirty=False;window.timer.stop();window.close()
