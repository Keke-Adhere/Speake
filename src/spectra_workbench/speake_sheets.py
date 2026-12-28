"""Worksheet document tools integrated with the shared scientific workbench."""
import copy
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from . import sheet_links as links
from .sheet_widgets import WorksheetModel,WorksheetHeader,WorksheetDelegate,WorksheetVerticalHeader
from .speake_widgets import icon
from .speake_data import group_spectra


class WorksheetMixin:
    def __init__(self):
        self._sheet_ready=False;self.sheet_source_sid=None
        super().__init__()
    def build_ui(self):
        super().build_ui()
        self.pre_nav.buttons['clean'].setText('数据清洗')
        self.plot.toolbar._actions['save_figure'].setIcon(icon('save'))
        self.install_page_zoom()
        for button in self.left_split.widget(1).findChildren(QW.QToolButton):
            if button.toolTip()=='保存当前图件':button.setIcon(icon('save'))
        # Keep the existing expression implementation available to old projects;
        # its old fx row is replaced by the agreed data-operation toolbar.
        layout=self.table_page.layout();layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        old=layout.takeAt(0).layout()
        while old.count():
            item=old.takeAt(0)
            if item.widget():item.widget().hide();item.widget().setParent(self._legacy_bin)
        self.data_toolbar=QW.QToolBar('数据操作');self.data_toolbar.setObjectName('dataToolbar');self.data_toolbar.setMovable(False);self.data_toolbar.setIconSize(QC.QSize(21,21));layout.insertWidget(0,self.data_toolbar)
        def action(text,key,callback):
            a=self.action(text,lambda:self.invoke(callback));a.setIcon(icon(key));a.setToolTip(text+'；作用于所选列。');self.data_toolbar.addAction(a);return a
        action('加粗','bold',lambda:self.sheet_format('bold'))
        for text,key,suffix in [('上标','superscript','²'),('下标','subscript','₂'),('希腊字母','greek','α')]:action(text,key,lambda suffix=suffix:self.sheet_label_symbol(suffix))
        action('字体颜色','font_color',lambda:self.sheet_format('color'));action('数据区底色（黄色特殊表头固定）','fill',lambda:self.sheet_format('background'));self.data_toolbar.addSeparator()
        action('筛选','filter',self.sheet_filter_help);self.data_toolbar.addSeparator()
        for text,key in [('X','role_x'),('Y','role_y'),('Z','role_z'),('误差棒','error')]:action(text+' 列角色',key,lambda role=text:self.sheet_role(role))
        self.data_toolbar.addSeparator();self.add_column_action=action('添加新列…','add_column',self.sheet_add_menu)
        self.range_bar=QW.QWidget();row=QW.QHBoxLayout(self.range_bar);row.setContentsMargins(6,4,6,4);row.addWidget(QW.QLabel('来源框'))
        self.range_left=QW.QSpinBox();self.range_right=QW.QSpinBox();row.addWidget(self.range_left);row.addWidget(QW.QLabel('至'));row.addWidget(self.range_right)
        for label,callback in [('应用扩展',self.apply_source_range),('退出框选编辑',self.exit_source_range)]:
            b=QW.QPushButton(label);b.clicked.connect(lambda checked=False,fn=callback:self.invoke(fn));row.addWidget(b)
        layout.insertWidget(1,self.range_bar);self.range_bar.hide()
        try:self.sheet.horizontalHeader().customContextMenuRequested.disconnect()
        except TypeError:pass
        self.sheet_model=WorksheetModel(self);self.sheet.setModel(self.sheet_model);self.sheet.setHorizontalHeader(WorksheetHeader(self));self.sheet.setVerticalHeader(WorksheetVerticalHeader(self.sheet));self.sheet.setItemDelegate(WorksheetDelegate(self.sheet))
        self.range_left.valueChanged.connect(lambda:self.sheet.horizontalHeader().viewport().update());self.range_right.valueChanged.connect(lambda:self.sheet.horizontalHeader().viewport().update())
        self.sheet.horizontalHeader().setDefaultSectionSize(126);self.sheet.horizontalHeader().setMinimumSectionSize(72);self.sheet.verticalHeader().setDefaultSectionSize(27)
        self.sheet.setAlternatingRowColors(False);self.sheet.setStyleSheet('QTableView {background:#fff9f1;color:#29261f;gridline-color:#d4cfc5;selection-background-color:#e2d8c2;selection-color:#25211c;border:0;} QHeaderView::section {background:#e9e4da;color:#30291e;padding:5px;font-weight:600;} QTableCornerButton::section {background:#e9e4da;border:1px solid #c7bfae;}')
        self.sheet.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.sheet.customContextMenuRequested.connect(self.sheet_cell_menu);self.sheet.selectionModel().currentChanged.connect(self.sheet_current_changed)
        self.sheet_copy=QW.QShortcut(QG.QKeySequence.Copy,self.sheet);self.sheet_copy.setContext(QC.Qt.WidgetWithChildrenShortcut);self.sheet_copy.activated.connect(self.copy_sheet_selection)
        page=QW.QWidget();self.sheet_inspector=QW.QVBoxLayout(page);self.sheet_inspector.setContentsMargins(10,10,10,10)
        self.sheet_description=QW.QLabel();self.sheet_description.setWordWrap(True);self.sheet_inspector.addWidget(self.sheet_description)
        self.sheet_sources=QW.QTreeWidget();self.sheet_sources.setHeaderLabels(['列','来源']);self.sheet_sources.setRootIsDecorated(False);self.sheet_sources.setMinimumHeight(160);self.sheet_sources.itemClicked.connect(self.locate_sheet_source);self.sheet_inspector.addWidget(self.sheet_sources,1)
        self.contents.itemExpanded.connect(lambda item:self.folder_icon_changed(item,True));self.contents.itemCollapsed.connect(lambda item:self.folder_icon_changed(item,False))
        self.sheet_links_note=QW.QLabel('锁链表示本列的来源关联；解除后保留当前数值。原始文件备份不改写。');self.sheet_links_note.setWordWrap(True);self.sheet_inspector.addWidget(self.sheet_links_note)
        scroll=QW.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);self.sheet_inspector_index=self.right_stack.addWidget(scroll)
        self._sheet_ready=True;self.update_sheet()
    def ensure_state(self):
        state=super().ensure_state()
        if getattr(self,'_speake_ready',False):
            for group in self.workspace_groups():
                members=group_spectra(self.project,group['id']);ids={s.id for s in members}
                if ids and not any(ids.intersection(f['inputs']) for f in self.figures()):self.default_figures(group)
        return state
    def default_figures(self,group):
        figures=super().default_figures(group)
        if figures:figures[0]['name']=group['name']
        return figures
    def update_sheet(self):
        if not getattr(self,'_sheet_ready',False):return super().update_sheet()
        group=self.current_group();members=group_spectra(self.project,group['id']) if group else [];self.sheet_model.set_group(members)
        self.sheet_note.setText('来源表只读；粗框标记已参与汇总的列。右键进入范围编辑。' if self.sheet_model.source_table else '特殊表头固定黄色；数值与行号右对齐。拖动列头选择多列，右键可解除链接；解除不删数值。')
        self.sheet_sources.clear()
        for i,c in enumerate(self.sheet_model.records):
            source=c.get('source') if self.sheet_model.linked(i) else None
            table=next((t for t in self.project.tables if source and t['id']==source['table']),None)
            item=QW.QTreeWidgetItem([links.letter(i)+'('+c['role']+')',(table['name']+' / '+links.letter(source['index'])) if table else '未参与汇总' if self.sheet_model.source_table else '独立列'])
            item.setData(0,QC.Qt.UserRole,source);item.setIcon(0,icon('link' if source else 'table','#baa875'));self.sheet_sources.addTopLevelItem(item)
        self.sheet_sources.header().setSectionResizeMode(1,QW.QHeaderView.Stretch)
        name=self.sheet_model.source_table['name'] if self.sheet_model.source_table else group['name'] if group else '未选择数据组'
        self.sheet_description.setText('<b>'+name.replace('&','&amp;').replace('<','&lt;')+'</b><br>列来源')
        if self.document_mode=='table':self.right_stack.setCurrentIndex(self.sheet_inspector_index)
    def sheet_current_changed(self,index,old):
        if not getattr(self,'_sheet_ready',False):return super().sheet_current_changed(index,old)
        if index.isValid() and index.column()<len(self.sheet_model.records):
            sid=self.sheet_model.records[index.column()].get('sid')
            if sid:self.current_sid=sid
    def install_page_zoom(self):
        from .page_view import PageView
        layout=self.document_stack.widget(0).layout();layout.removeWidget(self.aspect_host);self.page_view=PageView(self.aspect_host);layout.addWidget(self.page_view,1)
        toolbar=self.plot.toolbar;toolbar._actions['zoom'].setIcon(icon('data_plus'));toolbar._actions['zoom'].setToolTip('数据放大：框选改变 X/Y 坐标范围')
        for action in toolbar.actions():
            if action.text()=='缩小':action.setIcon(icon('data_minus'));action.setToolTip('数据缩小：改变 X/Y 坐标范围')
        anchor=next((a for a in self.mainbar.actions() if self.mainbar.widgetForAction(a) is not None and self.mainbar.widgetForAction(a).objectName()=='navigationSpacer'),None)
        separator=QW.QAction(self);separator.setSeparator(True);self.mainbar.insertAction(anchor,separator);self.page_zoom_actions={}
        for key,label in [('in','画布视区放大'),('out','画布视区缩小'),('reset','画布视区复原 100%')]:
            action=self.action(label,lambda checked=False,key=key:self.zoom_page(key));action.setIcon(icon('page_'+key));action.setToolTip(label+'；仅改变屏幕视图，不改 X/Y 范围和导出图');self.mainbar.insertAction(anchor,action);self.page_zoom_actions[key]=action
    def zoom_page(self,key):
        getattr(self.page_view,{'in':'zoom_in','out':'zoom_out','reset':'reset'}[key])();self.status_text.setText(f'画布视区 {self.page_view.factor:.0%}；X/Y 坐标范围及导出图不变。')
    def content_clicked(self,item,col):
        data=item.data(0,QC.Qt.UserRole)
        if data and data[0] in ('group','spectrum'):
            self.sheet_source_sid=data[1] if data[0]=='spectrum' else None;self.exit_source_range()
        return super().content_clicked(item,col)
    def show_sheet(self):
        if not getattr(self,'_sheet_ready',False):return super().show_sheet()
        self.save_current_figure();self.document_mode='table';self.figure_tabs.hide();self.document_stack.setCurrentIndex(1);self.update_sheet()
    def open_figure(self,identifier,save=True):
        result=super().open_figure(identifier,save)
        if getattr(self,'_sheet_ready',False):self.right_stack.setCurrentIndex(0 if self.stage=='raw' else 1)
        return result
    def set_stage(self,stage,save=True):
        result=super().set_stage(stage,save)
        if getattr(self,'_sheet_ready',False) and self.document_mode=='table':self.right_stack.setCurrentIndex(self.sheet_inspector_index)
        return result
    def remember_session(self):
        super().remember_session()
        if hasattr(self,'workspace_state') and self.active_project in self.workspace_state.get('sessions',{}):self.workspace_state['sessions'][self.active_project]['sheet_source_sid']=self.sheet_source_sid
    def restore_session(self):
        self.sheet_source_sid=self.workspace_state.get('sessions',{}).get(self.active_project,{}).get('sheet_source_sid');return super().restore_session()
    def refresh_tree(self,select=None,checked=None):
        result=super().refresh_tree(select,checked)
        if getattr(self,'_speake_ready',False):
            for i in range(self.project_tree.topLevelItemCount()):
                item=self.project_tree.topLevelItem(i);item.setIcon(0,icon('folder_open' if item.data(0,QC.Qt.UserRole)==self.active_project else 'folder'))
            for item in self.tree_entries():
                data=item.data(0,QC.Qt.UserRole)
                if data and data[0]=='figure':item.setIcon(0,icon('picture'))
                elif data and data[0]=='folder':item.setIcon(0,icon('folder_open' if item.isExpanded() else 'folder'))
                elif data and data[0]=='spectrum' and links.table_for(self.project,self.project.spectrum(data[1])):item.setText(1,'原始表')
            if self.document_mode=='table':
                key=('spectrum',self.sheet_source_sid) if self.sheet_source_sid else ('group',self.active_group)
                entry=next((i for i in self.tree_entries() if i.data(0,QC.Qt.UserRole)==key),None)
                if entry:self.contents.blockSignals(True);self.contents.setCurrentItem(entry);self.contents.blockSignals(False)
        return result
    def folder_icon_changed(self,item,opened):
        data=item.data(0,QC.Qt.UserRole)
        if data and data[0]=='folder':item.setIcon(0,icon('folder_open' if opened else 'folder'))
    def selected_sheet_columns(self):return sorted({i.column() for i in self.sheet.selectionModel().selectedIndexes()}) or ([self.sheet.currentIndex().column()] if self.sheet.currentIndex().isValid() else [])
    def worksheet_change(self,label,callback):
        group=self.current_group()
        if not group:raise ValueError('请先选择一个数据组。')
        sheet=links.ensure_sheet(self.project,group);before=copy.deepcopy(sheet);old_ids={s.id for s in self.project.spectra}
        result=callback(group);after=copy.deepcopy(group['worksheet'])
        if before!=after:
            self.command_past.append(dict(kind='worksheet',group=group['id'],before=before,after=after,added=[s.id for s in self.project.spectra if s.id not in old_ids],label=label));self.command_future=[];self.mark_dirty(label);self.refresh_tree();self.update_sheet();self.sheet.horizontalHeader().viewport().update()
        return result
    def apply_command(self,command,side):
        if command['kind']!='worksheet':return super().apply_command(command,side)
        group=next(g for g in self.project.groups if g['id']==command['group']);group['worksheet']=copy.deepcopy(command[side])
        for sid in command.get('added',[]):self.project.spectrum(sid).metadata['archived']=side=='before'
        self.mark_dirty(('撤销：' if side=='before' else '重做：')+command['label']);self.refresh_tree();self.update_sheet()
    def unlink_sheet_columns(self,columns=None):
        indices=self.selected_sheet_columns() if columns is None else columns;model=self.sheet_model;group=self.current_group()
        if not indices or not group:return
        if model.source_table:
            ids=[c['id'] for c in links.ensure_sheet(self.project,group)['columns'] if c.get('source') and c['source']['table']==model.source_table['id'] and c['source']['index'] in indices]
        else:ids=[model.records[i]['id'] for i in indices]
        count=self.worksheet_change('解除列来源链接',lambda g:links.unlink(self.project,g,ids));self.status_text.setText(f'已解除 {count} 列链接；数值和现有图件保留，可撤销。')
    def sheet_header_menu(self,pos):
        header=self.sheet.horizontalHeader();col=header.logicalIndexAt(pos)
        if col>=0 and col not in self.selected_sheet_columns():header.select_columns(col,col)
        menu=QW.QMenu(self);menu.addAction(icon('unlink'),'解除链接（保留数值）',lambda:self.invoke(self.unlink_sheet_columns));menu.addAction(icon('table'),'复制所选数据',self.copy_sheet_selection)
        if self.sheet_model.source_table:menu.addAction('更改框选数据范围…',lambda:self.invoke(self.edit_source_range))
        else:menu.addAction(icon('add_column'),'添加新列（末尾）',lambda:self.invoke(self.add_sheet_column))
        menu.exec_(header.mapToGlobal(pos))
    def sheet_cell_menu(self,pos):
        menu=QW.QMenu(self);menu.addAction('复制所选数据／特殊表头',self.copy_sheet_selection)
        if self.sheet_model.source_table:menu.addAction('更改框选数据范围…',lambda:self.invoke(self.edit_source_range))
        else:
            menu.addAction('解除所选列链接（保留数值）',lambda:self.invoke(self.unlink_sheet_columns));menu.addAction('添加新列（末尾）',lambda:self.invoke(self.add_sheet_column))
            menu.addAction('工作 Y 列计算（旧版 X/Y 语法）…',lambda:self.invoke(self.legacy_sheet_formula))
        menu.exec_(self.sheet.viewport().mapToGlobal(pos))
    def copy_sheet_selection(self):
        indices=self.sheet.selectedIndexes()
        if not indices:return
        lookup={(i.row(),i.column()):str(i.data() or '') for i in indices};rows=range(min(r for r,c in lookup),max(r for r,c in lookup)+1);cols=range(min(c for r,c in lookup),max(c for r,c in lookup)+1)
        QW.QApplication.clipboard().setText('\n'.join('\t'.join(lookup.get((r,c),'') for c in cols) for r in rows))
    def edit_source_range(self):
        model=self.sheet_model
        if not model.source_table:raise ValueError('请先点击左侧数据项，查看原始导入表。')
        sheet=links.ensure_sheet(self.project,self.current_group());candidates=[b for b in sheet['blocks'] if b['table']==model.source_table['id']]
        selected=self.selected_sheet_columns()
        def block_indices(block):return [c['source']['index'] for c in sheet['columns'] if c.get('block')==block['id'] and c.get('source')]
        block=next((b for b in candidates if any(i in selected for i in block_indices(b))),next(iter(candidates),None))
        if not block:raise ValueError('此表没有现有来源框，请先将数据列加入汇总。')
        indices=block_indices(block)
        if not indices:raise ValueError('此表的链接已全部解除；可撤销解除操作后再扩展。')
        self.range_block=block['id']
        for spin in (self.range_left,self.range_right):spin.setRange(1,len(model.records));spin.setPrefix('第 ');spin.setSuffix(' 列')
        self.range_left.setValue(min(indices)+1);self.range_right.setValue(max(indices)+1);self.range_bar.show();self.sheet.horizontalHeader().range_edit=True;self.sheet.horizontalHeader().viewport().update();self.status_text.setText('拖动来源框左右边界，或输入边界列号，再点“应用扩展”；不自动删除原列。')
    def apply_source_range(self):
        if not hasattr(self,'range_block'):return
        added=self.worksheet_change('扩展来源框',lambda group:links.expand(self.project,group,self.range_block,self.range_left.value()-1,self.range_right.value()-1));self.exit_source_range();self.status_text.setText(f'新增 {len(added)} 条 Y 数据；已有列与图件身份不变，列字母按新位置显示。')
    def exit_source_range(self):
        if hasattr(self,'range_bar'):self.range_bar.hide();self.sheet.horizontalHeader().range_edit=False;self.sheet.horizontalHeader().viewport().update()
    def add_sheet_column(self):
        if self.sheet_model.source_table:raise ValueError('原始导入表保留原状；请选择左侧数据组，向汇总表添加列。')
        self.worksheet_change('在汇总末尾添加空列',lambda group:links.add_blank(self.project,group))
    def sheet_add_menu(self):
        menu=QW.QMenu(self);menu.addAction('添加空列（汇总末尾）',lambda:self.invoke(self.add_sheet_column));menu.addAction('重新指定导入列…',lambda:self.invoke(self.remap_table));menu.exec_(self.data_toolbar.mapToGlobal(QC.QPoint(self.data_toolbar.width()-120,self.data_toolbar.height())))
    def sheet_format(self,key):
        if self.sheet_model.source_table:raise ValueError('原始导入表只读。请点击左侧数据组，设置汇总列样式。')
        chosen=self.selected_sheet_columns()
        if not chosen:return
        value=True
        if key in ('color','background'):
            color=QW.QColorDialog.getColor(QG.QColor('#fff9f1' if key=='background' else '#29261f'),self,'仅设置数据区底色；黄色特殊表头固定' if key=='background' else '数据文字颜色')
            if not color.isValid():return
            value=color.name()
        else:value=not all(self.sheet_model.records[i].get('format',{}).get(key,False) for i in chosen)
        ids={self.sheet_model.records[i]['id'] for i in chosen}
        def apply(group):
            for col in group['worksheet']['columns']:
                if col['id'] in ids:col.setdefault('format',{})[key]=value
        self.worksheet_change('设置数据列样式',apply)
    def sheet_role(self,role):
        if self.sheet_model.source_table:raise ValueError('原始导入列角色保留。请在汇总表指定角色，或重新指定导入 X/Y。')
        ids={self.sheet_model.records[i]['id'] for i in self.selected_sheet_columns()}
        def apply(group):
            for col in group['worksheet']['columns']:
                if col['id'] in ids:col['role']=role
        self.worksheet_change('设置汇总列角色',apply);self.status_text.setText('已设置表格列角色；现有图件仍按固定数据标识引用，不自动换列。')
    def sheet_label_symbol(self,symbol):
        index=self.sheet.currentIndex()
        if not index.isValid() or index.row() not in (0,1,2):raise ValueError('请选择长名称、单位或注释单元格，再插入符号。')
        self.sheet_model.setData(index,str(index.data() or '')+symbol)
    def sheet_filter_help(self):QW.QMessageBox.information(self,'表格筛选','本轮保留筛选入口。筛选表达式与公式引用语法尚待确定；现有分析筛选可从“分析模块”进入。')
    def legacy_sheet_formula(self):
        if self.stage=='raw' or getattr(self,'data_version','current')=='raw':raise ValueError('请在数据清洗等工具中编辑当前工作数据；原始备份保持只读。')
        ids={self.sheet_model.records[i].get('sid') for i in self.selected_sheet_columns() if self.sheet_model.records[i]['kind']=='Y'}-{None}
        if not ids:raise ValueError('请先选择有谱数据的 Y 列。')
        expression,ok=QW.QInputDialog.getText(self,'旧版工作 Y 列计算','只使用本列 X/Y，例如 Y * 2；新列引用语法仍待定。')
        if ok and expression.strip():self.apply_data_ops({sid:dict(kind='formula',expression=expression) for sid in ids},'旧版 Y 列公式')
    def locate_sheet_source(self,item,col):
        source=item.data(0,QC.Qt.UserRole)
        if not source:return
        sp=next((s for s in self.workspace_spectra() if s.metadata.get('source_table')==source['table']),None)
        if sp:self.current_sid=sp.id;self.sheet_source_sid=sp.id;self.show_sheet()
