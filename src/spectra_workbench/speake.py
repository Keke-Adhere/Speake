"""Speake 1.0.0: a native workbench retaining the established analysis modules."""
from __future__ import annotations
import copy,json
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from .app import Workbench,APP_STYLE
from .core import Project,uid,DEFAULT_STYLE
from .widgets import button,note
from .speake_data import STAGES,STAGE_LABELS,ensure_workspace,workspace_groups,group_spectra,copy_group,pipeline
from .speake_widgets import Segments,PaneSplitter,AspectHost,SheetModel,icon
from .speake_canvas import CanvasMixin
from .speake_clean import CleanMixin
from .speake_shared import SharedWorkspaceMixin
from .speake_interaction import ObjectInteractionMixin
from .speake_sheets import WorksheetMixin
from .speake_practical import PracticalWorkbenchMixin
from .speake_workflow import WorkflowWorkbenchMixin
from .speake_tracking import TrackingWorkbenchMixin
from .speake_point_editor import PointEditorMixin
from .speake_fitting import FitWorkspaceMixin

STYLE='''
QWidget {font-size:11pt;}
QMainWindow,QDialog,QWidget {background:#3c3c3c;color:#ececec;}
QToolBar {background:#303030;spacing:3px;padding:3px;}
QTreeView,QTableView {background:#333;alternate-background-color:#3d3d3d;selection-background-color:#57534b;gridline-color:#5b5b5b;}
QHeaderView::section {background:#454545;color:#ededed;padding:4px;}
QPushButton {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #333,stop:1 #505050);border:1px solid #6a6a6a;border-radius:5px;padding:5px 7px;}
QPushButton:hover {border-color:#aaa;background:#555;}
QPushButton[primary=true] {color:#e6cb8d;border:1px solid #d9bd7c;background:#4a4740;}
QToolButton[segment] {padding:4px 7px;border:1px solid #707070;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #333,stop:1 #505050);margin:0;}
QToolButton[segment=first] {border-top-left-radius:15px;border-bottom-left-radius:15px;}
QToolButton[segment=last] {border-top-right-radius:15px;border-bottom-right-radius:15px;}
QToolButton[segment]:checked {border:1px solid #e5ae68;background:#625c51;}
QToolButton#segmentButton {padding:4px 7px;border:1px solid #707070;border-radius:0;background:#444;}
QToolButton#segmentButton[segment=first] {border-top-left-radius:15px;border-bottom-left-radius:15px;}
QToolButton#segmentButton[segment=last] {border-top-right-radius:15px;border-bottom-right-radius:15px;}
QToolButton#segmentButton:checked {border:1px solid #e5ae68;background:#625c51;}
QToolButton[analysisEntry=true] {border:1px solid #858585;border-radius:15px;padding:5px 10px;background:#444;}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#303030;color:#eee;border:1px solid #707070;}
QToolBar#plotToolbar {background:#303030;padding:2px;spacing:2px;}
QToolBar#plotToolbar QToolButton {padding:3px;}
QTabBar::tab:selected {background:#565149;border-top:1px solid #c5a368;}
QGroupBox {border-color:#666;} QGroupBox::title {color:#dbc28a;}
QLabel[note=true] {color:#c7c7c7;font-size:10pt;}
QLabel[panelHeading=true] {font-size:12pt;font-weight:700;padding:3px 0;}
'''

class LegacySpeakeWorkbench(CanvasMixin,CleanMixin,Workbench):
    def __init__(self):
        if not QG.QFontDatabase().families():
            for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf'):
                font=Path('C:/Windows/Fonts')/name
                if font.exists():QG.QFontDatabase.addApplicationFont(str(font))
        self._speake_ready=False;self._refreshing=False;self.stage='raw';self.document_mode='graph';self.active_group=None;self.active_figure=None;self.current_sid=None;self.selected_object=None;self.command_past=[];self.command_future=[];self.selector=None;self.draw_gesture=None
        super().__init__();self.display_settings.style=APP_STYLE+STYLE;self.display_settings.apply();self.tabs.setMinimumWidth(180);self.tabs.setMaximumWidth(600)
        self.display_settings.results_action.setChecked(False);self.results.hide();self.set_stage(self.workspace_state.get('stage','raw'),save=False)
        self.plot.canvas.setFocusPolicy(QC.Qt.StrongFocus);self.plot.canvas.installEventFilter(self)
        self.delete_content=QW.QShortcut(QG.QKeySequence.Delete,self.contents);self.delete_content.setContext(QC.Qt.WidgetWithChildrenShortcut);self.delete_content.activated.connect(lambda:self.invoke(self.archive_content))
        self.project_tree.itemDoubleClicked.connect(self.rename_subproject)
    def build_ui(self):
        Workbench.build_ui(self)
        self._legacy_bin=QW.QWidget(self);self._legacy_bin.hide();old=self.takeCentralWidget();old.setParent(self._legacy_bin)
        self.workspace_state=ensure_workspace(self.project);self.active_project=self.workspace_state['active_project']
        self.mainbar.clear();self.mainbar.setIconSize(QC.QSize(19,19))
        for name,menu in [('编辑',self.edit_menu),('显示',None),('帮助',self.help_menu)]:
            b=QW.QToolButton();b.setObjectName('mainMenuEntry');b.setText(name);b.setPopupMode(QW.QToolButton.InstantPopup)
            if menu:b.setMenu(menu)
            if name=='显示':self.display_button=b
            self.mainbar.addWidget(b)
        self.mainbar.addSeparator();self.pre_nav=Segments([('raw','原始数据','raw'),('clean','清洗','clean')]);self.post_nav=Segments([('fit','拟合','fit'),('track','追踪','track'),('plot','绘图','plot')]);self.pre_nav.changed.connect(self.set_stage);self.post_nav.changed.connect(self.set_stage);self.mainbar.addWidget(self.pre_nav);self.mainbar.addSeparator();self.mainbar.addWidget(self.post_nav)
        spacer=QW.QWidget();spacer.setSizePolicy(QW.QSizePolicy.Expanding,QW.QSizePolicy.Preferred);self.mainbar.addWidget(spacer)
        module=QW.QToolButton();module.setText('分析模块');module.setIcon(icon('module'));module.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon);module.setProperty('analysisEntry',True);module.setPopupMode(QW.QToolButton.InstantPopup);menu=QW.QMenu(module)
        for text,callback in [('原始数据加和',self.open_raw_sum),('通用曲线',lambda:self.analysis('polynomial')),('峰参数处理 / 统计分析',self.open_dioptas),('P–V 拟合',lambda:self.analysis('PV')),('项目数据表 / 列计算',self.project_data)]:menu.addAction(self.action(text,callback))
        module.setMenu(menu);self.analysis_button=module;self.mainbar.addWidget(module)
        brand=QW.QToolBar('Speake');brand.setMovable(False);brand.setFixedHeight(36);self.insertToolBar(self.mainbar,brand);self.insertToolBarBreak(self.mainbar)
        asset=Path(__file__).parent/'assets'/'speake.png';self.setWindowIcon(QG.QIcon(str(asset)));mark=QW.QLabel();mark.setPixmap(QG.QPixmap(str(asset)).scaled(26,26,QC.Qt.KeepAspectRatio,QC.Qt.SmoothTransformation));brand.addWidget(mark);self.logo=QW.QLabel('Speake');brand.addWidget(self.logo);brand.addWidget(note('光谱分析工具'));brand.addSeparator();self.document_label=QW.QLabel('未命名项目');brand.addWidget(self.document_label)
        central=QW.QWidget();root=QW.QVBoxLayout(central);root.setContentsMargins(0,0,0,0);root.setSpacing(0);self.setCentralWidget(central);self.workspace_scroll=central
        self.splitter=PaneSplitter();root.addWidget(self.splitter,1)
        left=QW.QWidget();ll=QW.QVBoxLayout(left);ll.setContentsMargins(3,0,3,0);ll.setSpacing(3);self.left_split=QW.QSplitter(QC.Qt.Vertical)
        top=QW.QWidget();tl=QW.QVBoxLayout(top);tl.setContentsMargins(0,0,0,0);row=QW.QHBoxLayout();self.project_manager_label=QW.QLabel('项目管理器');self.project_manager_label.setProperty('panelHeading',True);row.addWidget(self.project_manager_label);row.addStretch();tl.addLayout(row);self.project_tree=QW.QTreeWidget();self.project_tree.setHeaderHidden(True);self.project_tree.itemClicked.connect(self.project_selected);self.project_tree.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.project_tree.customContextMenuRequested.connect(self.project_menu);tl.addWidget(self.project_tree);self.left_split.addWidget(top)
        bottom=QW.QWidget();bl=QW.QVBoxLayout(bottom);bl.setContentsMargins(0,0,0,0);row=QW.QHBoxLayout();self.contents_label=QW.QLabel('原始数据');self.contents_label.setProperty('panelHeading',True);row.addWidget(self.contents_label);row.addStretch()
        bl.addLayout(row);self.pull_button=button('从前序功能区复制…',self.pull_data);bl.addWidget(self.pull_button)
        self.contents=QW.QTreeWidget();self.contents.setHeaderLabels(['名称','类型']);self.contents.setColumnWidth(0,160);self.contents.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.contents.itemClicked.connect(self.content_clicked);self.contents.itemChanged.connect(self.content_checked);self.contents.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.contents.customContextMenuRequested.connect(self.content_menu);bl.addWidget(self.contents);self.left_split.addWidget(bottom);self.left_split.setSizes([160,650]);ll.addWidget(self.left_split,1);self.splitter.addWidget(left)
        center=QW.QWidget();cl=QW.QVBoxLayout(center);cl.setContentsMargins(0,0,0,0);cl.setSpacing(0);self.figure_tabs=QW.QTabBar();self.figure_tabs.setExpanding(False);self.figure_tabs.currentChanged.connect(self.figure_tab_changed);cl.addWidget(self.figure_tabs)
        self.document_stack=QW.QStackedWidget();graph=QW.QWidget();gl=QW.QHBoxLayout(graph);gl.setContentsMargins(0,0,0,0);gl.setSpacing(0)
        toolbar=self.plot.toolbar;toolbar.setParent(graph);toolbar.setOrientation(QC.Qt.Vertical);toolbar.setFixedWidth(36);toolbar.setMaximumHeight(16777215)
        actions=toolbar.actions();save=toolbar._actions['save_figure'];toolbar.removeAction(save);toolbar.insertAction(actions[0],save)
        for key,fn in [('back',self.undo),('forward',self.redo)]:
            a=toolbar._actions[key];a.triggered.disconnect();a.triggered.connect(lambda checked,f=fn:self.invoke(f));a.setIcon(icon('undo' if key=='back' else 'redo'))
        for key in ('home','fit_x','fit_y'):
            a=toolbar._actions[key];a.triggered.disconnect();a.triggered.connect(lambda checked,k=key:self.adapt_view(k))
        zoom=toolbar._actions['zoom'];zoom.setIcon(icon('plus'));zoom.setToolTip('放大：框选区域');zb=toolbar.widgetForAction(zoom);zb.setMinimumWidth(28);zb.setMenu(None);zb.setPopupMode(QW.QToolButton.DelayedPopup)
        out=self.action('缩小',lambda:self.set_mode('zoom_out'));out.setIcon(icon('minus'));toolbar.insertAction(toolbar._actions['edit_plot'],out)
        move=self.action('上下移动单条曲线',lambda:self.set_mode('curve'));move.setIcon(icon('curve'));toolbar.insertAction(toolbar._actions['edit_plot'],move);edit=toolbar._actions['edit_plot'];edit.setVisible(True);edit.setIcon(icon('pointer'));edit.triggered.disconnect();edit.triggered.connect(lambda:self.set_mode('browse'));toolbar.setIconSize(QC.QSize(22,22))
        for a in (zoom,toolbar._actions['pan']):a.triggered.connect(self.stop_selectors)
        gl.addWidget(toolbar,0,QC.Qt.AlignTop);self.plot.layout().removeWidget(self.mode_label);self.mode_label.setParent(self._legacy_bin);self.aspect_host=AspectHost(self.plot);gl.addWidget(self.aspect_host,1);self.document_stack.addWidget(graph)
        self.table_page=QW.QWidget();sl=QW.QVBoxLayout(self.table_page);sl.setContentsMargins(3,3,3,3);sl.setSpacing(4);row=QW.QHBoxLayout();row.addWidget(QW.QLabel('fx'));self.column_formula=QW.QLineEdit('Y * 1.05');row.addWidget(self.column_formula,1);self.formula_scope=QW.QComboBox();self.formula_scope.addItems(['当前 Y 列','本组全部 Y']);row.addWidget(self.formula_scope);self.formula_button=button('计算列',self.apply_formula);row.addWidget(self.formula_button);self.mapping_button=button('指定 X/Y…',self.remap_table);row.addWidget(self.mapping_button);sl.addLayout(row)
        self.sheet_model=SheetModel(self);self.sheet=QW.QTableView();self.sheet.setModel(self.sheet_model);self.sheet.setAlternatingRowColors(True);self.sheet.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.sheet.setSelectionBehavior(QW.QAbstractItemView.SelectItems);self.sheet.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Interactive);self.sheet.horizontalHeader().setDefaultSectionSize(112);self.sheet.horizontalHeader().setContextMenuPolicy(QC.Qt.CustomContextMenu);self.sheet.horizontalHeader().customContextMenuRequested.connect(lambda pos:self.remap_table());sl.addWidget(self.sheet,1);self.sheet.selectionModel().currentChanged.connect(self.sheet_current_changed);self.sheet_note=note('');sl.addWidget(self.sheet_note);self.document_stack.addWidget(self.table_page)
        self.center_split=QW.QSplitter(QC.Qt.Vertical);self.center_split.addWidget(self.document_stack);self.results.setParent(self.center_split);self.center_split.addWidget(self.results);self.center_split.setSizes([800,0]);cl.addWidget(self.center_split,1);self.splitter.addWidget(center)
        legacy_clean=self.tabs.widget(0);self.tabs.removeTab(0);legacy_clean.setParent(self._legacy_bin);new_clean=self.make_speake_clean();self.tabs.insertTab(0,new_clean,'清洗');self.tabs.tabBar().hide();self.tabs.setMinimumSize(0,0);self.tabs.setMaximumWidth(16777215)
        self.raw_page,self.raw_layout=self.panel();self.raw_layout.addWidget(button('导入数据 / 指定 X/Y…',self.import_files,True));self.raw_layout.addWidget(button('重新指定原始表列…',self.remap_table));self.raw_layout.addWidget(button('新建原始数据组',self.new_group));self.raw_layout.addWidget(button('重命名组 / 谱',self.rename_selected));self.raw_layout.addWidget(button('恢复被移除的数据…',self.restore_archived));self.raw_layout.addWidget(button('压力 / 温度 / 批量命名…',self.batch_metadata));self.raw_layout.addWidget(note('原始备份只读；清洗及后续功能从此复制独立数据。点击左侧数据看表格，点击图件看图像。'));self.raw_layout.addStretch()
        self.right_stack=QW.QStackedWidget();self.right_stack.addWidget(self.raw_page);self.right_stack.addWidget(self.tabs);self.right_stack.setMinimumWidth(180);self.splitter.addWidget(self.right_stack);self.splitter.setStretchFactor(1,1);self.splitter.setSizes([190,900,280])
        self.display_panel=self.make_display_panel();self.phase_layouts={'raw':self.raw_layout,'clean':new_clean.widget().layout(),'fit':self.tabs.widget(1).widget().layout(),'track':self.tabs.widget(2).widget().layout(),'plot':self.tabs.widget(3).widget().layout()}
        self.track_rows=QW.QTreeWidget();self.track_rows.setHeaderLabels(['轨迹','锁定']);self.track_rows.setRootIsDecorated(False);self.track_rows.setMaximumHeight(170);self.track_rows.setMinimumHeight(75);self.track_rows.setColumnWidth(1,42);self.track_rows.header().setSectionResizeMode(0,QW.QHeaderView.Stretch);self.track_rows.itemClicked.connect(lambda item,col:self.track_combo.setCurrentIndex(self.track_combo.findData(item.data(0,QC.Qt.UserRole))));self.phase_layouts['track'].insertWidget(0,self.track_rows)
        self.project.style['legend']=False;self.legend.setChecked(False)
        status=QW.QHBoxLayout();status.setContentsMargins(5,2,5,2);self.progress.setMaximumWidth(130);status.addWidget(self.progress);status.addWidget(self.cancel_button);status.addWidget(self.status_text,1);root.addLayout(status)
        self.plot.canvas.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.plot.canvas.customContextMenuRequested.connect(self.graph_context);self.plot.editor_callback=self.open_graph_properties
        self.scope.setCurrentIndex(2);self.pre_nav.select('raw');self.splitter.splitterMoved.connect(lambda *args:self.remember_panes());self._speake_ready=True
    def invoke(self,fn):
        try:return fn()
        except Exception as e:self.error(e)
    def make_display_panel(self):
        group=QW.QGroupBox('显示 / 逐谱检查');layout=QW.QVBoxLayout(group);self.presentation=QW.QComboBox()
        for label,key in [('堆叠模式','stack'),('单谱模式','single'),('叠合模式','overlay')]:self.presentation.addItem(label,key)
        self.presentation.currentIndexChanged.connect(self.presentation_changed);layout.addWidget(self.presentation);row=QW.QHBoxLayout();row.addWidget(QW.QLabel('间距'));row.addWidget(self.offset);row.addWidget(button('自动',self.auto_offset));layout.addLayout(row)
        self.plot_kind=QW.QComboBox()
        for label,key in [('线图','line'),('点线图','both'),('点图','points')]:self.plot_kind.addItem(label,key)
        self.plot_kind.currentIndexChanged.connect(lambda:self.set_plot_kind(self.plot_kind.currentData()));layout.addWidget(self.plot_kind)
        row=QW.QHBoxLayout();row.addWidget(button('‹',lambda:self.step_spectrum(-1)));self.spectrum_position=QW.QLabel('');row.addWidget(self.spectrum_position,1);row.addWidget(button('›',lambda:self.step_spectrum(1)));layout.addLayout(row)
        layout.addWidget(self.norm_view);layout.addWidget(self.raw_view);layout.addWidget(QW.QLabel('处理 / 拟合范围'));layout.addWidget(self.scope);layout.addWidget(self.scope_count);layout.addWidget(button('图形属性…',self.open_graph_properties));return group
    def ensure_state(self):
        self.workspace_state=ensure_workspace(self.project);self.active_project=self.workspace_state['active_project'];return self.workspace_state
    def workspace_groups(self):return workspace_groups(self.project,self.stage,self.active_project)
    def workspace_spectra(self):
        gids={g['id'] for g in self.workspace_groups()}
        return [s for s in self.project.spectra if s.metadata.get('group_id') in gids and not s.metadata.get('archived')]
    def check_key(self):return self.active_project+':'+self.stage
    def checked_ids(self):
        if not hasattr(self,'workspace_state'):return []
        ids=self.workspace_state.setdefault('checks',{}).get(self.check_key())
        available=[s.id for s in self.workspace_spectra()];return available if ids is None else [s for s in ids if s in available]
    def current(self,required=True):
        sp=next((s for s in self.project.spectra if s.id==self.current_sid),None)
        if sp and sp in self.workspace_spectra():return sp
        members=self.workspace_spectra() if hasattr(self,'workspace_state') else []
        if members:return members[0]
        if required:raise ValueError('请选择当前功能区的数据；可从前序功能区复制。')
        return None
    def current_group(self):return next((g for g in self.workspace_groups() if g['id']==self.active_group),None) or next(iter(self.workspace_groups()),None)
    def targets(self):
        if not hasattr(self,'scope') or not hasattr(self,'workspace_state'):return []
        members=self.workspace_spectra();mode=self.scope.currentIndex()
        if mode==0:return [self.current(False)] if self.current(False) else []
        if mode==1:return [s for s in members if s.id in self.checked_ids()]
        if mode==2:
            group=self.current_group();return [s for s in members if group and s.metadata.get('group_id')==group['id'] and s.id in self.checked_ids()]
        return members
    def refresh_tree(self,select=None,checked=None):
        if not hasattr(self,'workspace_state'):return
        self.ensure_state()
        if checked is not None:self.workspace_state.setdefault('checks',{})[self.check_key()]=list(checked)
        if select:self.current_sid=select
        self._refreshing=True;Workbench.refresh_tree(self,select=select,checked=self.checked_ids());self._refreshing=False
        if not getattr(self,'_speake_ready',False):return
        self.project_tree.blockSignals(True);self.project_tree.clear()
        for p in self.workspace_state['projects']:
            item=QW.QTreeWidgetItem([p['name']]);item.setData(0,QC.Qt.UserRole,p['id']);item.setIcon(0,self.style().standardIcon(QW.QStyle.SP_DirIcon));self.project_tree.addTopLevelItem(item)
            if p['id']==self.active_project:self.project_tree.setCurrentItem(item)
        self.project_tree.blockSignals(False);self.contents.blockSignals(True);self.contents.clear();self.contents_label.setText(STAGE_LABELS[self.stage]);checked=set(self.checked_ids());folder_items={}
        for folder in self.workspace_state['folders']:
            if folder.get('project')!=self.active_project or folder.get('stage')!=self.stage or folder.get('archived'):continue
            item=QW.QTreeWidgetItem([folder['name'],'文件夹']);item.setData(0,QC.Qt.UserRole,('folder',folder['id']));item.setIcon(0,self.style().standardIcon(QW.QStyle.SP_DirIcon));self.contents.addTopLevelItem(item);folder_items[folder['id']]=item
        for g in self.workspace_groups():
            item=QW.QTreeWidgetItem([g['name'],'数据组']);item.setData(0,QC.Qt.UserRole,('group',g['id']));item.setIcon(0,icon('table','#8cc5b1'));item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable|QC.Qt.ItemIsTristate)
            parent=folder_items.get(g.get('folder'))
            if parent:parent.addChild(item)
            else:self.contents.addTopLevelItem(item)
            for sp in group_spectra(self.project,g['id']):
                child=QW.QTreeWidgetItem([sp.name,'数据']);child.setData(0,QC.Qt.UserRole,('spectrum',sp.id));child.setIcon(0,icon('table','#9bb9c9'));child.setFlags(child.flags()|QC.Qt.ItemIsUserCheckable);item.addChild(child);child.setCheckState(0,QC.Qt.Checked if sp.id in checked else QC.Qt.Unchecked)
            if g['id']==self.active_group:self.contents.setCurrentItem(item)
        self.figure_tabs.blockSignals(True)
        while self.figure_tabs.count():self.figure_tabs.removeTab(0)
        for f in self.figures():
            multi=f.get('presentation','stack')!='single' and len(f['inputs'])>1;image=icon('plot' if multi else 'fit','#ddc18a' if multi else '#a7c4e6');item=QW.QTreeWidgetItem([f['name'],'图像']);item.setIcon(0,image);item.setData(0,QC.Qt.UserRole,('figure',f['id']));self.contents.addTopLevelItem(item)
            index=self.figure_tabs.addTab(image,f['name']);self.figure_tabs.setTabData(index,f['id'])
            if f['id']==self.active_figure:self.figure_tabs.setCurrentIndex(index)
        self.figure_tabs.blockSignals(False);self.contents.blockSignals(False);self.refresh_mask_list();self.update_sheet()
    def current_changed(self,*args):
        if not getattr(self,'_speake_ready',False) or self._refreshing:return
        self.scope_changed();self.refresh_results()
    def select_spectrum(self,sid):
        self.current_sid=sid;sp=self.project.spectrum(sid);self.active_group=sp.metadata.get('group_id');self.scope_changed();self.update_position()
    def content_checked(self,item,col):
        if self.contents.signalsBlocked():return
        ids=[]
        iterator=QW.QTreeWidgetItemIterator(self.contents)
        while iterator.value():
            entry=iterator.value();data=entry.data(0,QC.Qt.UserRole)
            if data and data[0]=='spectrum' and entry.checkState(0)==QC.Qt.Checked:ids.append(data[1])
            iterator+=1
        self.workspace_state.setdefault('checks',{})[self.check_key()]=ids;self.scope_changed();self.mark_dirty();self.draw()
    def content_clicked(self,item,col):
        data=item.data(0,QC.Qt.UserRole)
        if not data:return
        kind,key=data
        if kind=='figure':self.open_figure(key)
        elif kind=='group':self.active_group=key;members=group_spectra(self.project,key);self.current_sid=members[0].id if members else None;self.show_sheet()
        elif kind=='spectrum':self.select_spectrum(key);self.show_sheet()
    def project_selected(self,item,col):
        self.save_current_figure();self.active_project=item.data(0,QC.Qt.UserRole);self.workspace_state['active_project']=self.active_project;self.active_group=None;self.current_sid=None;self.active_figure=None;self.set_stage(self.stage,save=False)
    def set_stage(self,stage,save=True):
        if stage not in STAGES:return
        if save:self.save_current_figure()
        self.stage=stage;self.workspace_state['stage']=stage;self.pre_nav.select(stage);self.post_nav.select(stage)
        for nav in (self.pre_nav,self.post_nav):
            if stage not in nav.buttons:nav.group.setExclusive(False);[b.setChecked(False) for b in nav.buttons.values()];nav.group.setExclusive(True)
        self.right_stack.setCurrentIndex(0 if stage=='raw' else 1)
        if stage!='raw':self.tabs.setCurrentIndex({'clean':0,'fit':1,'track':2,'plot':3}[stage])
        layout=self.phase_layouts[stage];self.display_panel.setParent(None);layout.insertWidget(max(0,layout.count()-1),self.display_panel);self.display_panel.show();self.pull_button.setVisible(stage!='raw');self.selected_object=None;self.mode='browse';self.preview={};self.stop_selectors();self.active_group=None;self.current_sid=None;self.active_figure=None
        self.refresh_tree();self.refresh_tracks();fig=next(iter(self.figures()),None)
        if fig:self.open_figure(fig['id'],save=False)
        else:self.document_mode='graph';self.document_stack.setCurrentIndex(0);self.figure_tabs.setVisible(False);self.draw()
        self.update_title();self.scope_changed()
    def figures(self):return [f for f in self.workspace_state['figures'] if f['project']==self.active_project and f['stage']==self.stage and not f.get('archived')]
    def figure_record(self):return next((f for f in self.figures() if f['id']==self.active_figure),None)
    def current_view(self):
        f=self.figure_record();return f.setdefault('view',{}) if f else self.workspace_state.setdefault('scratch_view',{})
    def make_figure(self,name,ids,presentation='stack'):
        f=dict(id=uid(),name=name,project=self.active_project,stage=self.stage,inputs=list(ids),presentation=presentation,style=copy.deepcopy(self.project.style),view={});self.workspace_state['figures'].append(f);return f
    def default_figures(self,group):
        ids=[s.id for s in group_spectra(self.project,group['id'])]
        return [self.make_figure(group['name']+' · '+name,ids,mode) for name,mode in [('堆叠预览','stack'),('单谱检查','single')]]
    def save_current_figure(self):
        f=self.figure_record()
        if f and self.document_mode=='graph':f['style']=copy.deepcopy(self.project.style);f['presentation']=self.presentation.currentData();f['inputs']=list(self.checked_ids());f['current_spectrum']=self.current_sid;f['view']['limits']=[list(self.plot.ax.get_xlim()),list(self.plot.ax.get_ylim())]
    def open_figure(self,identifier,save=True):
        if save:self.save_current_figure()
        f=next(f for f in self.figures() if f['id']==identifier);self.active_figure=identifier;self.project.style.update(copy.deepcopy(f['style']));self.load_style_controls();self.workspace_state.setdefault('checks',{})[self.check_key()]=list(f['inputs']);self.current_sid=f['inputs'][0] if f['inputs'] else None
        if f.get('current_spectrum') in f['inputs']:self.current_sid=f['current_spectrum']
        if self.current_sid:self.active_group=self.project.spectrum(self.current_sid).metadata.get('group_id')
        self.presentation.blockSignals(True);self.presentation.setCurrentIndex(max(0,self.presentation.findData(f.get('presentation','stack'))));self.presentation.blockSignals(False);self.only_current.blockSignals(True);self.only_current.setChecked(f.get('presentation')=='single');self.only_current.blockSignals(False);self.plot_kind.blockSignals(True);self.plot_kind.setCurrentIndex(max(0,self.plot_kind.findData(f['view'].get('plot_kind','line'))));self.plot_kind.blockSignals(False)
        self.document_mode='graph';self.document_stack.setCurrentIndex(0);self.figure_tabs.setVisible(True);self.refresh_tree();self.draw();self.aspect_host.fit(self.project.style['width']/self.project.style['height']);self.update_position()
    def figure_tab_changed(self,index):
        identifier=self.figure_tabs.tabData(index)
        if identifier and identifier!=self.active_figure:self.open_figure(identifier)
    def show_sheet(self):
        self.save_current_figure();self.active_figure=None;self.document_mode='table';self.figure_tabs.hide();self.document_stack.setCurrentIndex(1);self.update_sheet()
    def show_graph(self):
        if self.document_mode=='graph':return
        f=next((f for f in self.figures() if self.current_sid in f['inputs']),None)
        if f:self.open_figure(f['id'])
        else:
            ids=[s.id for s in self.targets()];f=self.make_figure('新图件',ids);self.open_figure(f['id'])
    def update_sheet(self):
        if not hasattr(self,'sheet_model'):return
        group=self.current_group();members=group_spectra(self.project,group['id']) if group else [];self.sheet_model.set_group(members);raw=self.stage=='raw';self.column_formula.setEnabled(not raw and bool(members));self.formula_button.setEnabled(not raw and bool(members));self.formula_scope.setEnabled(not raw and bool(members));self.sheet_note.setText(f'{self.sheet_model.rowCount()} 行；Y 空值 '+str(sum(np.isnan(s.data.y).sum() for s in members))+('。原始备份只读。' if raw else '。X 保留，空值跳过计算；双击 Y 单元格编辑。'))
    def sheet_current_changed(self,index,old):
        if index.isValid() and index.column()<len(self.sheet_model.columns):self.current_sid=self.sheet_model.columns[index.column()][1].id
    def apply_formula(self):
        group=self.current_group();specs=group_spectra(self.project,group['id']) if group else []
        if self.formula_scope.currentIndex()==0:
            index=self.sheet.currentIndex()
            if not index.isValid() or self.sheet_model.columns[index.column()][0]!='Y':raise ValueError('请先选择一个 Y 列单元格。')
            specs=[self.sheet_model.columns[index.column()][1]]
        self.apply_data_ops({s.id:dict(kind='formula',expression=self.column_formula.text()) for s in specs},'Y 列公式')
    def set_plot_kind(self,kind):
        if not getattr(self,'_speake_ready',False):return
        before=self.capture_view();self.current_view()['plot_kind']=kind;self.commit_view(before,'设置点线样式',redraw=True)
    def presentation_changed(self,index):
        if not getattr(self,'_speake_ready',False):return
        before=self.capture_view();self.only_current.blockSignals(True);self.only_current.setChecked(self.presentation.currentData()=='single');self.only_current.blockSignals(False);self.commit_view(before,'切换显示模式',redraw=True)
    def update_position(self):
        members=self.workspace_spectra();sp=self.current(False);i=members.index(sp) if sp in members else 0;self.spectrum_position.setText(f'{i+1 if members else 0}/{len(members)}')
    def step_spectrum(self,delta):
        members=self.workspace_spectra();sp=self.current(False)
        if not members:return
        i=members.index(sp) if sp in members else 0;self.current_sid=members[max(0,min(len(members)-1,i+delta))].id;self.presentation.setCurrentIndex(1);self.only_current.setChecked(True);self.update_position();self.draw()
    def auto_offset(self):
        spectra=self.display_spectra() or self.workspace_spectra();span=max([float(np.ptp(s.data.y[np.isfinite(s.data.y)])) for s in spectra if np.isfinite(s.data.y).any()] or [1.]);self.offset.setValue(span*1.12)
    def view_changed(self,*args):
        if not getattr(self,'_speake_ready',False):return
        before=self.capture_view();self.project.style.update(offset=self.offset.value(),normalized=self.norm_view.isChecked());self.commit_view(before,'调整堆叠显示',redraw=True)
    def remember_panes(self):
        sizes=self.splitter.sizes()
        for i in (0,2):
            if sizes[i]>0:self.splitter.remember[i]=sizes[i]
        self.workspace_state['pane_sizes']=sizes
    def capture_view(self):return dict(style=copy.deepcopy(self.project.style),view=copy.deepcopy(self.current_view()),presentation=self.presentation.currentData(),limits=[list(self.plot.ax.get_xlim()),list(self.plot.ax.get_ylim())])
    def restore_view(self,state):
        self.project.style=copy.deepcopy(state['style']);view=self.current_view();view.clear();view.update(copy.deepcopy(state['view']));view['limits']=state['limits'];self.load_style_controls();self.presentation.blockSignals(True);self.presentation.setCurrentIndex(max(0,self.presentation.findData(state['presentation'])));self.presentation.blockSignals(False);self.only_current.blockSignals(True);self.only_current.setChecked(state['presentation']=='single');self.only_current.blockSignals(False);self.draw();self.aspect_host.fit(self.project.style['width']/self.project.style['height'])
    def commit_view(self,before,label,redraw=False):
        if redraw:self.draw()
        after=self.capture_view();self.current_view()['limits']=after['limits']
        if before!=after:self.command_past.append(dict(kind='view',figure=self.active_figure,before=before,after=after,label=label));self.command_past=self.command_past[-80:];self.command_future=[];self.mark_dirty(label)
        self.plot.canvas.draw_idle()
    def data_snapshot(self,specs):return {sp.id:sp.current for sp in specs}
    def commit_data(self,before,label):
        after={sid:self.project.spectrum(sid).current for sid in before};self.command_past.append(dict(kind='data',before=before,after=after,label=label));self.command_future=[];self.preview={};self.mark_dirty(label);self.refresh_tree();self.refresh_results();self.draw(preserve=True);self.status_text.setText(label+'；X 与行数保留，可撤销。')
    def undo(self):
        if not self.command_past:
            if self.stage=='raw':return
            return Workbench.undo(self)
        command=self.command_past.pop();self.command_future.append(command);self.apply_command(command,'before')
    def redo(self):
        if not self.command_future:
            if self.stage=='raw':return
            return Workbench.redo(self)
        command=self.command_future.pop();self.command_past.append(command);self.apply_command(command,'after')
    def apply_command(self,command,side):
        if command['kind']=='data':
            for sid,index in command[side].items():self.project.spectrum(sid).current=index
            self.refresh_tree();self.draw(preserve=True)
        elif command['kind']=='archive':
            self.archive_target(command['object_kind'],command['id'])['archived']=command[side];self.refresh_tree();self.draw()
        else:
            figure=command.get('figure')
            if figure and figure!=self.active_figure:
                f=next((f for f in self.workspace_state['figures'] if f['id']==figure),None)
                if f:self.active_project=f['project'];self.workspace_state['active_project']=self.active_project;self.set_stage(f['stage']);self.open_figure(figure)
            self.restore_view(command[side])
        self.mark_dirty(('撤销：' if side=='before' else '重做：')+command['label']);self.refresh_mask_list();self.update_sheet()
    def adapt_view(self,target):
        before=self.capture_view()
        if target=='home':self.plot.reset_all()
        else:self.plot.adapt('x' if target=='fit_x' else 'y')
        self.commit_view(before,'自动适配视图')
    def apply_style(self):
        before=self.capture_view();Workbench.apply_style(self);self.commit_view(before,'编辑绘图样式',redraw=True)
    def save_plot(self,figure,name):
        from types import SimpleNamespace
        from .figure_export import FigureExportDialog
        FigureExportDialog(SimpleNamespace(figure=figure),self).exec_()
    def export_figure(self):
        if not self.visible:raise ValueError('请先勾选需要显示的谱。')
        self.save_plot(self.plot.figure,'Speake图件')
    def template_values(self):
        view=copy.deepcopy(self.current_view());ids=[sp.id for sp in self.visible]
        for key in ('curves','offsets','labels'):view[key]={str(ids.index(sid)):value for sid,value in view.get(key,{}).items() if sid in ids}
        view.pop('limits',None)
        return dict(style=copy.deepcopy(self.project.style),view=view,presentation=self.presentation.currentData(),format='Speake-template-1')
    def apply_template_values(self,template):
        from matplotlib.colors import is_color_like
        style=template.get('style',template)
        if not isinstance(style,dict) or not style.get('colors') or not all(is_color_like(c) for c in style['colors']):raise ValueError('模板格式或颜色无效。')
        before=self.capture_view();self.project.style.update(copy.deepcopy(style))
        if template.get('format')=='Speake-template-1':
            view=copy.deepcopy(template['view']);ids=[sp.id for sp in self.visible]
            for key in ('curves','offsets','labels'):view[key]={ids[int(index)]:value for index,value in view.get(key,{}).items() if str(index).isdigit() and int(index)<len(ids)}
            target=self.current_view();target.clear();target.update(view);self.presentation.blockSignals(True);self.presentation.setCurrentIndex(max(0,self.presentation.findData(template.get('presentation','stack'))));self.presentation.blockSignals(False);self.only_current.blockSignals(True);self.only_current.setChecked(self.presentation.currentData()=='single');self.only_current.blockSignals(False)
        self.load_style_controls();self.commit_view(before,'加载绘图模板',redraw=True);self.aspect_host.fit(self.project.style['width']/self.project.style['height'])
    def save_template(self):
        from .dataio import safe_name
        name,ok=QW.QInputDialog.getText(self,'保存模板','模板名称')
        if not ok or not name.strip():return
        self.templates_dir.mkdir(parents=True,exist_ok=True);path=self.templates_dir/(safe_name(name)+'.json')
        if path.exists() and QW.QMessageBox.question(self,'覆盖模板','已有同名模板，是否覆盖？')!=QW.QMessageBox.Yes:return
        template=self.template_values();path.write_text(json.dumps(template,ensure_ascii=False,indent=2),encoding='utf-8');self.project.templates[name]=template;self.mark_dirty('保存绘图模板',name=name)
    def load_template(self):
        templates=copy.deepcopy(self.project.templates)
        if self.templates_dir.exists():
            for path in self.templates_dir.glob('*.json'):
                try:templates.setdefault(path.stem,json.loads(path.read_text(encoding='utf-8')))
                except (ValueError,OSError):continue
        if not templates:raise ValueError('尚未保存绘图模板。')
        name,ok=QW.QInputDialog.getItem(self,'加载模板','模板',list(templates),0,False)
        if ok:self.apply_template_values(templates[name])
    def update_title(self):
        name=self.path.name if self.path else '未命名项目';self.setWindowTitle(('* ' if self.dirty else '')+name+' — Speake 1.0.0')
        if hasattr(self,'document_label'):self.document_label.setText(name)
    def collect_settings(self):
        self.save_current_figure();Workbench.collect_settings(self);self.workspace_state.update(stage=self.stage,active_project=self.active_project,pane_sizes=self.splitter.sizes(),left_sizes=self.left_split.sizes(),command_past=self.command_past[-80:],command_future=self.command_future[-80:])
    def reset_workspace(self):
        self.ensure_state();self.stage=self.workspace_state.get('stage','raw');self.current_sid=None;self.active_group=None;self.active_figure=None;self._speake_ready=False
        try:Workbench.reset_workspace(self)
        finally:self._speake_ready=True
        self.command_past=self.workspace_state.get('command_past',[]);self.command_future=self.workspace_state.get('command_future',[]);self.set_stage(self.stage,save=False);self.splitter.setSizes(self.workspace_state.get('pane_sizes',[190,900,280]));self.left_split.setSizes(self.workspace_state.get('left_sizes',[160,650]));self.dirty=False
    def eventFilter(self,obj,event):
        if obj is self.plot.canvas and event.type()==QC.QEvent.KeyPress and event.key()==QC.Qt.Key_Escape:self.draw_gesture=None;self.drag_state=None;self.selected_object=None;self.set_mode('browse');return True
        return super().eventFilter(obj,event)
    def new_subproject(self):
        name,ok=QW.QInputDialog.getText(self,'新建子项目','子项目名称')
        if ok and name.strip():
            p=dict(id=uid(),name=name.strip());self.workspace_state['projects'].append(p);self.active_project=p['id'];self.workspace_state['active_project']=p['id'];self.mark_dirty('新建子项目',name=name.strip());self.set_stage('raw')
    def rename_subproject(self,item,col):
        record=next(p for p in self.workspace_state['projects'] if p['id']==item.data(0,QC.Qt.UserRole));name,ok=QW.QInputDialog.getText(self,'重命名子项目','名称',text=record['name'])
        if ok and name.strip():record['name']=name.strip();self.mark_dirty('重命名子项目');self.refresh_tree()
    def refresh_tracks(self,select=None):
        if not hasattr(self,'workspace_state'):return Workbench.refresh_tracks(self,select)
        available={s.id for s in self.workspace_spectra()};old=select or self.track_combo.currentData();self.track_combo.blockSignals(True);self.track_combo.clear()
        for tr in self.project.tracks:
            if available.intersection(tr['order']):self.track_combo.addItem(tr['name'],tr['id'])
        index=self.track_combo.findData(old)
        if index>=0:self.track_combo.setCurrentIndex(index)
        self.track_combo.blockSignals(False);self.track_changed();self.refresh_track_rows()
    def refresh_track_rows(self):
        if not hasattr(self,'track_rows'):return
        self.track_rows.clear()
        for i in range(self.track_combo.count()):
            key=self.track_combo.itemData(i);tr=next(t for t in self.project.tracks if t['id']==key);item=QW.QTreeWidgetItem([tr['name'],'']);item.setData(0,QC.Qt.UserRole,key);self.track_rows.addTopLevelItem(item)
            lock=QW.QToolButton();lock.setIcon(icon('lock' if tr.get('locked') else 'unlock'));lock.setToolTip('释放轨迹' if tr.get('locked') else '锁定并确认此轨迹');lock.clicked.connect(lambda checked=False,tid=key:self.toggle_track_lock(tid));self.track_rows.setItemWidget(item,1,lock)
    def toggle_track_lock(self,tid):
        tr=next(t for t in self.project.tracks if t['id']==tid);tr['locked']=not tr.get('locked',False)
        if tr['locked']:
            for sid,point in tr['points'].items():
                if point.get('x') is not None and point.get('step_id')==self.project.spectrum(sid).data.id:point['status']='已确认'
        self.mark_dirty('锁定 / 释放轨迹',track=tid,locked=tr['locked']);self.refresh_tracks(tid)
    def track_options_changed(self,*args):
        Workbench.track_options_changed(self,*args);self.refresh_track_rows()
    def restore_step(self,row,col=0):
        sp=self.current();step=sp.steps[row];before=self.data_snapshot([sp]);params=copy.deepcopy(step.params);params['restored_from']=step.id;sp.add(step.x,step.y,'恢复历史步骤',params);self.commit_data(before,'恢复历史步骤')
    def new_group(self):
        if self.stage!='raw':raise ValueError('请在“原始数据”中管理原始分组；此处可从前序复制。')
        name,ok=QW.QInputDialog.getText(self,'新建原始组','组名')
        if ok and name.strip():
            g=self.project.add_group(name.strip());g.update(speake_project=self.active_project,stage='raw');self.active_group=g['id'];self.mark_dirty('新建原始组',group=g['id']);self.refresh_tree()
    def new_folder(self):
        name,ok=QW.QInputDialog.getText(self,'新建文件夹','名称')
        if ok and name.strip():self.workspace_state['folders'].append(dict(id=uid(),name=name.strip(),project=self.active_project,stage=self.stage));self.mark_dirty('新建文件夹');self.refresh_tree()
    def new_figure(self):
        ids=self.checked_ids()
        if not ids:raise ValueError('请先勾选图件要使用的数据。')
        name,ok=QW.QInputDialog.getText(self,'新图件','图件名称',text='新图件')
        if ok and name.strip():
            self.save_current_figure();f=self.make_figure(name.strip(),ids,self.presentation.currentData());f['view']=copy.deepcopy(self.current_view());self.mark_dirty('保存独立图件',figure=f['id']);self.open_figure(f['id'])
    def pull_data(self,group_ids=None):
        if self.stage=='raw':raise ValueError('原始数据请使用导入。')
        eligible=[g for g in self.project.groups if not g.get('archived') and STAGES.index(g.get('stage','raw'))<STAGES.index(self.stage)]
        if not eligible:raise ValueError('前序功能区没有可复制的数据。')
        if not isinstance(group_ids,list):
            dlg=QW.QDialog(self);dlg.setWindowTitle('从前序功能区复制数据');dlg.resize(600,480);layout=QW.QVBoxLayout(dlg);layout.addWidget(note('保留原组名，复制当前数据快照；后续修改与来源独立。'))
            tree=QW.QTreeWidget();tree.setHeaderLabels(['子项目 / 功能区 / 数据组','谱数']);layout.addWidget(tree,1);roots={}
            project_names={p['id']:p['name'] for p in self.workspace_state['projects']}
            for g in eligible:
                key=(g.get('speake_project'),g.get('stage','raw'))
                if key not in roots:
                    parent=QW.QTreeWidgetItem([project_names.get(key[0],'项目')+' / '+STAGE_LABELS[key[1]],'']);parent.setFlags(parent.flags()|QC.Qt.ItemIsUserCheckable|QC.Qt.ItemIsTristate);tree.addTopLevelItem(parent);roots[key]=parent;parent.setExpanded(True)
                item=QW.QTreeWidgetItem([g['name'],str(len(group_spectra(self.project,g['id'])))]);item.setData(0,QC.Qt.UserRole,g['id']);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(0,QC.Qt.Unchecked);roots[key].addChild(item)
            bb=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);bb.accepted.connect(dlg.accept);bb.rejected.connect(dlg.reject);layout.addWidget(bb)
            if dlg.exec_()!=QW.QDialog.Accepted:return
            group_ids=[parent.child(i).data(0,QC.Qt.UserRole) for parent in roots.values() for i in range(parent.childCount()) if parent.child(i).checkState(0)==QC.Qt.Checked]
        created=[]
        for gid in group_ids:
            group=copy_group(self.project,gid,self.stage,self.active_project);created.append(group);self.default_figures(group)
        if created:
            self.active_group=created[0]['id'];self.workspace_state.setdefault('checks',{}).pop(self.check_key(),None);self.mark_dirty('从前序区复制数据',sources=group_ids);self.refresh_tree();self.refresh_tracks();f=self.figures()[-len(created)*2];self.open_figure(f['id']);self.auto_offset()
    def rename_selected(self):
        item=self.contents.currentItem();data=item.data(0,QC.Qt.UserRole) if item else None
        if not data:return
        kind,key=data
        if kind in ('group','spectrum') and self.stage!='raw':raise ValueError('原始组和谱名请在原始数据区管理。工作区保留复制时的名称。')
        target=next((g for g in self.project.groups if g['id']==key),None) if kind=='group' else next((f for f in self.workspace_state['figures']+self.workspace_state['folders'] if f['id']==key),None) if kind in ('figure','folder') else self.project.spectrum(key)
        name=target.name if kind=='spectrum' else target['name'];value,ok=QW.QInputDialog.getText(self,'重命名','名称',text=name)
        if ok and value.strip():
            if kind=='spectrum':target.name=value.strip()
            else:target['name']=value.strip()
            self.mark_dirty('重命名项目内容',id=key);self.refresh_tree();self.draw()
    def content_menu(self,pos):
        item=self.contents.itemAt(pos);data=item.data(0,QC.Qt.UserRole) if item else None;menu=QW.QMenu(self)
        if data:
            menu.addAction('重命名…',lambda:self.invoke(self.rename_selected));menu.addAction('移除（可恢复）',self.archive_content)
            if data[0]=='group':
                folders=[f for f in self.workspace_state['folders'] if f['project']==self.active_project and f['stage']==self.stage and not f.get('archived')]
                sub=menu.addMenu('移入文件夹')
                for f in folders:sub.addAction(f['name'],lambda checked=False,fid=f['id'],gid=data[1]:self.move_group_folder(gid,fid))
                sub.addAction('当前功能区根目录',lambda:self.move_group_folder(data[1],None))
            if data[0]=='spectrum':menu.addAction('名称 / 实验条件…',lambda:self.invoke(self.edit_metadata))
        menu.addAction('新建文件夹…',self.new_folder);menu.addAction('保存当前图件…',lambda:self.invoke(self.new_figure));menu.addAction('从前序区复制…',lambda:self.invoke(self.pull_data));menu.addAction('撤销',lambda:self.invoke(self.undo));menu.exec_(self.contents.viewport().mapToGlobal(pos))
    def move_group_folder(self,gid,fid):
        next(g for g in self.project.groups if g['id']==gid)['folder']=fid;self.mark_dirty('移动数据组到文件夹');self.refresh_tree()
    def archive_content(self):
        item=self.contents.currentItem();data=item.data(0,QC.Qt.UserRole) if item else None
        if not data:return
        kind,key=data
        target=self.archive_target(kind,key);before=bool(target.get('archived'));target['archived']=True
        self.command_past.append(dict(kind='archive',object_kind=kind,id=key,before=before,after=True,label='移除项目内容'));self.command_future=[]
        self.mark_dirty('归档项目内容',kind=kind,id=key);self.refresh_tree();self.draw()
    def archive_target(self,kind,key):
        if kind=='spectrum':return self.project.spectrum(key).metadata
        collection=self.project.groups if kind=='group' else self.workspace_state['figures'] if kind=='figure' else self.workspace_state['folders']
        return next(v for v in collection if v['id']==key)
    def restore_archived(self):
        items=[]
        for kind,values in [('group',self.project.groups),('figure',self.workspace_state['figures']),('folder',self.workspace_state['folders'])]:
            items.extend((kind,v['id'],v['name']) for v in values if v.get('archived'))
        items.extend(('spectrum',s.id,s.name) for s in self.project.spectra if s.metadata.get('archived'))
        if not items:QW.QMessageBox.information(self,'恢复','没有被移除的内容。');return
        labels=[f'{i+1}. {name}' for i,(_,_,name) in enumerate(items)];value,ok=QW.QInputDialog.getItem(self,'恢复','选择要恢复的数据、文件夹或图件',labels,0,False)
        if ok:
            kind,key,_=items[labels.index(value)];self.archive_target(kind,key)['archived']=False;self.command_past.append(dict(kind='archive',object_kind=kind,id=key,before=True,after=False,label='恢复项目内容'));self.command_future=[];self.mark_dirty('恢复项目内容');self.refresh_tree();self.draw()
    def import_files(self):
        paths,_=QW.QFileDialog.getOpenFileNames(self,'导入原始数据','','数据 (*.csv *.txt *.dat *.xy *.xye *.tsv *.chi *.xlsx *.xlsm *.xls);;所有文件 (*)')
        if not paths:return
        self.import_paths(paths)
    def import_paths(self,paths,pairs=None,group_name=None,duplicate='error'):
        from .speake_import import MappingDialog,load_frame,import_mapped
        paths=list(map(Path,paths));prepared=[];first_columns=None;sheet=0
        for path in paths:
            frame=load_frame(path,sheet)
            if pairs is None or first_columns is not None and list(frame.columns)!=first_columns:
                dialog=MappingDialog(path,self,frame)
                if dialog.exec_()!=QW.QDialog.Accepted:return
                pairs=dialog.pairs();sheet=dialog.sheet.currentIndex();duplicate='mean' if dialog.duplicate.currentIndex() else 'error';frame=dialog.frame
            specs,table,key=import_mapped(path,frame,pairs,duplicate,sheet);prepared.append((path,specs,table,key));first_columns=list(frame.columns)
        if group_name is None:
            group_name,ok=QW.QInputDialog.getText(self,'原始数据组','组名',text=paths[0].parent.name or paths[0].stem)
            if not ok or not group_name.strip():return
        self.set_stage('raw');group=self.project.add_group(group_name.strip());group.update(speake_project=self.active_project,stage='raw')
        for path,specs,table,key in prepared:
            self.project.tables.append(table);self.project.sources[key]=path.read_bytes()
            for sp in specs:sp.metadata['group_id']=group['id'];self.project.spectra.append(sp)
        self.active_group=group['id'];members=group_spectra(self.project,group['id']);self.current_sid=members[0].id;self.workspace_state.setdefault('checks',{}).pop(self.check_key(),None);figures=self.default_figures(group);self.mark_dirty('导入原始数据与列映射',group=group['id'],files=[p.name for p in paths]);self.refresh_tree();self.open_figure(figures[0]['id']);self.auto_offset();return group
    def remap_table(self):
        import pandas as pd
        from .speake_import import MappingDialog,import_mapped
        sp=self.current();table=next((t for t in self.project.tables if t['id']==sp.metadata.get('source_table')),None)
        if not table:raise ValueError('此数据没有原始多列表；可从“编辑 → 导入数据”指定新的列。')
        # Reinterpret embedded bytes; no external source is required after opening a project.
        source_key=table['source']['source_key'];payload=self.project.sources[source_key]
        root=self.recovery_dir.parent/'列映射';root.mkdir(parents=True,exist_ok=True);path=root/Path(sp.metadata['source_file']).name;path.write_bytes(payload)
        frame=pd.DataFrame(table['rows'],columns=table['columns']);dialog=MappingDialog(path,self,frame);dialog.sheet.setCurrentIndex(min(int(sp.metadata.get('sheet',0)),dialog.sheet.count()-1))
        if dialog.exec_()!=QW.QDialog.Accepted:return
        specs,newtable,key=import_mapped(path,dialog.frame,dialog.pairs(),'mean' if dialog.duplicate.currentIndex() else 'error',dialog.sheet.currentIndex())
        self.set_stage('raw');old=next(g for g in self.project.groups if g['id']==sp.metadata['group_id']);g=self.project.add_group(old['name']+' · 重新指定列');g.update(speake_project=self.active_project,stage='raw');self.project.tables.append(newtable)
        for s in specs:s.metadata['group_id']=g['id'];self.project.spectra.append(s)
        fs=self.default_figures(g);self.mark_dirty('重新指定列，保留原数据组');self.refresh_tree();self.open_figure(fs[0]['id']);self.auto_offset()
    def show_help(self):
        import sys
        path=Path(sys.executable).parent/'使用说明.html' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]/'manual'/'使用说明.html'
        if path.exists():QG.QDesktopServices.openUrl(QC.QUrl.fromLocalFile(str(path)))
        else:QW.QMessageBox.information(self,'快速开始','原始数据 → 导入并确认 X/Y 列 → 清洗中从前序复制 → 单点或绘制区域将 Y 置空 → 拟合 / 追踪 / 绘图。分析模块保留加和、通用曲线、峰参数统计及 P–V。Ctrl+S 保存完整项目。')
    def load_demo(self):
        if not self.maybe_save():return
        from .demo import make_demo
        self.project=make_demo();self.path=None;self.workspace_state=ensure_workspace(self.project);self.active_project=self.workspace_state['active_project'];self.stage='raw'
        for g in self.workspace_groups():self.default_figures(g)
        self.reset_workspace();self.auto_offset();self.mark_dirty('载入合成示例')
    def make_peak(self,sp,center,height=None,width=None,track_id=None):
        x,y=sp.data.x,sp.data.y;j=int(np.argmin(abs(x-center)))
        if not np.isfinite(y[j]):raise ValueError('该位置 Y 已置空，请选未屏蔽的峰位置。')
        valid=np.isfinite(y)
        if valid.sum()<3:raise ValueError('有效数据不足，不能设置峰初值。')
        base=float(np.percentile(y[valid],10));span=np.ptp(x);dx=np.median(np.diff(x));center=float(np.clip(center,x[0],x[-1]))
        return dict(id=uid(),track_id=track_id,center=center,height=float(max(y[j]-base,np.ptp(y[valid])*.05) if height is None else height),width=float(max(dx,span/35) if width is None else width),min=float(x[0]),max=float(x[-1]),wmin=float(dx*.1),wmax=float(span),eta=.5,lock_center=False,lock_width=False,lock_height=False)

class SpeakeWorkbench(FitWorkspaceMixin,PointEditorMixin,TrackingWorkbenchMixin,WorkflowWorkbenchMixin,PracticalWorkbenchMixin,WorksheetMixin,SharedWorkspaceMixin,ObjectInteractionMixin,LegacySpeakeWorkbench):
    """The shared-dataset workbench; legacy calculations remain inherited."""
    pass
