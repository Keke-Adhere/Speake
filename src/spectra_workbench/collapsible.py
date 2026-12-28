"""Collapsible workflow sections that return their splitter space when closed."""
from PyQt5 import QtCore as QC,QtWidgets as QW


class CollapsibleSection(QW.QWidget):
    expanded_changed=QC.pyqtSignal(bool)
    def __init__(self,title,content,expanded=True,pane=False,parent=None):
        super().__init__(parent);self.content=content;self.pane=pane;self.title=title
        layout=QW.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.toggle=QW.QToolButton();self.toggle.setText(title);self.toggle.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon)
        self.toggle.setProperty('section',True)
        self.toggle.setCheckable(True);self.toggle.setSizePolicy(QW.QSizePolicy.Expanding,QW.QSizePolicy.Fixed)
        layout.addWidget(self.toggle);layout.addWidget(content,1);self.toggle.toggled.connect(self.set_expanded)
        self.toggle.setChecked(expanded);self.set_expanded(expanded)
    def set_expanded(self,expanded):
        self.toggle.blockSignals(True);self.toggle.setChecked(expanded);self.toggle.blockSignals(False)
        self.toggle.setArrowType(QC.Qt.DownArrow if expanded else QC.Qt.RightArrow);self.content.setVisible(expanded)
        if self.pane:
            self.toggle.setText(self.title if expanded else self.title.split(' ')[0]);self.setMaximumWidth(16777215 if expanded else max(44,self.toggle.sizeHint().width()))
        else:self.setMaximumHeight(16777215 if expanded else max(30,self.toggle.sizeHint().height()))
        self.expanded_changed.emit(expanded)
    def is_expanded(self):return self.toggle.isChecked()
