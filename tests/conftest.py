import os
import sys
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
os.environ['MPLCONFIGDIR']=str(Path(__file__).resolve().parents[1]/'mpl_cache')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import PyQt5
from PyQt5.QtCore import QCoreApplication
QCoreApplication.addLibraryPath(str(Path(PyQt5.__file__).resolve().parent/'Qt5'/'plugins'))

import pytest
@pytest.fixture(scope='session',autouse=True)
def application_lifetime():
    # A Qt process supports one QApplication lifetime. Repeated destruction and
    # recreation between unrelated GUI modules can corrupt native style state.
    from PyQt5.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    yield app
    app.processEvents()

@pytest.fixture(autouse=True)
def default_discard_question(monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Discard)
