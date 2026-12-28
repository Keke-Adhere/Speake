from PyQt5 import QtCore as QC, QtWidgets as QW
from .ui_layout import AdaptiveDialog
from .widgets import note


class FitSelectionDialog(AdaptiveDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle('选择拟合谱与峰轨迹');self.resize(800,640)
        layout=QW.QVBoxLayout(self)
        layout.addWidget(note('堆叠模式：只拟合勾选的谱；单谱模式：只拟合当前谱。未选中的峰保留在模型中并固定全部参数。锁定轨迹始终保护。'))
        self.spectra=QW.QTreeWidget();self.spectra.setHeaderLabels(['组 / 谱（堆叠模式）'])
        checked=set(window.checked_ids())
        for group in (window.workspace_groups() if hasattr(window,'workspace_state') else window.project.groups):
            if group.get('archived'):continue
            parent=QW.QTreeWidgetItem([group['name']]);parent.setFlags(parent.flags()|QC.Qt.ItemIsTristate|QC.Qt.ItemIsUserCheckable);self.spectra.addTopLevelItem(parent)
            for sp in window.project.active_spectra():
                if sp.metadata.get('group_id')!=group['id']:continue
                item=QW.QTreeWidgetItem([sp.name]);item.setData(0,QC.Qt.UserRole,sp.id);parent.addChild(item);item.setCheckState(0,QC.Qt.Checked if sp.id in checked else QC.Qt.Unchecked)
            parent.setExpanded(True)
        self.tracks=QW.QListWidget();selected=window.fit_track_ids
        for track in window.project.tracks:
            if hasattr(window,'workspace_state') and not {s.id for s in window.workspace_spectra()}.intersection(track['order']):continue
            item=QW.QListWidgetItem(track['name']+('（已锁定）' if track.get('locked') else ''));item.setData(QC.Qt.UserRole,track['id'])
            item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(QC.Qt.Checked if selected is None or track['id'] in selected else QC.Qt.Unchecked);self.tracks.addItem(item)
        split=QW.QSplitter();split.addWidget(self.spectra);split.addWidget(self.tracks);layout.addWidget(split,1)
        self.unassigned=QW.QCheckBox('同时拟合未关联轨迹的手动 / 自动初始峰');self.unassigned.setChecked(window.fit_unassigned);layout.addWidget(self.unassigned)
        layout.addWidget(note('选择会同步左侧谱勾选，并将拟合作用范围设为“勾选的谱”。隐藏轨迹仍可参与拟合；取消本窗口的轨迹勾选才会固定该峰。'))
        buttons=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def values(self):
        spectra=[self.spectra.topLevelItem(i).child(j).data(0,QC.Qt.UserRole) for i in range(self.spectra.topLevelItemCount()) for j in range(self.spectra.topLevelItem(i).childCount()) if self.spectra.topLevelItem(i).child(j).checkState(0)==QC.Qt.Checked]
        tracks=[self.tracks.item(i).data(QC.Qt.UserRole) for i in range(self.tracks.count()) if self.tracks.item(i).checkState()==QC.Qt.Checked]
        return spectra,tracks,self.unassigned.isChecked()
