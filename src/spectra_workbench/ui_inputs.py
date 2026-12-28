"""Prevent accidental wheel changes; first click replaces numeric input."""
from PyQt5 import QtCore as QC,QtWidgets as QW


class InputGuard(QC.QObject):
    def eventFilter(self,obj,event):
        kind=event.type()
        # Never inspect child editors during construction/destruction events.
        if kind not in (QC.QEvent.Wheel,QC.QEvent.FocusIn,QC.QEvent.MouseButtonPress,QC.QEvent.MouseButtonRelease):return False
        if kind==QC.QEvent.Wheel and isinstance(obj,(QW.QComboBox,QW.QAbstractSpinBox)):
            event.ignore();return True
        line=obj.lineEdit() if isinstance(obj,QW.QAbstractSpinBox) else obj if isinstance(obj,QW.QLineEdit) and isinstance(obj.parent(),QW.QAbstractSpinBox) else None
        if line is not None:
            if kind==QC.QEvent.FocusIn and event.reason()==QC.Qt.MouseFocusReason:
                line.setProperty('select_numeric_on_release',True)
            elif kind==QC.QEvent.MouseButtonPress and event.button()==QC.Qt.LeftButton and not obj.hasFocus():
                line.setProperty('select_numeric_on_release',True)
            elif kind==QC.QEvent.MouseButtonRelease and line.property('select_numeric_on_release'):
                line.setProperty('select_numeric_on_release',False)
                if obj is not line and not line.geometry().contains(event.pos()):return False
                line.selectAll();return True
        return False


def install_input_guard():
    app=QW.QApplication.instance()
    if app and not hasattr(app,'_numeric_input_guard'):
        app._numeric_input_guard=InputGuard(app);app.installEventFilter(app._numeric_input_guard)
        app.aboutToQuit.connect(lambda:app.removeEventFilter(app._numeric_input_guard))
