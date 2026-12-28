import copy
import json
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from .peak_database import active_projects,selected_rows,remove_rows,undo_edit,rename,add_rows,new_data_project
from .dioptas_data import filtered_subproject
from .ui_layout import AdaptiveDialog
from .widgets import button,note


def reference_key(reference):return json.dumps(reference,sort_keys=True,ensure_ascii=False)


def populate_tree(tree,project,only_id=None):
    old_expanded=set();old_selected=set()
    def collect(node):
        ref=node.data(0,QC.Qt.UserRole)
        if ref:
            key=reference_key(ref)
            if node.isExpanded():old_expanded.add(key)
            if node.isSelected():old_selected.add(key)
        for index in range(node.childCount()):collect(node.child(index))
    for index in range(tree.topLevelItemCount()):collect(tree.topLevelItem(index))
    initial=not tree.topLevelItemCount();tree.clear();items=[item for item in active_projects(project) if only_id is None or item['id']==only_id]
    columns=list(dict.fromkeys(column for item in items for sub in item['state'].get('subprojects',[]) for column in sub['columns'][1:]))
    tree.setColumnCount(len(columns)+4);tree.setHeaderLabels(['母项目 / 子项目 / 拟合文件夹 / 数据','X','记录数','文件夹 / 数据组数']+columns)
    folder_icon=tree.style().standardIcon(QW.QStyle.SP_DirIcon);file_icon=tree.style().standardIcon(QW.QStyle.SP_FileIcon)
    def node(parent,text,reference,x=None,count=None,values=None):
        texts=[text,'' if x is None else f'{x:g}' if isinstance(x,(int,float)) else str(x),'' if count is None else str(count),'']+['' if (values or {}).get(c) is None else f'{values[c]:.7g}' if isinstance(values[c],(int,float)) else str(values[c]) for c in columns]
        item=QW.QTreeWidgetItem(texts);item.setData(0,QC.Qt.UserRole,reference);item.setToolTip(0,text)
        is_data='row' in reference;item.setIcon(0,file_icon if is_data else folder_icon)
        if not is_data:
            font=item.font(0);font.setBold(True);item.setFont(0,font)
        (parent.addChild(item) if parent else tree.addTopLevelItem(item));key=reference_key(reference);item.setExpanded(key in old_expanded or (initial and parent is None));item.setSelected(key in old_selected);return item
    for dataset in items:
        state=dataset['state'];root=node(None,dataset['name'],dict(dataset=dataset['id']),count=sum(len(sub['rows']) for sub in state.get('subprojects',[])))
        root.setToolTip(0,state.get('root') or '项目内数据；可导出到指定目录。')
        for sub in state.get('subprojects',[]):
            name=sub['name'];display=sub.get('display_name') or (name.zfill(6) if name.isascii() and name.isdigit() else name)
            child=node(root,display,dict(dataset=dataset['id'],sub=name),state.get('mapping',{}).get(name),len(sub['rows']));child.setToolTip(0,'原子项目名：'+name)
            filtered=sub['rows'];folders={}
            for index,row in enumerate(filtered):
                origin=sub.get('provenance',[])[index] if index<len(sub.get('provenance',[])) else {};parts=(origin.get('source') or '').replace('\\','/').split('/')
                folder=parts[1] if len(parts)>=3 else '统计结果' if origin.get('kind')=='statistics' else '数据记录（旧项目未记录文件夹）';folders.setdefault(folder,[]).append(index)
            for folder,indexes in folders.items():
                branch=node(child,sub.get('folder_aliases',{}).get(folder,folder),dict(dataset=dataset['id'],sub=name,folder=folder,rows=indexes),count=len(indexes))
                for index in indexes:
                    row=filtered[index];origin=sub.get('provenance',[])[index] if index<len(sub.get('provenance',[])) else {}
                    label=(origin['source_dataset_name']+' / ' if origin.get('source_dataset_name') else '')+str(row[0]);leaf=node(branch,label,dict(dataset=dataset['id'],sub=name,row=index),state.get('mapping',{}).get(name),1,dict(zip(sub['columns'][1:],row[1:])))
                    leaf.setToolTip(0,str(sub.get('provenance',[])[index]) if index<len(sub.get('provenance',[])) else str(row[0]))
            child.setText(3,str(len(folders)))
        root.setText(3,str(len(state.get('subprojects',[])))+' 子项目')
    tree.setColumnWidth(0,280);tree.setColumnWidth(1,90);tree.setColumnWidth(2,70)
    for index in range(3,tree.columnCount()):tree.setColumnWidth(index,110)


class AddPeakRowsDialog(AdaptiveDialog):
    def __init__(self,project,target_id,target_sub=None,parent=None):
        super().__init__(parent);self.project=project;self.target_id=target_id;self.target_sub=target_sub;self.setWindowTitle('从数据项目添加记录（复制，保留来源）');self.resize(1050,700)
        layout=QW.QVBoxLayout(self);layout.addWidget(note('可选择母项目、子项目、文件夹或具体数据行；Ctrl / Shift 多选。来源不删除，加入时保留 X 和来源。'))
        self.source=QW.QComboBox()
        for item in active_projects(project):self.source.addItem(item['name'],item['id'])
        layout.addWidget(self.source);self.tree=QW.QTreeWidget();self.tree.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);layout.addWidget(self.tree,1)
        self.destination=QW.QComboBox();self.destination.addItem('按来源子项目加入；同名同 X 合并，否则另建',None)
        if target_sub:self.destination.addItem('加入当前子项目 '+target_sub+'（X 和单位须一致）',target_sub)
        layout.addWidget(self.destination)
        buttons=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.source.currentIndexChanged.connect(self.refresh);self.refresh()
    def refresh(self):populate_tree(self.tree,self.project,self.source.currentData())
    def references(self):return [item.data(0,QC.Qt.UserRole) for item in self.tree.selectedItems()]
    def accept(self):
        if not self.references():QW.QMessageBox.information(self,'尚未选择','请在树中选择要添加的记录或整个项目。');return
        super().accept()


class PeakProjectView(QW.QWidget):
    changed=QC.pyqtSignal()
    def __init__(self,project,parent=None):
        super().__init__(parent);self.project=project;layout=QW.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.tree=QW.QTreeWidget();self.tree.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.tree.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.tree.customContextMenuRequested.connect(self.context_menu);layout.addWidget(self.tree,1)
        self.delete_shortcut=QW.QShortcut(QG.QKeySequence.Delete,self.tree);self.delete_shortcut.setContext(QC.Qt.WidgetWithChildrenShortcut);self.delete_shortcut.activated.connect(self.delete_selected)
        row=QW.QHBoxLayout();row.addWidget(button('新建数据项目…',self.new_project));row.addWidget(button('添加数据…',self.add_selected));row.addWidget(button('撤销编辑',self.undo));layout.addLayout(row)
        self.message=note('默认母项目展开、子项目折叠；记录数显示在右侧。Delete 移除选中条目；右键可添加、重命名、撤销。');layout.addWidget(self.message);self.refresh()
    def refresh(self):populate_tree(self.tree,self.project)
    def selected_refs(self):return [item.data(0,QC.Qt.UserRole) for item in self.tree.selectedItems()]
    def target(self):
        refs=self.selected_refs();identifier=refs[0]['dataset'] if refs else self.project.dioptas.get('data_project_id')
        if not identifier:raise ValueError('请先导入或新建一个数据项目。')
        return identifier,refs[0].get('sub') if refs else None
    def finish(self,text):self.refresh();self.message.setText(text+'；原始文件不改写，回主窗口 Ctrl+S 保存。');self.changed.emit()
    def delete_selected(self):
        try:
            count=remove_rows(self.project,self.selected_refs());self.finish(f'已移除 {count} 条记录；可右键撤销。')
        except ValueError as error:self.message.setText(str(error))
    def undo(self):
        try:undo_edit(self.project);self.finish('已撤销上次数据项目编辑')
        except ValueError as error:self.message.setText(str(error))
    def rename_selected(self):
        refs=self.selected_refs()
        if len(refs)!=1:self.message.setText('请只选择一个条目再重命名。');return
        text=self.tree.selectedItems()[0].text(0);name,ok=QW.QInputDialog.getText(self,'重命名（仅软件内）','新名称',text=text)
        if ok:
            try:rename(self.project,refs[0],name);self.finish('名称已更新')
            except ValueError as error:self.message.setText(str(error))
    def new_project(self):
        name,ok=QW.QInputDialog.getText(self,'新建数据项目','项目名称')
        if ok:
            try:new_data_project(self.project,name,self.project.dioptas.get('x_label','实验条件'),self.project.dioptas.get('x_unit',''));self.finish('已新建空的数据项目，可从其他项目添加记录')
            except ValueError as error:self.message.setText(str(error))
    def add_selected(self):
        try:
            identifier,sub=self.target();dialog=AddPeakRowsDialog(self.project,identifier,sub,self)
            if dialog.exec_()==QW.QDialog.Accepted:
                count=add_rows(self.project,identifier,dialog.references(),dialog.destination.currentData());self.finish(f'已添加 {count} 条记录，来源与 X 保留')
        except ValueError as error:self.message.setText(str(error))
    def context_menu(self,position):
        menu=QW.QMenu(self);menu.addAction('添加数据…',self.add_selected);menu.addAction('新建数据项目…',self.new_project);menu.addAction('重命名…',self.rename_selected);menu.addAction('移除选中数据（Delete）',self.delete_selected);menu.addSeparator();menu.addAction('撤销上次编辑',self.undo);menu.exec_(self.tree.viewport().mapToGlobal(position))
