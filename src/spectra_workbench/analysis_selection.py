from PyQt5 import QtCore as QC,QtWidgets as QW
from .dioptas_data import FOLDER_FILTER_MODES,normalize_folder_filter,folder_matches
from .widgets import button,note
from .ui_layout import protect_vertical_layout,UncompressedVBoxLayout


class RecordSelection(QW.QWidget):
    changed=QC.pyqtSignal()
    filter_changed=QC.pyqtSignal()
    confirm_requested=QC.pyqtSignal()
    def __init__(self,records,parent=None,record_label='峰记录',operation_label='统计',auto_apply=True):
        super().__init__(parent);self.records=records;self.leaves={};self.visible_ids=set();self.building=True;self.predicate=None;self.record_label=record_label;self.operation_label=operation_label;self.auto_apply=auto_apply;self.applied_options=None
        self.change_timer=QC.QTimer(self);self.change_timer.setSingleShot(True);self.change_timer.setInterval(30);self.change_timer.timeout.connect(self.tree_changed)
        layout=QW.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        layout.addWidget(QW.QLabel('按组 / 项目 / 文件夹选择数据' if auto_apply else '拟合文件夹 / 数据名称规则'))
        self.target=QW.QComboBox()
        for key,label in [('folder','筛选拟合文件夹名'),('project','筛选项目名'),('source','筛选图片 / 谱名')]:self.target.addItem(label,key)
        self.mode=QW.QComboBox()
        for key,label in FOLDER_FILTER_MODES:self.mode.addItem(label,key)
        self.pattern=QW.QLineEdit();self.pattern.setPlaceholderText('前缀、后缀、通配符或完整名称正则')
        self.exclude=QW.QLineEdit();self.exclude.setPlaceholderText('排除通配符，例如 *-O')
        for widget in (self.target,self.mode,self.pattern,self.exclude):layout.addWidget(widget)
        self.confirm_button=button('确认筛选 / 更新数据选择',self.confirm_requested.emit,True);self.confirm_button.setVisible(not auto_apply);layout.addWidget(self.confirm_button)
        self.pending_note=note('请先确认筛选，下方才显示初筛后的数据。');self.pending_note.setVisible(not auto_apply);layout.addWidget(self.pending_note)
        self.selection_panel=QW.QWidget();panel=UncompressedVBoxLayout(self.selection_panel);panel.setContentsMargins(0,0,0,0);layout.addWidget(self.selection_panel)
        self.tree=QW.QTreeWidget();self.tree.setHeaderLabels(['数据选择','X']);self.tree.setMinimumHeight(280)
        self.tree.setUniformRowHeights(True);self.tree.setUpdatesEnabled(False)
        folder_icon=self.style().standardIcon(QW.QStyle.SP_DirIcon);file_icon=self.style().standardIcon(QW.QStyle.SP_FileIcon)
        self.tree.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.tree.setColumnWidth(0,240);panel.addWidget(self.tree,1)
        parents={}
        for row in records:
            group,project=row['group'],row['project'];folder=row.get('folder','谱数据');source=str(row.get('source_display',row.get('source',row['project'])))
            path=[];parent=None
            for level,value in enumerate((group,project,folder,source)):
                path.append(value);key=tuple(path)
                if key not in parents:
                    display=row.get('project_label') if level==1 and row.get('project_label') is not None and row.get('project_label')!=row.get('project') else value.zfill(6) if level==1 and value.isascii() and value.isdigit() else value
                    node=QW.QTreeWidgetItem([display,'']);node.setToolTip(0,value);node.setFlags(node.flags()|QC.Qt.ItemIsUserCheckable)
                    node.setIcon(0,folder_icon if level<3 else file_icon)
                    if level<2:
                        font=node.font(0);font.setBold(True);node.setFont(0,font)
                    (parent.addChild(node) if parent else self.tree.addTopLevelItem(node));parents[key]=node
                    node.setExpanded(level==0)
                    if level==1:node.setText(1,'' if row.get('x') is None else str(row['x']))
                parent=parents[key]
            leaf=QW.QTreeWidgetItem([row['peak'],'' if row.get('x') is None else str(row['x'])]);leaf.setData(0,QC.Qt.UserRole,row['record_id']);leaf.setCheckState(0,QC.Qt.Checked);parent.addChild(leaf)
            leaf.setToolTip(0,row.get('source_csv','')+'\n'+str(row.get('source','')));self.leaves[row['record_id']]=leaf
        for node in reversed(list(parents.values())):node.setCheckState(0,QC.Qt.Checked);node.setFlags(node.flags()|QC.Qt.ItemIsTristate)
        self.tree.setUpdatesEnabled(True)
        self.clear_button=button('清除勾选',lambda:self.set_checked([]));panel.addWidget(self.clear_button)
        self.highlight_button=button('勾选高亮及其下级',self.check_highlighted);panel.addWidget(self.highlight_button)
        self.count=note('');panel.addWidget(self.count);self.building=False
        panel.addWidget(note('点击母项目 / 子项目复选框可整组勾选；Ctrl / Shift 可高亮一段。纯数字项目名仅显示时补六位。'))
        for widget in (self.mode,self.target):widget.currentIndexChanged.connect(self.draft_changed)
        for widget in (self.pattern,self.exclude):widget.textChanged.connect(self.draft_changed)
        self.tree.itemChanged.connect(lambda *args:self.change_timer.start())
        self.selection_panel.setVisible(auto_apply)
        if auto_apply:self.apply_filter()
        protect_vertical_layout(self.selection_panel);protect_vertical_layout(self)

    def draft_changed(self,*args):
        self.pattern.setEnabled(self.mode.currentData() in ('prefix','suffix','glob','regex'))
        if self.auto_apply:self.apply_filter()
        else:self.pending_note.setText('筛选条件已更改，请确认；下方已显示的数据在确认前保持不变。')
        self.filter_changed.emit()

    def checked_ids(self):return {key for key,node in self.leaves.items() if node.checkState(0)==QC.Qt.Checked}
    def selected_ids(self):return self.checked_ids() & self.visible_ids

    def set_checked(self,identifiers,replace=True):
        identifiers=set(identifiers);self.tree.blockSignals(True)
        for key,node in self.leaves.items():
            if replace or key in identifiers:node.setCheckState(0,QC.Qt.Checked if key in identifiers else QC.Qt.Unchecked)
        self.tree.blockSignals(False);self.tree_changed()

    def check_highlighted(self):
        self.tree.blockSignals(True)
        for node in self.tree.selectedItems():node.setCheckState(0,QC.Qt.Checked)
        self.tree.blockSignals(False);self.tree_changed()

    def tree_changed(self,*args):
        if self.building:return
        self.change_timer.stop()
        self.count.setText(f'当前纳入 {len(self.selected_ids())} 条{self.record_label}；名称筛选隐藏的记录不参与本次{self.operation_label}。')
        self.changed.emit()

    def apply_filter(self,*args,force=False):
        if not self.auto_apply and not force:self.draft_changed();return
        mode=self.mode.currentData();self.pattern.setEnabled(mode in ('prefix','suffix','glob','regex'))
        try:rule=normalize_folder_filter(dict(mode=mode,pattern=self.pattern.text(),exclude=self.exclude.text()))
        except ValueError as error:
            if not self.auto_apply:raise
            self.visible_ids=set()
            for node in self.leaves.values():node.setHidden(True)
            self.count.setText(str(error));self.changed.emit();return
        visible_ids=set()
        for row in self.records:
            key=self.target.currentData();name=str(row.get(key,''))
            if key=='folder':name=str(row.get('raw_folder',row.get('folder','')))
            if key=='source':name=str(row.get('source',row['project']))
            matched,_=folder_matches(name,rule);matched=matched and (self.predicate is None or self.predicate(row))
            if matched:visible_ids.add(row['record_id'])
        self.visible_ids=visible_ids
        for identifier,leaf in self.leaves.items():leaf.setHidden(identifier not in visible_ids)
        def visit(node):
            if node.childCount():
                for index in range(node.childCount()):visit(node.child(index))
                node.setHidden(all(node.child(index).isHidden() for index in range(node.childCount())))
        for index in range(self.tree.topLevelItemCount()):visit(self.tree.topLevelItem(index))
        self.applied_options={key:value for key,value in self.options().items() if key!='checked'};self.selection_panel.show();self.pending_note.setText(f'已确认初筛：{len(self.visible_ids)} 条{self.record_label}。')
        protect_vertical_layout(self.selection_panel).update_height();protect_vertical_layout(self).update_height()
        parent=self.parentWidget()
        if parent is not None and hasattr(parent,'_vertical_content_guard'):parent._vertical_content_guard.update_height()
        self.tree_changed()

    def options(self):return dict(target=self.target.currentData(),mode=self.mode.currentData(),pattern=self.pattern.text(),exclude=self.exclude.text(),checked=list(self.checked_ids()))

    def restore(self,value):
        for widget,key in [(self.target,'target'),(self.mode,'mode')]:
            index=widget.findData(value.get(key));
            if index>=0:widget.setCurrentIndex(index)
        self.pattern.setText(value.get('pattern',''));self.exclude.setText(value.get('exclude',''))
        if 'checked' in value:self.set_checked(value['checked'])
