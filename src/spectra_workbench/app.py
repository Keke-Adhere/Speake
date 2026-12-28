from __future__ import annotations
import copy
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
import matplotlib
matplotlib.use('QtAgg')
matplotlib.rcParams.update({'font.family':'sans-serif','font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'axes.unicode_minus':False,'pdf.fonttype':42,'ps.fonttype':42})
from .core import Project, Spectrum, uid, now, DEFAULT_STYLE
from .dataio import read_table, import_spectra, natural_key
from .widgets import button, note, spin, table, fill_table, PlotWidget, ImportDialog, AnalysisDialog
from .ui_layout import DisplaySettings, scrollable, plot_scroll, fit_window
from .operations import OperationsMixin
from .plotting import PlottingMixin

APP_STYLE = '''
QWidget {font-family:"Microsoft YaHei";font-size:10pt;color:#E3E5E8;}
QMainWindow,QDialog,QWidget {background:#2C2F33;}
QMenuBar,QMenu {background:#24272B;color:#EBEDF0;}
QMenuBar::item:selected,QMenu::item:selected {background:#48515A;}
QToolBar {background:#24272B;spacing:4px;padding:4px;border:0;}
QToolBar QToolButton {color:#EBEDF0;background:transparent;padding:4px;border-radius:3px;}
QToolBar QToolButton:hover {background:#484E55;}
QToolButton#mainMenuEntry {padding:6px 10px;}
QToolButton#mainMenuEntry::menu-indicator {image:none;width:0;height:0;}
QToolBar#plotToolbar {background:#24272B;padding:3px;spacing:3px;border:0;}
QToolBar#plotToolbar QToolButton {color:#E0E5EB;background:transparent;padding:4px;border-radius:3px;}
QToolBar#plotToolbar QToolButton:hover {background:#454D56;}
QToolBar#plotToolbar QToolButton:checked {background:#536674;}
QPushButton {background:#3A3E44;border:1px solid #5B626B;border-radius:4px;padding:6px 8px;color:#EBEDF0;}
QPushButton:hover {background:#4B525A;border-color:#94A3AF;}
QPushButton[primary="true"] {background:#526B75;color:white;border:1px solid #738995;font-weight:600;}
QPushButton:disabled {background:#303338;color:#747B84;border-color:#42474E;}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#23262A;color:#F0F1F3;border:1px solid #606873;border-radius:3px;padding:3px;min-height:18px;}
QComboBox QAbstractItemView {background:#30343A;color:#F0F1F3;selection-background-color:#526675;}
QComboBox:disabled,QLineEdit:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled {color:#747B84;background:#2F3338;border-color:#454B53;}
QTreeWidget,QTableWidget,QTextEdit,QTextBrowser {background:#25282D;alternate-background-color:#30343A;color:#E8EAED;border:1px solid #525963;selection-background-color:#4B6070;selection-color:white;gridline-color:#454B54;}
QHeaderView::section {background:#383D44;color:#E8EAED;border:0;padding:6px;font-weight:600;}
QTabWidget::pane {border:1px solid #525963;background:#2C2F33;}
QTabBar::tab {padding:7px;background:#25282C;color:#BBC1C9;border:0;}
QTabBar::tab:selected {background:#3A4047;color:white;border-top:2px solid #8BB7C7;font-weight:600;}
QLabel[note="true"] {color:#BAC2CD;font-size:9pt;padding:3px;}
QGroupBox {border:1px solid #555D68;border-radius:4px;margin-top:18px;padding:14px 8px 8px;font-weight:600;}
QGroupBox QWidget {font-weight:400;}
QGroupBox::title {subcontrol-origin:margin;left:10px;color:#AFCFD9;padding:0 4px;}
QToolButton[section="true"] {background:#383D44;color:#DCEBF0;border:1px solid #55626B;border-radius:4px;padding:8px;font-weight:600;text-align:left;}
QToolButton[section="true"]:checked {border-left:3px solid #88B6C5;}
QLabel[heading="true"] {font-size:12pt;font-weight:600;color:#DCEBF0;padding:6px 0;}
QCheckBox:disabled,QLabel:disabled {color:#747B84;}
QSplitter::handle {background:#454B53;}
QScrollArea {border:0;}
QProgressBar {background:#3a3a3a;border:1px solid #eeeeee;border-radius:4px;text-align:center;color:#ffffff;}
QProgressBar::chunk {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #ba8ed2,stop:0.45 #7e91d0,stop:1 #4e9fce);border-radius:3px;}
QToolTip {background:#EBEEF2;color:#20242A;border:1px solid #798492;}
'''

def app_home():
    return Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[3]

class Workbench(OperationsMixin, PlottingMixin, QW.QMainWindow):
    def __init__(self):
        super().__init__()
        from .ui_inputs import install_input_guard
        install_input_guard()
        self.project=Project(); self.path=None; self.dirty=False
        self.preview={}; self.noise_masks={}; self.peaks=[]; self.peak_marks=[]
        self.lasso=None; self.worker=None; self.busy=False; self._building=False
        self.mode='browse'; self.offsets={}; self.scales={}; self.visible=[]; self.drag_state=None
        self.fit_track_ids=None;self.fit_unassigned=True
        self.templates_dir=app_home()/'绘图模板'
        self.recovery_dir=(app_home().parent if getattr(sys,'frozen',False) else app_home())/'z_过程文件'/'runtime'/'恢复文件'
        if hasattr(self,'_speake_ready'):
            self.recovery_dir=(app_home().parent/'z_过程文件'/'Speake_1.0.0_source'/'runtime' if getattr(sys,'frozen',False) else app_home()/'runtime')/'恢复文件'
        self.resize(1510,930); self.setMinimumSize(640,360)
        self.build_ui(); self.refresh_tree(); self.draw(); self.update_title()
        self.display_settings=DisplaySettings(self,APP_STYLE,self.recovery_dir.parent/'ui_preferences.json')
        for w in (self.breaks,self.fit_range,self.xlabel,self.ylabel,self.figure_title,self.colors):
            w.textEdited.connect(lambda text:self.mark_dirty())
        for w in (self.edge_points,self.window,self.lam,self.asym,self.resample_n,self.radius,self.prominence,self.max_peaks,self.fontsize,self.linewidth,self.figwidth,self.figheight,self.dpi):
            w.valueChanged.connect(lambda value:self.mark_dirty())
        for w in (self.scope,self.model,self.background,self.clean_kind,self.outer):
            w.currentIndexChanged.connect(lambda value:self.mark_dirty())
        for w in (self.lock_center,self.lock_width,self.lock_height,self.snap,self.legend,self.grid,self.left_labels,self.fit_components,self.subtract_baseline):
            w.toggled.connect(lambda value:self.mark_dirty())
        self.timer=QC.QTimer(self); self.timer.timeout.connect(self.autosave); self.timer.start(120000)

    def showEvent(self,event):
        if not getattr(self,'_screen_connected',False):
            fit_window(self)
            self.windowHandle().screenChanged.connect(self.display_settings.apply)
            self._screen_connected=True
        super().showEvent(event)

    def action(self,text,fn,shortcut=None):
        act=QW.QAction(text,self)
        def invoke():
            try:fn()
            except Exception as e:self.error(e)
        act.triggered.connect(invoke)
        if shortcut:act.setShortcut(shortcut)
        self.addAction(act)
        return act

    def build_ui(self):
        self.mainbar=self.addToolBar('项目'); self.mainbar.setMovable(False)
        self.edit_menu=QW.QMenu('编辑',self);self.help_menu=QW.QMenu('帮助',self)
        for name,menu in [('edit',self.edit_menu),('display',None),('help',self.help_menu)]:
            control=QW.QToolButton();control.setText({'edit':'编辑','display':'显示','help':'帮助'}[name]);control.setPopupMode(QW.QToolButton.InstantPopup)
            control.setObjectName('mainMenuEntry');control.setToolButtonStyle(QC.Qt.ToolButtonTextOnly)
            if menu:control.setMenu(menu)
            setattr(self,name+'_button',control);self.mainbar.addWidget(control)
        for text,fn,key in [('新项目',self.new_project,'Ctrl+N'),('打开项目',self.open_project,'Ctrl+O'),('导入数据',self.import_files,'Ctrl+I'),('保存项目',self.save,'Ctrl+S'),('另存为',lambda:self.save(True),'Ctrl+Shift+S'),('导出数据',self.export_data,None)]:
            self.edit_menu.addAction(self.action(text,fn,key))
        self.edit_menu.addSeparator();self.edit_menu.addAction(self.action('项目数据表 / 列计算…',self.project_data))
        versions=self.edit_menu.addMenu('恢复与版本')
        versions.addAction(self.action('保存版本副本…',self.save_version))
        versions.addAction(self.action('打开历史项目版本…',self.open_project))
        versions.addSeparator();versions.addAction(self.action('自动恢复副本…',self.open_recovery))
        self.edit_menu.addSeparator();self.edit_menu.addAction(self.action('撤销数据处理',self.undo,'Ctrl+Z'));self.edit_menu.addAction(self.action('重做数据处理',self.redo,'Ctrl+Y'))
        for text,fn,key in [('示例项目',self.load_demo,None),('使用说明',self.show_help,'F1')]:self.help_menu.addAction(self.action(text,fn,key))
        self.mainbar.addSeparator()
        for text,fn in [('原始数据加和',self.open_raw_sum),('通用曲线',lambda:self.analysis('polynomial')),('峰参数处理',self.open_dioptas),('P–V 拟合',lambda:self.analysis('PV'))]:
            self.mainbar.addAction(self.action(text,fn))
        central=QW.QWidget();self.workspace_scroll=scrollable(central,'workspaceScroll');self.setCentralWidget(self.workspace_scroll);root=QW.QVBoxLayout(central);root.setContentsMargins(12,10,12,8)
        title=QW.QHBoxLayout();self.logo=logo=QW.QLabel('谱析  /  SPECTRA WORKBENCH');logo.setStyleSheet('font-size:17pt;font-weight:600;color:#E5E7EB;')
        title.addWidget(logo);title.addStretch();title.addWidget(note('分组数据库 · 全步骤保存 · v1.0.0'));root.addLayout(title)
        self.splitter=QW.QSplitter();root.addWidget(self.splitter,1)
        left=QW.QWidget();ll=QW.QVBoxLayout(left);ll.setContentsMargins(0,0,8,0);ll.addWidget(QW.QLabel('数据组 / DATABASE'))
        self.search=QW.QLineEdit();self.search.setPlaceholderText('查找组名或谱名…');self.search.textChanged.connect(self.filter_tree);ll.addWidget(self.search)
        self.tree=QW.QTreeWidget();self.tree.setMinimumHeight(150);self.tree.setHeaderLabels(['组 / 数据','步骤']);self.tree.setColumnWidth(0,175)
        self.tree.currentItemChanged.connect(self.current_changed);self.tree.itemChanged.connect(self.checked_changed)
        self.tree.itemDoubleClicked.connect(self.tree_double_click);ll.addWidget(self.tree,1)
        for pairs in [[('新建组',self.new_group),('重命名',self.rename_group)],[('移除组/谱',self.archive_selected),('恢复…',self.restore_archived)],[('↑',lambda:self.move_spectrum(-1)),('↓',lambda:self.move_spectrum(1)),('移动到组',self.move_to_group)]]:
            row=QW.QHBoxLayout()
            for label,fn in pairs:row.addWidget(button(label,fn))
            ll.addLayout(row)
        ll.addWidget(button('设置压力 / 温度 / 序列值…',self.edit_metadata))
        ll.addWidget(button('批量命名规则 / 提取横轴…',self.batch_metadata))
        self.scope=QW.QComboBox();self.scope.addItems(['当前谱','勾选的谱（可跨组）','当前组全部谱','全部有效组']);self.scope.currentIndexChanged.connect(self.scope_changed)
        ll.addWidget(QW.QLabel('处理作用范围'));ll.addWidget(self.scope);self.scope_count=note('0 条');ll.addWidget(self.scope_count)
        ll.addWidget(note('勾选控制显示；选中行是当前谱。\n勾选组名可整组显示/隐藏。\n双击谱名编辑名称与实验条件。'));self.data_scroll=scrollable(left,'dataPanelScroll');self.data_scroll.setMinimumWidth(180);self.splitter.addWidget(self.data_scroll)
        middle=QW.QWidget();ml=QW.QVBoxLayout(middle);ml.setContentsMargins(0,0,8,0)
        viewbar=QW.QHBoxLayout();self.offset=spin(0,0,1e12,3);self.offset.setMaximumWidth(100)
        self.norm_view=QW.QCheckBox('显示归一化');self.raw_view=QW.QCheckBox('原始对照');self.only_current=QW.QCheckBox('仅当前')
        self.only_current.hide();self.view_mode=QW.QComboBox();self.view_mode.addItems(['堆叠模式','单谱模式']);self.view_mode.setToolTip('堆叠：勾选谱可编辑和拟合；单谱：仅处理当前图。');self.view_mode.currentIndexChanged.connect(self.change_view_mode)
        viewbar.addWidget(self.view_mode)
        viewbar.addWidget(QW.QLabel('间距'));viewbar.addWidget(self.offset);viewbar.addWidget(button('自动',self.auto_offset))
        ml.addLayout(viewbar);viewchecks=QW.QHBoxLayout()
        for w in (self.norm_view,self.raw_view):viewchecks.addWidget(w);w.toggled.connect(self.view_changed)
        self.only_current.toggled.connect(lambda checked:self.view_mode.setCurrentIndex(int(checked)))
        self.offset.valueChanged.connect(self.view_changed);ml.addLayout(viewchecks)
        self.plot=PlotWidget()
        self.plot.wheel_enabled=False
        for event,fn in [('button_press_event',self.canvas_click),('button_release_event',self.canvas_release),('motion_notify_event',self.canvas_motion),('scroll_event',self.scroll_zoom)]:
            self.plot.canvas.mpl_connect(event,fn)
        self.mode_label=note('浏览 · 滚轮缩放，工具栏平移/框选缩放；点击曲线选中对应谱。');self.plot.layout().addWidget(self.mode_label)
        self.results=QW.QTabWidget();self.results.setMinimumHeight(100)
        self.fit_results=table(['组 / 谱','峰','峰位','SE','FWHM','峰高','面积','状态'])
        self.track_results=table(['组 / 谱','条件值','峰位','审核状态','建议分数','数据版本']);self.track_results.cellClicked.connect(self.track_row_selected)
        self.history=table(['步骤','操作','时间','当前']);self.history.cellDoubleClicked.connect(self.restore_step)
        self.log=QW.QTextEdit();self.log.setReadOnly(True)
        fit_page=QW.QWidget();fit_page_layout=QW.QVBoxLayout(fit_page);fit_page_layout.setContentsMargins(0,0,0,0)
        fit_page_layout.addWidget(button('拟合结果统计 / 分段趋势…',self.fit_statistics));fit_page_layout.addWidget(self.fit_results)
        track_page=QW.QWidget();track_page_layout=QW.QVBoxLayout(track_page);track_page_layout.setContentsMargins(0,0,0,0)
        track_page_layout.addWidget(button('峰位序列分段趋势…',self.track_trends));track_page_layout.addWidget(self.track_results)
        for w,name in [(fit_page,'拟合结果'),(track_page,'峰位序列'),(self.history,'步骤历史'),(self.log,'操作日志')]:self.results.addTab(w,name)
        self.plot_view=plot_scroll(self.plot,'mainPlotViewport')
        self.center_split=QW.QSplitter(QC.Qt.Vertical);self.center_split.addWidget(self.plot_view);self.center_split.addWidget(self.results);self.center_split.setSizes([650,105]);self.center_split.setStretchFactor(0,1);self.center_split.setStretchFactor(1,0)
        ml.addWidget(self.center_split,1);self.splitter.addWidget(middle)
        self.tabs=QW.QTabWidget();self.tabs.setMinimumWidth(240);self.tabs.setMaximumWidth(420)
        for panel,name in [(self.clean_panel(),'1 清洗'),(self.fit_panel(),'2 拟合'),(self.track_panel(),'追踪'),(self.style_panel(),'3 绘图')]:self.tabs.addTab(panel,name)
        self.splitter.addWidget(self.tabs);self.splitter.setSizes([210,900,285]);self.splitter.setStretchFactor(1,1)
        bottom=QW.QHBoxLayout();self.progress=QW.QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0);self.progress.setMaximumWidth(210)
        self.cancel_button=button('取消批处理',self.cancel_worker);self.cancel_button.setEnabled(False);bottom.addWidget(self.progress);bottom.addWidget(self.cancel_button)
        bottom.addStretch();self.status_text=note('就绪');bottom.addWidget(self.status_text);root.addLayout(bottom)

    def panel(self):
        scroll=QW.QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QW.QFrame.NoFrame)
        widget=QW.QWidget();layout=QW.QVBoxLayout(widget);layout.setContentsMargins(10,12,10,12);scroll.setWidget(widget)
        return scroll,layout

    def clean_panel(self):
        panel,lay=self.panel();lay.addWidget(note('先预览，再应用。原始数据与每一步结果均保留在项目中。'))
        lay.addWidget(button('检查强度与异常跳变',self.inspect_quality))
        group=QW.QGroupBox('拼谱强度矫正');gl=QW.QVBoxLayout(group)
        self.breaks=QW.QLineEdit();self.breaks.setPlaceholderText('接缝 X，例如 570.576, 736.542');gl.addWidget(self.breaks)
        gl.addWidget(button('点击图中接缝（可多次）',lambda:self.set_mode('seam')))
        form=QW.QFormLayout();self.edge_points=QW.QSpinBox();self.edge_points.setRange(1,51);self.edge_points.setValue(1)
        self.outer=QW.QComboBox();self.outer.addItems(['外侧两端不变','按原样本外推端点倍率'])
        form.addRow('边缘统计点数',self.edge_points);form.addRow('外边缘',self.outer);gl.addLayout(form)
        gl.addWidget(note('各段中心倍率为 1。批量复用接缝 X，各谱独立计算倍率。'));gl.addWidget(button('预览拼谱矫正',self.preview_stitch,True));lay.addWidget(group)
        group=QW.QGroupBox('手动去噪点');gl=QW.QVBoxLayout(group);gl.addWidget(button('套索圈选噪点',lambda:self.set_mode('lasso')))
        gl.addWidget(note('左键画圈后松开，圈内点标红。仅作用于处理范围内且正在显示的谱；未选点保持原值。'));gl.addWidget(button('预览删除标记点',self.preview_noise));lay.addWidget(group)
        group=QW.QGroupBox('可选预处理');gl=QW.QFormLayout(group)
        self.clean_kind=QW.QComboBox();self.clean_kind.addItems(['最大绝对值归一化','0–1 归一化','绝对面积归一化','SG 平滑','ALS 基线扣除','等间距重采样'])
        self.window=QW.QSpinBox();self.window.setRange(3,1001);self.window.setSingleStep(2);self.window.setValue(9)
        self.lam=spin(100000,1,1e12,0);self.asym=spin(.01,.00001,.99999,5);self.resample_n=QW.QSpinBox();self.resample_n.setRange(3,1000000);self.resample_n.setValue(2000)
        for label,w in [('操作',self.clean_kind),('SG 窗口（2 阶）',self.window),('ALS λ',self.lam),('ALS p',self.asym),('重采样点数',self.resample_n)]:gl.addRow(label,w)
        gl.addRow(button('预览所选处理',self.preview_clean));lay.addWidget(group)
        lay.addWidget(button('应用预览 · 写入新步骤',self.apply_preview,True));lay.addWidget(button('放弃预览 / 浏览',self.discard_preview))
        row=QW.QHBoxLayout();row.addWidget(button('撤销当前谱',self.undo));row.addWidget(button('重做',self.redo));lay.addLayout(row);lay.addStretch();return panel

    def fit_panel(self):
        panel,lay=self.panel();lay.addWidget(note('点图添峰；拖动三角柄改峰位/峰高，拖动方块柄改宽度。按当前谱分别保存初值，再批量拟合。'))
        lay.addWidget(button('选择拟合谱 / 峰轨迹…',self.select_fit_items,True))
        self.fit_selection_note=note('');lay.addWidget(self.fit_selection_note)
        self.fit_sequence=QW.QComboBox();self.fit_sequence.addItems(['各谱独立初值（默认）','依次拟合，传递上一成功结果'])
        self.fit_sequence.setToolTip('按项目树顺序；跨组时重新开始。轨迹峰位保留本谱初值，传递峰高和宽度；其他峰传递全部未锁定参数。')
        self.fit_sequence.currentIndexChanged.connect(lambda value:self.mark_dirty());lay.addWidget(self.fit_sequence)
        form=QW.QFormLayout();self.model=QW.QComboBox();self.model.addItems(['Gaussian','Lorentzian','Pseudo-Voigt'])
        self.background=QW.QComboBox();self.background.addItems(['无背景','常数背景','线性背景','二次背景']);self.background.setCurrentIndex(2)
        self.fit_range=QW.QLineEdit();self.fit_range.setPlaceholderText('留空全范围；或 xmin, xmax')
        self.prominence=spin(0,0,1e12,4);self.max_peaks=QW.QSpinBox();self.max_peaks.setRange(1,20);self.max_peaks.setValue(5)
        for label,w in [('峰形',self.model),('拟合内背景',self.background),('拟合范围',self.fit_range),('最小显著度',self.prominence),('自动峰数上限',self.max_peaks)]:form.addRow(label,w)
        lay.addLayout(form)
        bgbox=QW.QGroupBox('可选：拟合前手工背底');bgl=QW.QVBoxLayout(bgbox)
        self.subtract_baseline=QW.QCheckBox('拟合前减去手工背底');bgl.addWidget(self.subtract_baseline)
        self.subtract_baseline.toggled.connect(lambda checked:self.background.setEnabled(not checked))
        bgl.addWidget(button('编辑锚点 / 预览背底…',self.edit_manual_baseline))
        bgl.addWidget(button('仅扣除背底（作用范围）',self.subtract_baseline_only))
        bgl.addWidget(button('还原当前谱扣除前数据',self.restore_manual_baseline))
        bgl.addWidget(note('折线 / 自然三次样条；扣除后保留独立数据步骤。勾选时只拟合峰，不再叠加上述拟合背景。重复拟合不会再次扣除同一背底。'))
        lay.addWidget(bgbox)
        lay.addWidget(button('自动寻峰 → 当前谱初值',self.auto_peaks,True));lay.addWidget(button('点击添峰 / 拖动初值',lambda:self.set_mode('peak')))
        self.peak_summary=note('尚未添加峰');lay.addWidget(self.peak_summary);lay.addWidget(button('逐峰参数 / 独立锁定…',self.edit_peaks))
        lay.addWidget(button('清空当前谱初始峰',self.clear_peaks));lay.addWidget(button('复制当前初值到作用范围',self.copy_peaks))
        lay.addWidget(button('从峰位轨迹生成各谱初值',self.peaks_from_tracks))
        self.lock_center=QW.QCheckBox('批量锁现有峰位');self.lock_width=QW.QCheckBox('批量锁现有 FWHM');self.lock_height=QW.QCheckBox('批量锁现有峰高')
        for w in (self.lock_center,self.lock_width,self.lock_height):lay.addWidget(w)
        lay.addWidget(note('批量锁定保留各谱自己的初值。需要所有谱采用同一组数值时，先复制初值。FWHM = 2 × HWHM。'))
        lay.addWidget(button('拟合所选谱 / 当前单谱',self.run_fit,True));lay.addWidget(button('仅拟合当前谱',lambda:self.run_fit(current_only=True)))
        lay.addWidget(button('单谱：拟合当前并下一张',self.fit_current_next))
        lay.addWidget(button('拟合诊断 / 残差…',self.fit_diagnostic))
        lay.addWidget(button('结果统计 / 加权重心 / 分段趋势…',self.fit_statistics));lay.addStretch();return panel

    def track_panel(self):
        panel,lay=self.panel();lay.addWidget(note('每条轨迹代表一个峰。先点起始峰，再逐谱审核；自动建议与人工确认分开记录。'))
        self.track_combo=QW.QComboBox();self.track_combo.currentIndexChanged.connect(self.track_changed);lay.addWidget(self.track_combo)
        lay.addWidget(button('新建峰轨迹…',self.new_track,True))
        form=QW.QFormLayout();self.radius=spin(12,.000001,1e9,5);self.snap=QW.QCheckBox('点击吸附附近峰顶');self.snap.setChecked(True)
        self.track_symbol=QW.QComboBox();self.track_symbol.addItems(['^','o','s','D','v','P','X','*'])
        self.track_visible=QW.QCheckBox('显示当前轨迹');self.track_visible.setChecked(True);self.connect_tracks=QW.QCheckBox('显示轨迹虚线连接（默认关）')
        self.track_locked=QW.QCheckBox('锁定轨迹（禁止修改，可导出）');self.track_gray=QW.QCheckBox('灰显轨迹');self.guide_visible=QW.QCheckBox('显示引导线')
        form.addRow('搜索半径（X 单位）',self.radius);form.addRow('标记符号',self.track_symbol);form.addRow(self.snap);lay.addLayout(form)
        for w in (self.track_visible,self.connect_tracks,self.track_locked,self.track_gray,self.guide_visible):lay.addWidget(w);w.toggled.connect(self.track_options_changed)
        self.track_symbol.currentIndexChanged.connect(self.track_options_changed)
        lay.addWidget(button('建立 / 拖动引导线',self.create_guide))
        lay.addWidget(button('沿引导线自动寻峰',self.find_along_guide,True))
        for label,fn in [('点击设定 / 修正峰位',lambda:self.set_mode('track')),('预测当前及后续未审核点',self.predict_track),('确认当前点 → 下一条',self.accept_track),('当前标记未出现 / 已消失',self.mark_missing),('上一条',lambda:self.navigate_track(-1)),('下一条（不确认）',lambda:self.navigate_track(1)),('结束当前谱之后的轨迹',self.end_track),('跨组峰位变化图…',self.track_comparison)]:
            lay.addWidget(button(label,fn))
        lay.addWidget(note('可隐藏第一条轨迹，继续处理第二条。导出始终按每条轨迹一列，缺失处留空。建议分数不是统计置信概率。'))
        lay.addWidget(button('已确认峰位的分段趋势…',self.track_trends))
        lay.addStretch();return panel

    def style_panel(self):
        panel,lay=self.panel();form=QW.QFormLayout()
        self.xlabel=QW.QLineEdit(DEFAULT_STYLE['xlabel']);self.ylabel=QW.QLineEdit(DEFAULT_STYLE['ylabel']);self.figure_title=QW.QLineEdit()
        self.colors=QW.QLineEdit(', '.join(DEFAULT_STYLE['colors']));self.fontsize=spin(11,6,40,0);self.linewidth=spin(1.3,.1,8,1)
        self.figwidth=spin(7.2,2,30,2);self.figheight=spin(5,2,30,2);self.dpi=QW.QSpinBox();self.dpi.setRange(72,1200);self.dpi.setValue(600)
        self.legend=QW.QCheckBox('显示组名 / 谱名图例');self.legend.setChecked(True);self.grid=QW.QCheckBox('显示网格')
        self.left_labels=QW.QCheckBox('左侧标注压力 / 名称');self.left_labels.setChecked(True)
        self.fit_components=QW.QCheckBox('显示拟合分峰填充');self.fit_components.setChecked(True)
        for label,w in [('X 轴标题',self.xlabel),('Y 轴标题',self.ylabel),('图标题',self.figure_title),('颜色（HEX）',self.colors),('字号',self.fontsize),('线宽',self.linewidth),('宽（英寸）',self.figwidth),('高（英寸）',self.figheight),('DPI',self.dpi)]:form.addRow(label,w)
        lay.addLayout(form)
        for w in (self.legend,self.grid,self.left_labels,self.fit_components):lay.addWidget(w)
        for label,fn in [('应用绘图样式',self.apply_style),('导出当前堆叠图…',self.export_figure),('按参考图导出分面拟合图…',self.export_facets),('保存为软件内模板…',self.save_template),('加载绘图模板…',self.load_template)]:lay.addWidget(button(label,fn))
        lay.addWidget(note('支持 PNG/TIFF、向量 PDF/SVG。模板与项目一同保存，也写入软件模板目录。'));lay.addStretch();return panel

    def error(self,e):
        self.log_message('操作未完成：'+str(e));QW.QMessageBox.warning(self,'操作未完成',str(e))
    def log_message(self,text):
        self.log.append(datetime.now().strftime('%H:%M:%S')+'  '+text);self.status_text.setText(text[:100])
    def mark_dirty(self,action=None,**details):
        self.dirty=True
        if action:self.project.record(action,**details)
        self.update_title()
    def update_title(self):
        self.setWindowTitle(f'{"● " if self.dirty else ""}{self.path.name if self.path else "未命名项目"} — 谱析 · 数据后处理 1.0.0')
    def current(self,required=True):
        item=self.tree.currentItem();sid=item.data(0,QC.Qt.UserRole) if item and item.parent() else None
        if sid:
            found=next((s for s in self.project.spectra if s.id==sid),None)
            if found:return found
        if required:raise ValueError('请展开组并选中一条谱。')
        return None
    def current_group(self):
        item=self.tree.currentItem()
        if item and item.parent():item=item.parent()
        gid=item.data(0,QC.Qt.UserRole) if item else None
        return next((g for g in self.project.groups if g['id']==gid),None)
    def checked_ids(self):
        return [self.tree.topLevelItem(i).child(j).data(0,QC.Qt.UserRole) for i in range(self.tree.topLevelItemCount()) for j in range(self.tree.topLevelItem(i).childCount()) if self.tree.topLevelItem(i).child(j).checkState(0)==QC.Qt.Checked]
    def targets(self):
        mode=self.scope.currentIndex();active=self.project.active_spectra()
        if mode==0:
            cur=self.current(False);return [cur] if cur else []
        if mode==1:
            ids=set(self.checked_ids());return [s for s in active if s.id in ids]
        if mode==2:
            group=self.current_group();return [s for s in active if group and s.metadata.get('group_id')==group['id']]
        return active
    def refresh_tree(self,select=None,checked=None):
        old=self.current(False);old_id=select or (old.id if old else None);old_checked=set(self.checked_ids()) if checked is None else set(checked)
        self._building=True;self.tree.blockSignals(True);self.tree.clear();selected=None
        for group in self.project.groups:
            if group.get('archived'):continue
            parent=QW.QTreeWidgetItem([group['name'],'']);parent.setData(0,QC.Qt.UserRole,group['id']);parent.setFlags(parent.flags()|QC.Qt.ItemIsUserCheckable|QC.Qt.ItemIsTristate);self.tree.addTopLevelItem(parent)
            parent.setIcon(0,self.style().standardIcon(QW.QStyle.SP_DirIcon));font=parent.font(0);font.setBold(True);parent.setFont(0,font)
            members=[s for s in self.project.active_spectra() if s.metadata.get('group_id')==group['id']];parent.setText(1,str(len(members)))
            for sp in members:
                child=QW.QTreeWidgetItem([sp.name,f'{sp.current+1}/{len(sp.steps)}']);child.setData(0,QC.Qt.UserRole,sp.id);child.setToolTip(0,sp.name)
                child.setIcon(0,self.style().standardIcon(QW.QStyle.SP_FileIcon))
                child.setFlags(child.flags()|QC.Qt.ItemIsUserCheckable);parent.addChild(child);child.setCheckState(0,QC.Qt.Checked if sp.id in old_checked else QC.Qt.Unchecked)
                if sp.id==old_id:selected=child
            parent.setExpanded(True)
        if selected:self.tree.setCurrentItem(selected)
        elif self.tree.topLevelItemCount():
            first=self.tree.topLevelItem(0);self.tree.setCurrentItem(first.child(0) if first.childCount() else first)
        self.tree.blockSignals(False);self._building=False;self.scope_changed();self.refresh_results();self.filter_tree()
    def filter_tree(self):
        q=self.search.text().lower()
        for i in range(self.tree.topLevelItemCount()):
            group=self.tree.topLevelItem(i);visible=False
            for j in range(group.childCount()):
                child=group.child(j);show=not q or q in group.text(0).lower() or q in child.text(0).lower();child.setHidden(not show);visible|=show
            group.setHidden(bool(q) and not visible and q not in group.text(0).lower())
    def current_changed(self,*args):
        if self._building:return
        self.scope_changed();self.refresh_results();self.draw(preserve=True)
    def checked_changed(self,*args):
        if self._building:return
        self.scope_changed();self.mark_dirty();self.draw()
    def scope_changed(self,*args):
        if not hasattr(self,'scope_count'):return
        ts=self.targets();self.scope_count.setText(f'作用范围：{len({s.metadata.get("group_id") for s in ts})} 个组 · {len(ts)} 条谱')
        self.update_fit_selection()
    def select_spectrum(self,sid):
        for i in range(self.tree.topLevelItemCount()):
            p=self.tree.topLevelItem(i)
            for j in range(p.childCount()):
                if p.child(j).data(0,QC.Qt.UserRole)==sid:self.tree.setCurrentItem(p.child(j));self.tree.scrollToItem(p.child(j));return
    def tree_double_click(self,item,col):
        try:
            if item and item.parent():self.edit_metadata()
            else:self.rename_group()
        except Exception as e:self.error(e)
    def new_group(self):
        name,ok=QW.QInputDialog.getText(self,'新建组','组名（例如：样品 A · 升压）')
        if ok and name.strip():
            group=self.project.add_group(name);self.mark_dirty('新建组',group=group);self.refresh_tree()
            self.tree.setCurrentItem(self.tree.topLevelItem(self.tree.topLevelItemCount()-1))
    def rename_group(self):
        g=self.current_group()
        if not g:return
        name,ok=QW.QInputDialog.getText(self,'重命名组','组名',text=g['name'])
        if ok and name.strip():
            old=g['name'];g['name']=name.strip();self.mark_dirty('重命名组',old=old,new=name,group_id=g['id']);self.refresh_tree();self.draw()
    def archive_selected(self):
        sp=self.current(False);g=self.current_group()
        if not g:return
        label=sp.name if sp else g['name']
        if QW.QMessageBox.question(self,'移除数据',f'从工作区移除“{label}”？\n数据与历史仍保留在项目内，可通过“恢复”找回。')!=QW.QMessageBox.Yes:return
        if sp:sp.metadata['archived']=True
        else:g['archived']=True
        self.mark_dirty('移除谱' if sp else '移除组',id=sp.id if sp else g['id']);self.refresh_tree();self.draw()
    def restore_archived(self):
        items=[('组：'+g['name'],g) for g in self.project.groups if g.get('archived')]
        items += [('谱：'+self.project.group_name(s)+' / '+s.name,s.metadata) for s in self.project.spectra if s.metadata.get('archived')]
        if not items:QW.QMessageBox.information(self,'恢复','没有被移除的数据。');return
        labels=[f'{i+1}. {v[0]}' for i,v in enumerate(items)];value,ok=QW.QInputDialog.getItem(self,'恢复','选择需要恢复的组或谱',labels,0,False)
        if ok:items[labels.index(value)][1]['archived']=False;self.mark_dirty('恢复数据',item=value);self.refresh_tree();self.draw()
    def move_spectrum(self,direction):
        sp=self.current();members=[s for s in self.project.active_spectra() if s.metadata.get('group_id')==sp.metadata.get('group_id')];idx=members.index(sp);nxt=idx+direction
        if 0<=nxt<len(members):
            a=self.project.spectra.index(sp);b=self.project.spectra.index(members[nxt]);self.project.spectra[a],self.project.spectra[b]=self.project.spectra[b],self.project.spectra[a]
            self.mark_dirty('调整组内顺序',spectrum=sp.id);self.refresh_tree(select=sp.id);self.draw()
    def move_to_group(self):
        spectra=self.targets()
        if not spectra:raise ValueError('请选择作用范围。')
        groups=[g for g in self.project.groups if not g.get('archived')];labels=[f'{i+1}. {g["name"]}' for i,g in enumerate(groups)]
        value,ok=QW.QInputDialog.getItem(self,'移动数据','将作用范围内的谱移动到组',labels,0,False)
        if ok:
            gid=groups[labels.index(value)]['id']
            for sp in spectra:sp.metadata['group_id']=gid
            self.mark_dirty('移动数据组',spectra=[s.id for s in spectra],destination=gid);self.refresh_tree();self.draw()
    def edit_metadata(self):
        sp=self.current();dialog=QW.QDialog(self);dialog.setWindowTitle('数据名称与实验条件');form=QW.QFormLayout(dialog)
        name=QW.QLineEdit(sp.name);value=QW.QLineEdit('' if sp.metadata.get('sequence_value') is None else str(sp.metadata['sequence_value']));unit=QW.QLineEdit(sp.metadata.get('sequence_unit',''))
        form.addRow('名称',name);form.addRow('压力/温度等条件值',value);form.addRow('单位（GPa、K 等）',unit);form.addRow(note('条件值用于峰位变化图横轴。留空时使用序号。跨组比较使用相同物理量和单位。'))
        bb=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);bb.accepted.connect(dialog.accept);bb.rejected.connect(dialog.reject);form.addRow(bb)
        if dialog.exec_()==QW.QDialog.Accepted:
            v=float(value.text()) if value.text().strip() else None
            if v is not None and not np.isfinite(v):raise ValueError('条件值必须有限。')
            if not name.text().strip():raise ValueError('谱名不能为空。')
            sp.name=name.text().strip();sp.metadata.update(sequence_value=v,sequence_unit=unit.text().strip());self.mark_dirty('编辑谱信息',spectrum=sp.id,metadata=sp.metadata);self.refresh_tree();self.draw()
    def import_files(self):
        paths,_=QW.QFileDialog.getOpenFileNames(self,'选择谱数据','','数据 (*.txt *.csv *.tsv *.dat *.xy *.xye *.chi *.xlsx *.xlsm);;所有文件 (*)')
        if not paths:return
        paths=sorted(paths,key=natural_key);dialog=ImportDialog(paths,self)
        if dialog.exec_()!=QW.QDialog.Accepted:return
        groups=[g for g in self.project.groups if not g.get('archived')]
        choices=['新建数据组']+[f'追加到：{g["name"]} [{i+1}]' for i,g in enumerate(groups)]+[f'替换整组：{g["name"]} [{i+1}]' for i,g in enumerate(groups)]
        mode,ok=QW.QInputDialog.getItem(self,'导入位置','新建、追加或替换（旧组可恢复）',choices,0,False)
        if not ok:return
        index=choices.index(mode);replace=None
        if index==0:
            name,ok=QW.QInputDialog.getText(self,'新组名称','组名',text=Path(paths[0]).stem)
            if not ok:return
            if not name.strip():raise ValueError('组名不能为空。')
            group=None
        elif index<=len(groups):group=groups[index-1]
        else:replace=groups[index-len(groups)-1];name=replace['name'];group=None
        opts=dialog.options();imported=[];sources={};messages=[]
        for path in paths:
            frame=read_table(path,opts['sheet']);specs,reports=import_spectra(path,frame,**opts);imported.extend(specs);messages.extend(reports);sources[specs[0].metadata['source_key']]=Path(path).read_bytes()
        if replace:replace['archived']=True
        if group is None:group=self.project.add_group(name)
        for sp in imported:sp.metadata['group_id']=group['id']
        checked=self.checked_ids()+[s.id for s in imported];self.project.spectra.extend(imported);self.project.sources.update(sources)
        self.mark_dirty('导入数据',group=group['id'],replaced_group=replace['id'] if replace else None,files=[Path(p).name for p in paths],reports=messages)
        self.refresh_tree(select=imported[0].id,checked=checked);self.auto_offset();self.log_message('\n'.join(messages));self.results.setCurrentWidget(self.log)
    def maybe_save(self):
        if not self.dirty:return True
        answer=QW.QMessageBox.question(self,'未保存的项目','保存当前项目的更改？',QW.QMessageBox.Save|QW.QMessageBox.Discard|QW.QMessageBox.Cancel)
        if answer==QW.QMessageBox.Cancel:return False
        if answer==QW.QMessageBox.Save:return bool(self.save())
        return True
    def new_project(self):
        if not self.maybe_save():return
        self.project=Project();self.path=None;self.dirty=False;self.reset_workspace();self.log.clear();self.update_title()
    def collect_settings(self):
        sp=self.current(False)
        self.project.settings.update(checked=self.checked_ids(),current=sp.id if sp else None,scope=self.scope.currentIndex(),breaks=self.breaks.text(),edge_points=self.edge_points.value(),outer=self.outer.currentIndex(),fit_range=self.fit_range.text(),model=self.model.currentText(),background=self.background.currentIndex(),radius=self.radius.value(),prominence=self.prominence.value(),raw_view=self.raw_view.isChecked(),only_current=self.only_current.isChecked())
        self.project.settings.update(clean_kind=self.clean_kind.currentIndex(),sg_window=self.window.value(),als_lambda=self.lam.value(),als_p=self.asym.value(),resample_n=self.resample_n.value(),max_peaks=self.max_peaks.value(),
                                     fit_track_ids=self.fit_track_ids,fit_unassigned=self.fit_unassigned,fit_sequence=self.fit_sequence.currentIndex(),
                                     global_locks=[self.lock_center.isChecked(),self.lock_width.isChecked(),self.lock_height.isChecked()],snap=self.snap.isChecked(),current_track=self.track_combo.currentData(),
                                     subtract_baseline=self.subtract_baseline.isChecked(),
                                     view_xlim=list(self.plot.ax.get_xlim()),view_ylim=list(self.plot.ax.get_ylim()))
        self.project.settings['center_sizes']=self.center_split.sizes()
        self.project.style.update(offset=self.offset.value(),normalized=self.norm_view.isChecked())
    def save(self,save_as=False):
        path=self.path
        if path is None or save_as:
            filename,_=QW.QFileDialog.getSaveFileName(self,'保存完整项目',str(path or app_home()/'未命名项目.spectra'),'谱析项目 (*.spectra)')
            if not filename:return False
            path=Path(filename)
            if path.suffix.lower()!='.spectra':path=path.with_suffix('.spectra')
        self.collect_settings();self.project.record('保存项目')
        if path.exists():shutil.copy2(path,path.with_suffix(path.suffix+'.bak'))
        self.project.save(path);self.path=path;self.dirty=False;self.update_title();self.log_message('已保存完整项目：'+str(path));return True
    def save_version(self,path=None):
        if path is None:
            folder=self.path.parent if self.path else app_home()
            name=(self.path.stem if self.path else '未命名项目')+'_版本_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.spectra'
            filename,_=QW.QFileDialog.getSaveFileName(self,'保存项目版本副本',str(folder/name),'谱析项目 (*.spectra)')
            if not filename:return
            path=Path(filename)
        path=Path(path)
        if path.suffix.lower()!='.spectra':path=path.with_suffix('.spectra')
        if self.path and path.resolve()==self.path.resolve():raise ValueError('版本副本请选择新的文件名，以保留当前工作项目。')
        self.collect_settings();self.project.record('保存版本副本',filename=path.name);self.project.save(path)
        if self.path is None:self.path=path;self.dirty=False
        else:self.dirty=True
        self.update_title();self.log_message('已保存项目版本：'+str(path))
    def project_data(self):
        from .project_data_dialog import ProjectDataDialog
        dialog=ProjectDataDialog(self.project,self)
        dialog.committed.connect(lambda:self.mark_dirty('保存共享数据表'));dialog.exec_()
    def open_project(self,path=None):
        if not self.maybe_save():return
        if not path:path,_=QW.QFileDialog.getOpenFileName(self,'打开项目',str(app_home()),'谱析项目 (*.spectra *.bak)')
        if not path:return
        project=Project.load(path);self.project=project;self.path=Path(path);self.dirty=False;self.reset_workspace();self.update_title();self.log.clear();self.log_message(f'已载入 {len(project.groups)} 个组、{len(project.spectra)} 条谱及完整处理历史。')
    def reset_workspace(self):
        self.preview={};self.noise_masks={};self.peak_marks=[];self.set_mode('browse');s=self.project.settings
        self.breaks.setText(s.get('breaks',''));self.edge_points.setValue(s.get('edge_points',1));self.outer.setCurrentIndex(s.get('outer',0));self.fit_range.setText(s.get('fit_range',''))
        self.model.setCurrentText(s.get('model','Gaussian'));self.background.setCurrentIndex(s.get('background',2));self.radius.setValue(s.get('radius',12));self.prominence.setValue(s.get('prominence',0))
        self.scope.setCurrentIndex(s.get('scope',0));self.raw_view.setChecked(s.get('raw_view',False));self.only_current.setChecked(s.get('only_current',False))
        self.view_mode.setCurrentIndex(int(s.get('only_current',False)));self.fit_track_ids=s.get('fit_track_ids');self.fit_unassigned=s.get('fit_unassigned',True);self.fit_sequence.setCurrentIndex(s.get('fit_sequence',0))
        self.clean_kind.setCurrentIndex(s.get('clean_kind',0));self.window.setValue(s.get('sg_window',9));self.lam.setValue(s.get('als_lambda',100000));self.asym.setValue(s.get('als_p',.01));self.resample_n.setValue(s.get('resample_n',2000));self.max_peaks.setValue(s.get('max_peaks',5));self.snap.setChecked(s.get('snap',True))
        for w,value in zip((self.lock_center,self.lock_width,self.lock_height),s.get('global_locks',[False,False,False])):w.setChecked(value)
        self.subtract_baseline.setChecked(s.get('subtract_baseline',False))
        self.load_style_controls();self.refresh_tracks(s.get('current_track'));self.refresh_tree(select=s.get('current'),checked=s.get('checked',[sp.id for sp in self.project.active_spectra()]));self.draw()
        if self.visible and 'view_xlim' in s:
            self.plot.ax.set_xlim(s['view_xlim']);self.plot.ax.set_ylim(s['view_ylim']);self.plot.canvas.draw_idle()
        self.center_split.setSizes(s.get('center_sizes',[650,155]))
        self.dirty=False
    def autosave(self):
        if not self.dirty or self.busy or not (self.project.spectra or self.project.analyses or self.project.dioptas or self.project.tables or self.project.peak_projects):return
        try:
            self.collect_settings();self.recovery_dir.mkdir(parents=True,exist_ok=True);self.project.save(self.recovery_dir/(self.project.id+'.spectra'));self.status_text.setText('已写入自动恢复副本；正式项目请用 Ctrl+S 保存。')
        except Exception as e:self.log_message('自动恢复写入失败：'+str(e))
    def open_recovery(self):
        paths=sorted(self.recovery_dir.glob('*.spectra'),key=lambda p:p.stat().st_mtime,reverse=True) if self.recovery_dir.exists() else []
        if not paths:QW.QMessageBox.information(self,'自动恢复','暂无自动保存副本。');return
        labels=[datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')+'  '+p.stem for p in paths];value,ok=QW.QInputDialog.getItem(self,'自动恢复','选择副本',labels,0,False)
        if ok:self.open_project(paths[labels.index(value)]);self.path=None;self.mark_dirty('打开恢复副本')
    def closeEvent(self,event):
        if self.busy:QW.QMessageBox.information(self,'批处理进行中','请先取消或等待完成。');event.ignore();return
        try:
            if self.maybe_save():event.accept()
            else:event.ignore()
        except Exception as e:self.error(e);event.ignore()
    def open_dioptas(self):
        from .dioptas_module import DioptasDialog
        dialog=DioptasDialog(self.project,self)
        dialog.exec_()
        if dialog.changed:self.mark_dirty();self.log_message('Dioptas 数据、条件对应表与绘图设置已保存在当前项目中。请保存项目文件。')
    def open_raw_sum(self):
        from .raw_sum_dialog import RawSumDialog
        dialog=RawSumDialog(self.project,self)
        def committed(result):
            result=result[0] if isinstance(result,list) else result
            self.mark_dirty();self.refresh_tree(select=result.id);self.draw();self.log_message('已建立加和结果，可由通用曲线的项目数据入口继续使用。')
        dialog.committed.connect(committed);dialog.exec_()
        if dialog.changed:self.mark_dirty()
