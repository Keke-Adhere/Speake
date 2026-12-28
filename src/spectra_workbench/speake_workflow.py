"""Editable project sheets, a batch import matrix and figure-owned curve order."""
import copy
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from . import sheet_links as links,source_edit
from .speake_widgets import icon
from .curve_order import order_snapshot, apply_raw_order, restore_order


class WorkflowWorkbenchMixin:
    def build_ui(self):
        super().build_ui();self._workflow_ready=True
        self.data_toolbar.setIconSize(QC.QSize(22,22))
        self.add_column_action.triggered.disconnect();self.add_column_action.triggered.connect(lambda:self.invoke(self.add_sheet_column))
        self.sheet_sources.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.sheet_sources.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.sheet_sources.customContextMenuRequested.connect(self.source_list_menu)
        self.paste_action=QW.QAction(icon('paste'),'粘贴',self);self.paste_action.setShortcut(QG.QKeySequence.Paste);self.paste_action.setShortcutContext(QC.Qt.WidgetWithChildrenShortcut);self.sheet.addAction(self.paste_action);self.paste_action.triggered.connect(lambda:self.invoke(self.paste_sheet))
        self.participants.setRootIsDecorated(True);self.participants.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.participants.setMaximumHeight(240)
        self.curve_order_controls=QW.QWidget();row=QW.QHBoxLayout(self.curve_order_controls);row.setContentsMargins(0,0,0,0)
        for text,key,delta in [('上移曲线','up',-1),('下移曲线','down',1)]:
            b=QW.QToolButton();b.setIcon(icon(key));b.setIconSize(QC.QSize(24,24));b.setFixedSize(34,32);b.setToolTip(text);b.clicked.connect(lambda checked=False,d=delta:self.invoke(lambda:self.move_curves(d)));row.addWidget(b)
        row.addStretch();self.participants_box.layout().insertWidget(1,self.curve_order_controls)
        # Make the existing small layout rows independently visible.
        layout=self.display_panel.layout();self.single_controls=self.wrap_layout_row(layout,self.spectrum_position);self.spacing_controls=self.wrap_layout_row(layout,self.offset)
        self.version_choice.hide();self.presentation.currentIndexChanged.connect(self.sync_display_controls);self.spacing_mode.currentIndexChanged.connect(self.sync_display_controls)
        self.update_sheet();self.refresh_tree();self.refresh_participants();self.sync_display_controls()

    @staticmethod
    def wrap_layout_row(layout,widget):
        for i in range(layout.count()):
            item=layout.itemAt(i)
            if item.layout() and item.layout().indexOf(widget)>=0:
                row=layout.takeAt(i).layout();container=QW.QWidget();container.setLayout(row);layout.insertWidget(i,container);return container

    def source_snapshot(self):
        # Versions stay in the project once appended. Undo records only the
        # current-version pointer and metadata, keeping history JSON-safe.
        return copy.deepcopy(dict(tables=self.project.tables,groups=self.project.groups,spectra=[dict(id=sp.id,current=sp.current,metadata=sp.metadata,redo_stack=sp.redo_stack) for sp in self.project.spectra]))
    def restore_source_snapshot(self,state):
        for key in ('tables','groups'):
            existing=getattr(self.project,key);saved=state[key];lookup={v['id']:v for v in existing};result=[]
            for value in saved:
                target=lookup.get(value['id'],{});target.clear();target.update(copy.deepcopy(value));result.append(target)
            setattr(self.project,key,result)
        lookup={sp.id:sp for sp in self.project.spectra}
        for saved in state['spectra']:
            target=lookup[saved['id']];target.current=saved['current'];target.metadata=copy.deepcopy(saved['metadata']);target.redo_stack=list(saved['redo_stack'])
    def source_change(self,label,callback):
        before=self.source_snapshot()
        try:result=callback()
        except Exception:self.restore_source_snapshot(before);self.update_sheet();raise
        after=self.source_snapshot();self.command_past.append(dict(kind='source_edit',before=before,after=after,label=label));self.command_past=self.command_past[-60:];self.command_future=[];self.mark_dirty(label);self.refresh_tree();self.update_sheet();self.draw(preserve=True);return result
    def apply_command(self,command,side):
        if command['kind']=='shared_curve_order':
            restore_order(self.project,self.workspace_state,command[side]);self.mark_dirty('撤销 / 重做数据顺序');self.refresh_tree();self.refresh_participants();self.draw(preserve=True);return
        if command['kind']=='source_edit':
            self.restore_source_snapshot(command[side]);self.mark_dirty('撤销 / 重做导入表编辑');self.refresh_tree();self.update_sheet();self.draw(preserve=True);return
        if command['kind']=='curve_order':
            figure=next(f for f in self.figures() if f['id']==command['figure']);figure['inputs']=list(command[side]['inputs']);figure['view']['free_offsets']=dict(command[side]['offsets']);self.mark_dirty('调整曲线顺序');self.refresh_participants();self.draw(preserve=True);return
        return super().apply_command(command,side)
    def edit_import_cell(self,row,column,value):
        table=self.sheet_model.source_table
        def change():
            source_edit.prepare(table)
            if row<4:
                record=table.setdefault('speake_headers',{}).setdefault(str(column),{});record[('long_name','unit','comment','formula')[row]]=str(value)
            else:source_edit.edit_cells(self.project,table,row-4,column,[[value]])
        self.source_change('编辑项目导入表',change)
    def edit_independent_cell(self,identifier,row,number):
        def change(group):
            col=next(c for c in group['worksheet']['columns'] if c['id']==identifier);col['detached_values' if 'detached_values' in col else 'values'][row]=number
        self.worksheet_change('编辑独立列',change)
    def paste_sheet(self):
        text=QW.QApplication.clipboard().text()
        if not text:return
        index=self.sheet.currentIndex()
        if not index.isValid():return
        values=[line.split('\t') for line in text.rstrip('\r\n').splitlines()]
        if self.sheet_model.source_table:
            if index.row()<4:
                if len(values)!=1:raise ValueError('特殊表头请逐行粘贴；数值可粘贴二维区域。')
                table=self.sheet_model.source_table
                def change():
                    for j,value in enumerate(values[0]):table['speake_headers'][str(index.column()+j)][('long_name','unit','comment','formula')[index.row()]]=value
                self.source_change('粘贴特殊表头',change)
            else:self.source_change('粘贴到项目导入表',lambda:source_edit.edit_cells(self.project,self.sheet_model.source_table,index.row()-4,index.column(),values))
            return
        records=self.sheet_model.records;start=index.column();width=max(len(row) for row in values)
        if index.row()<4 or start+width>len(records) or any(c.get('source') or c.get('sid') and 'detached_values' not in c for c in records[start:start+width]):raise ValueError('请在导入表编辑关联数据，或向新增独立列粘贴。')
        parsed=[[None if not value.strip() else float(value) for value in row] for row in values]
        if any(value is not None and not np.isfinite(value) for row in parsed for value in row):raise ValueError('请输入有限数字或留空。')
        targets=[c['id'] for c in records[start:start+width]];offset=index.row()-4
        def change(group):
            for c,identifier in enumerate(targets):
                col=next(col for col in group['worksheet']['columns'] if col['id']==identifier);data=col.setdefault('detached_values' if 'detached_values' in col else 'values',[])
                while len(data)<offset+len(parsed):data.append(None)
                for r,row in enumerate(parsed):
                    if c<len(row):data[offset+r]=row[c]
        self.worksheet_change('粘贴独立数据列',change)
    def add_sheet_column(self,position=None):
        selected=sorted({index.column() for index in self.sheet.selectedIndexes()});position=min(selected) if position is None and selected else self.sheet_model.columnCount() if position is None else position
        if self.sheet_model.source_table:self.source_change('插入导入表列',lambda:source_edit.insert_column(self.project,self.sheet_model.source_table,position))
        else:self.worksheet_change('插入新列',lambda group:links.add_blank(self.project,group,position))
    def sheet_add_menu(self):return self.add_sheet_column()
    def delete_sheet_columns(self,indices=None):
        chosen=self.selected_sheet_columns() if indices is None else indices
        if not chosen:return
        if self.sheet_model.source_table:return self.source_change('删除项目表列',lambda:source_edit.remove_columns(self.project,self.sheet_model.source_table,chosen))
        records=self.sheet_model.records;ids={records[i]['id'] for i in chosen}
        def change(group):
            sheet=links.ensure_sheet(self.project,group);sheet.setdefault('suppressed_sids',[]).extend(c['sid'] for c in sheet['columns'] if c['id'] in ids and c.get('sid') and c['kind']=='Y');sheet['columns']=[c for c in sheet['columns'] if c['id'] not in ids]
        self.worksheet_change('删除汇总列（图件保留数据）',change)
    def source_list_menu(self,pos):
        item=self.sheet_sources.itemAt(pos)
        if item is not None and not item.isSelected():self.sheet_sources.clearSelection();item.setSelected(True)
        indices=[self.sheet_sources.indexOfTopLevelItem(i) for i in self.sheet_sources.selectedItems()]
        menu=QW.QMenu(self);menu.addAction(icon('delete'),'删除列',lambda:self.invoke(lambda:self.delete_sheet_columns(indices)));menu.exec_(self.sheet_sources.viewport().mapToGlobal(pos))
    def sheet_menu(self,point,header=False):
        area=self.sheet.horizontalHeader() if header else self.sheet.viewport();col=area.logicalIndexAt(point) if header else self.sheet.columnAt(point.x())
        if col>=0:
            if col not in self.selected_sheet_columns():self.sheet.horizontalHeader().select_columns(col,col)
        else:self.sheet.clearSelection();self.sheet.setCurrentIndex(QC.QModelIndex())
        menu=QW.QMenu(self);menu.addAction(icon('unlink'),'解除链接',lambda:self.invoke(self.unlink_sheet_columns));menu.addAction(icon('copy'),'复制',self.copy_sheet_selection);menu.addAction(self.paste_action);menu.addSeparator();menu.addAction(icon('add_column'),'添加新列',lambda:self.invoke(self.add_sheet_column));menu.addAction(icon('delete'),'删除列',lambda:self.invoke(self.delete_sheet_columns))
        if self.sheet_model.source_table:
            menu.addSeparator();menu.addAction(icon('table'),'更改框选数据范围…',lambda:self.invoke(self.edit_source_range))
            menu.addAction(icon('add_column'),'插入空行',lambda:self.invoke(self.insert_sheet_row))
        menu.exec_(area.mapToGlobal(point))
    def sheet_header_menu(self,pos):return self.sheet_menu(pos,True)
    def sheet_cell_menu(self,pos):return self.sheet_menu(pos)
    def insert_sheet_row(self):
        index=self.sheet.currentIndex();row=max(0,index.row()-4) if index.isValid() else len(self.sheet_model.source_table['rows']);table=self.sheet_model.source_table
        def change():source_edit.insert_row(self.project,table,row)
        self.source_change('插入导入表空行',change)
    def update_sheet(self):
        super().update_sheet()
        if not getattr(self,'_workflow_ready',False):return
        if 'QHeaderView {background:#3c3c3c;}' not in self.sheet.styleSheet():self.sheet.setStyleSheet(self.sheet.styleSheet()+' QTableView {background:#3c3c3c;} QHeaderView {background:#3c3c3c;}')
        self.sheet_note.setText('项目内导入表可编辑、粘贴及插行列；磁盘原文件和导入快照保留。' if self.sheet_model.source_table else '列字母按位置显示；插列不会改变现有图件的数据引用。')
    def sheet_format(self,key):
        if not self.sheet_model.source_table:return super().sheet_format(key)
        chosen=self.selected_sheet_columns();table=self.sheet_model.source_table;value=not all(table['speake_headers'][str(j)].get('format',{}).get(key,False) for j in chosen)
        if key in ('color','background'):
            color=QW.QColorDialog.getColor(QG.QColor('#fff9f1' if key=='background' else '#29261f'),self,'数据区颜色')
            if not color.isValid():return
            value=color.name()
        def change():
            for j in chosen:table['speake_headers'][str(j)].setdefault('format',{})[key]=value
        self.source_change('设置导入表格式',change)
    def sheet_role(self,role):
        if not self.sheet_model.source_table:return super().sheet_role(role)
        table=self.sheet_model.source_table;chosen=self.selected_sheet_columns()
        def change():
            for j in chosen:table['speake_headers'][str(j)]['role']=role
        self.source_change('设置导入表列角色',change)
    def refresh_tree(self,*args,**kwargs):
        result=super().refresh_tree(*args,**kwargs)
        if not getattr(self,'_workflow_ready',False):return result
        self.contents.blockSignals(True)
        for item in list(self.tree_entries()):
            data=item.data(0,QC.Qt.UserRole)
            if not data:continue
            if data[0]=='figure':item.takeChildren();item.setFlags(item.flags()&~QC.Qt.ItemIsUserCheckable&~QC.Qt.ItemIsTristate);item.setData(0,QC.Qt.CheckStateRole,None)
            if data[0]=='group':
                seen=set()
                for j in range(item.childCount()-1,-1,-1):
                    child=item.child(j);kind,sid=child.data(0,QC.Qt.UserRole);sp=self.project.spectrum(sid);tid=sp.metadata.get('source_table',sid)
                    if tid in seen:item.takeChild(j)
                    else:
                        seen.add(tid);table=links.table_for(self.project,sp)
                        if table:child.setText(0,table.get('display_name',sp.metadata.get('source_file',sp.name).rsplit('.',1)[0]))
        self.contents.blockSignals(False);return result
    def curve_color(self,sp):
        figure=self.figure_record();view=self.current_view();color=view.get('curves',{}).get(sp.id,{}).get('color')
        if color:return color
        ids=view.setdefault('color_ids',list(figure['inputs']) if figure else [s.id for s in self.workspace_spectra()])
        if sp.id not in ids:ids.append(sp.id)
        colors=self.project.style['colors'];return colors[ids.index(sp.id)%len(colors)]
    def display_spectra(self):
        values=super().display_spectra();figure=self.figure_record() if hasattr(self,'workspace_state') else None
        return sorted(values,key=lambda sp:figure['inputs'].index(sp.id)) if figure else values
    def refresh_participants(self):
        if not getattr(self,'_workflow_ready',False):return super().refresh_participants()
        self.participants.blockSignals(True);figure=self.figure_record();ids=figure['inputs'] if figure else [s.id for s in self.workspace_spectra()];available={s.id:s for s in self.workspace_spectra()};visible=set(self.checked_ids());ids=[sid for sid in ids if sid in available]
        selected={i.data(0,QC.Qt.UserRole) for i in self.participants.selectedItems()};root=self.participants.topLevelItem(0)
        if root is None or root.data(0,QC.Qt.UserRole)!='figure_root':self.participants.clear();root=QW.QTreeWidgetItem();root.setData(0,QC.Qt.UserRole,'figure_root');self.participants.addTopLevelItem(root)
        root.setText(0,figure['name'] if figure else '当前数据');root.setIcon(0,icon('picture'));root.setExpanded(True)
        existing={root.child(i).data(0,QC.Qt.UserRole):root.child(i) for i in range(root.childCount())}
        if list(existing)!=ids:children=root.takeChildren();existing={i.data(0,QC.Qt.UserRole):i for i in children}
        for index,sid in enumerate(ids):
            item=existing.get(sid) or QW.QTreeWidgetItem();item.setText(0,available[sid].name);item.setData(0,QC.Qt.UserRole,sid);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(0,QC.Qt.Checked if sid in visible else QC.Qt.Unchecked)
            pix=QG.QPixmap(24,16);pix.fill(QC.Qt.transparent);p=QG.QPainter(pix);p.setPen(QG.QPen(QG.QColor(self.curve_color(available[sid])),2));p.drawLine(2,8,22,8);p.end();item.setIcon(0,QG.QIcon(pix))
            if item.parent() is None:root.addChild(item)
            item.setSelected(sid in selected)
        self.fit_choice.blockSignals(True);self.fit_choice.clear()
        for sid in ids:
            if sid in visible:self.fit_choice.addItem(available[sid].name,sid)
        self.fit_choice.setCurrentIndex(self.fit_choice.findData(self.current_sid));self.fit_choice.blockSignals(False);self.participants.blockSignals(False)
    def participant_checked(self,item,col):
        if item.data(0,QC.Qt.UserRole)=='figure_root':return
        return super().participant_checked(item,col)
    def participant_selected(self,sid):
        if sid=='figure_root':return
        return super().participant_selected(sid)
    def move_curves(self,delta):
        if self.stage!='raw':return False
        figure=self.figure_record()
        if not figure:return False
        selected={i.data(0,QC.Qt.UserRole) for i in self.participants.selectedItems()}-{'figure_root'};old=list(figure['inputs']);order=list(old)
        if delta not in (-1,1) or not selected:return False
        indices=range(1,len(order)) if delta<0 else range(len(order)-2,-1,-1)
        for i in indices:
            j=i+delta
            if order[i] in selected and order[j] not in selected:order[i],order[j]=order[j],order[i]
        if order==old:return False
        self.draw(preserve=True)
        before=order_snapshot(self.project,self.workspace_state,self.active_project)
        apply_raw_order(self.project,self.workspace_state,self.active_project,order)
        after=order_snapshot(self.project,self.workspace_state,self.active_project)
        self.command_past.append(dict(kind='shared_curve_order',project=self.active_project,before=before,after=after,label='调整数据顺序'));self.command_future=[];self.mark_dirty('调整数据顺序');self.refresh_tree();self.refresh_participants();self.draw(preserve=True);return True
    def sync_display_controls(self,*args):
        if not getattr(self,'_workflow_ready',False):return
        self.curve_order_controls.setVisible(self.stage=='raw')
        single=self.presentation.currentData()=='single';stack=self.presentation.currentData()=='stack';self.single_controls.setVisible(single);self.spacing_mode.setVisible(stack);self.spacing_controls.setVisible(stack);self.offset.setEnabled(stack and self.spacing_mode.currentData()=='fixed');self.version_choice.hide()
        for label in self.display_panel.findChildren(QW.QLabel):
            if label.text()=='处理 / 拟合范围':label.setVisible(self.stage!='raw')
        self.scope.setVisible(self.stage!='raw');self.scope_count.setVisible(self.stage!='raw')
    def set_stage(self,*args,**kwargs):
        result=super().set_stage(*args,**kwargs);self.sync_display_controls();return result
    def open_figure(self,*args,**kwargs):
        result=super().open_figure(*args,**kwargs);self.refresh_participants();self.sync_display_controls();return result
    def presentation_changed(self,index):
        result=super().presentation_changed(index);self.sync_display_controls();return result
    def step_spectrum(self,delta):
        if self.presentation.currentData()!='single':return
        ids=self.checked_ids()
        if not ids:return
        pos=ids.index(self.current_sid) if self.current_sid in ids else 0;self.select_spectrum(ids[(pos+delta)%len(ids)]);self.draw(preserve=True)
    def import_paths(self,paths,pairs=None,group_name=None,duplicate='error'):
        if pairs is not None:return super().import_paths(paths,pairs,group_name,duplicate)
        from .batch_import import BatchImportDialog
        dialog=BatchImportDialog(paths,self)
        if dialog.exec_()!=QW.QDialog.Accepted:return
        if group_name is None:
            group_name,ok=QW.QInputDialog.getText(self,'数据组','名称',text=dialog.files[0]['path'].parent.name)
            if not ok or not group_name.strip():return
        return self.install_batch(dialog.prepared,group_name)
    def install_batch(self,prepared,name):
        self.set_stage('raw');group=self.project.add_group(name.strip());group.update(speake_project=self.active_project,stage='raw')
        for path,specs,table,key in prepared:
            self.project.tables.append(table);self.project.sources[key]=path.read_bytes()
            for sp in specs:sp.metadata['group_id']=group['id'];self.project.spectra.append(sp)
        self.active_group=group['id'];self.current_sid=next(s.id for s in self.project.spectra if s.metadata.get('group_id')==group['id']);self.workspace_state.setdefault('checks',{}).pop(self.check_key(),None);figures=self.default_figures(group);self.mark_dirty('导入批量数据');self.refresh_tree();self.open_figure(figures[0]['id']);self.auto_offset();return group
