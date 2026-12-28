"""Own one QApplication explicitly, and destroy it before Python shutdown."""
import gc,os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.environ.update(QT_QPA_PLATFORM='offscreen',MPLCONFIGDIR=str(root/'mpl_cache'),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
import PyQt5
from PyQt5 import QtCore as QC,QtWidgets as QW,sip
QC.QCoreApplication.addLibraryPath(str(Path(PyQt5.__file__).resolve().parent/'Qt5/plugins'))
app=QW.QApplication([])
import pytest
code=pytest.main(sys.argv[1:])
app.processEvents();QC.QCoreApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete);gc.collect();app.processEvents()
sip.delete(app);del app;gc.collect()
sys.exit(code)
