import copy
import json
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from .core import uid,now,json_ready
from .ui_layout import AdaptiveDialog,scrollable,plot_scroll,protect_vertical_layout
from .widgets import PlotWidget,button,note,table,fill_table,help_button,spin
from .result_analysis import FIELDS,GROUPS,statistics,statistics_records,trend,finite
from .statistical_groups import MODES,METRICS,identify_records,make_statistical_group,result_records,append_statistical_batch,combine_statistical_groups,summary_rows
from .analysis_selection import RecordSelection
from .collapsible import CollapsibleSection
from .dioptas_data import normalize_intensity_filter,intensity_matches

PLOT_FIELDS=dict(FIELDS,fwhm='FWHM（半高全宽）',height='峰强',hwhm='HWHM（半高半宽）')
STATISTICS_HELP='''<h2>选择 → 统计系列 → 绘图</h2>
<p>先填峰强 / 名称条件并确认，才显示候选树。母项目展开、子项目默认折叠。树中勾选只改变待选范围，不计算；添加或追加后才统计。主页面保留完整数据池，已有组不受筛选影响。</p>
<h3>一个统计组是一条曲线系列</h3><p>本次勾选的数据合并计算，每个峰一个结果点。每次选一个压力、计算后“追加到所选组”，可积累一条曲线。同组 / 峰使用同一种符号；每批方法和权重独立保存。点击组看明细，上移 / 下移可调整连线顺序。多批次先选明细行再载入，可修改该批次。</p>
<p>未启用权重是算术平均；启用后，正有效权重归一化计算均值与总体 SD。中位数、四分位数、总和在有效样本上等权计算。合并跨 X 数据为一个点时须明确指定结果 X 与单位。</p>
<h3>图形 → X → Y → Y 值 → 误差棒</h3><p>勾选的统计组直接用于图形。误差棒使用所选 Y 参数自身的总体 SD，均值上下各一个 SD。例如 FWHM 的误差棒用 FWHM 的 SD，不能用峰位 SD 替代。FWHM 为半高全宽，HWHM=FWHM/2。谱峰宽度不是统计误差。</p>
<p>①②区可以折叠。右侧默认核对表格，点击选项卡栏最右端“图像（展开后绘制）”后，图像独占整个结果区域；点击数据选项卡返回表格。打开图像才绘制。</p>
<h3>编辑与高清导出</h3><p>缩放旁的滑杆图标可编辑点、线、误差棒和图例，允许拖动图例并调整字号；只改样式，不改统计数值。保存图标可设厘米尺寸、DPI 与 PNG/TIFF/BMP/JPEG/PDF/SVG；清晰度由像素和 DPI 决定，PDF/SVG 支持矢量缩放。</p>
<h3>Delete、撤销与保存</h3><p>组表 / 结果表获得焦点时，Delete 或右键删除；Ctrl+Z 撤销、Ctrl+Y 重做，支持最近20次编辑。取消“用”仅隐藏。统计均值可建新数据项目继续分析；二次平均按汇总点计算，未必等于原始样本合并平均。</p>
<p>三级窗口自动暂存，返回二级“峰参数处理”统一保存完整 project；关闭二级窗口有未保存提示。成功导出后，同一项目记住图形格式、DPI、尺寸和目录。</p>'''


class ResultAnalysisDialog(AdaptiveDialog):
    committed=QC.pyqtSignal()
    def __init__(self,records,project,context,x_label='实验条件',parent=None,tracks_only=False):
        super().__init__(parent)
        if not records:raise ValueError('所选范围没有有效的拟合结果或已确认峰位。')
        self.records=identify_records(records);self.project=project;self.context=context;self.x_label=x_label;self.tracks_only=tracks_only
        self.stats=[];self.fits=[];self.curves=[];self.has_plot=False;self.loading=True;self.editing_group_id=None
        workspace=copy.deepcopy(project.settings.get('statistical_group_workspaces',{}).get(context,{}))
        self.statistical_groups=workspace.get('groups',[]);self.point_visibility=workspace.get('point_visibility',{});self.summary_columns=workspace.get('summary_columns',['统计组','X','单位','峰','峰位_均值','峰位_标准差','FWHM_均值','HWHM_均值','峰强_均值','峰面积_均值','峰位_N','权重'])
        self.undo_stack=workspace.get('undo',[]);self.redo_stack=workspace.get('redo',[]);self.series_styles=workspace.get('series_styles',{});self.legend_options=workspace.get('legend',{});self._last_plot_data=[];self._last_raw=False
        self._plot_dirty=True;self.editing_batch_id=None;self.linked_peak=None;self.filter_confirmed=False;self.filter_pending=True;self.applied_filter=None;self._saved_filter=workspace.get('confirmed_filter');self._applying_filter=False
        preset=getattr(parent,'state',{}).get('analysis_filter_defaults') if getattr(parent,'collection_only',False) else None
        rule=normalize_intensity_filter(workspace.get('intensity_filter',preset));self._valid_intensity=rule
        self.setWindowTitle('峰位选择与趋势' if tracks_only else '峰参数统计 · 选数据 → 建统计组 → 汇总绘图');self.resize(1500,900)
        root=QW.QVBoxLayout(self);header=QW.QHBoxLayout();header.addWidget(note('① 峰筛选并确认 → ② 建统计组 → ③ 汇总绘图。数据池与已有结果保持不变。'),1)
        self.context_help=help_button(self,'统计工作流与数据再利用',STATISTICS_HELP);header.addWidget(self.context_help);root.addLayout(header)
        self.splitter=QW.QSplitter();root.addWidget(self.splitter,1)
        selection_controls=QW.QWidget();sel_layout=QW.QVBoxLayout(selection_controls);sel_layout.setContentsMargins(0,0,0,0)
        form=QW.QFormLayout();self.group=QW.QComboBox();self.group.addItem('全部组',None);self.spectrum=QW.QComboBox();self.spectrum.addItem('全部项目 / 谱',None)
        self.peak=QW.QComboBox();self.peak.addItem('全部峰（分别统计）',None)
        for widget,key in [(self.group,'group'),(self.spectrum,'project'),(self.peak,'peak')]:
            for value in dict.fromkeys(row[key] for row in self.records):widget.addItem(value,value)
        form.addRow('数据组',self.group);form.addRow('项目',self.spectrum);form.addRow('峰',self.peak);sel_layout.addLayout(form)
        intensity_box=QW.QGroupBox('峰强初筛（仅用于本次分析）');il=QW.QVBoxLayout(intensity_box)
        self.intensity_enabled=QW.QCheckBox('启用峰强筛选');self.intensity_enabled.setChecked(rule['enabled']);il.addWidget(self.intensity_enabled)
        self.intensity_comparison=QW.QComboBox()
        for key,label in [('gt','峰强 > 阈值'),('ge','峰强 ≥ 阈值'),('lt','峰强 < 阈值'),('le','峰强 ≤ 阈值'),('between','下限 ≤ 峰强 ≤ 上限'),('outside','峰强 < 下限 或 > 上限')]:self.intensity_comparison.addItem(label,key)
        self.intensity_comparison.setCurrentIndex(self.intensity_comparison.findData(rule['comparison']));il.addWidget(self.intensity_comparison)
        self.intensity_threshold=spin(rule['threshold'],-1e15,1e15,8);self.intensity_upper=spin(rule['upper'],-1e15,1e15,8)
        threshold_form=QW.QFormLayout();self.intensity_lower_label=QW.QLabel('阈值');threshold_form.addRow(self.intensity_lower_label,self.intensity_threshold);threshold_form.addRow('上限',self.intensity_upper);il.addLayout(threshold_form)
        self.intensity_note=note('');il.addWidget(self.intensity_note);sel_layout.addWidget(intensity_box)
        self.selector=RecordSelection(self.records,self,auto_apply=False);sel_layout.addWidget(self.selector);protect_vertical_layout(selection_controls)
        area=scrollable(selection_controls,'statisticsSelectionScroll');area.setMinimumWidth(210);area.setMaximumWidth(340);self.selection_section=CollapsibleSection('① 峰筛选',area,pane=True);self.splitter.addWidget(self.selection_section)
        controls=QW.QWidget();left=QW.QVBoxLayout(controls);left.setContentsMargins(0,0,0,0)
        self.control_tabs=QW.QTabWidget();left.addWidget(self.control_tabs)
        group_page=QW.QWidget();gl=QW.QVBoxLayout(group_page)
        self.group_name=QW.QLineEdit('统计组 '+str(len(self.statistical_groups)+1));gl.addWidget(QW.QLabel('统计组 / 曲线系列名称'));gl.addWidget(self.group_name)
        self.stat_mode=QW.QComboBox()
        for key,label in MODES.items():self.stat_mode.addItem(label,key)
        self.stat_mode.setCurrentIndex(self.stat_mode.findData('pooled'));self.stat_mode.hide()
        gl.addWidget(note('本次勾选的数据合并统计，每个峰分别得到一个结果点。同一压力的不同区域可分别建组；其他压力点的结果可追加到同一曲线系列。'))
        self.weighted=QW.QCheckBox('启用归一化权重');self.weight=QW.QComboBox()
        for key in ('height','fwhm','area','center'):self.weight.addItem('峰强' if key=='height' else FIELDS[key],key)
        gl.addWidget(self.weighted);gl.addWidget(self.weight)
        gl.addWidget(note('不勾选为算术平均；勾选后用正的有效权重归一化，计算均值与总体标准差。无有效权重留空。中位数 / 四分位数与总和按有效样本等权计算。'))
        self.custom_x=QW.QCheckBox('指定本次结果 X（跨压力合并时填写）');self.result_x=QW.QLineEdit();self.result_x.setPlaceholderText('跨压力合并时必须明确填写')
        self.result_unit=QW.QLineEdit(next((r.get('unit','') for r in self.records if r.get('unit')),''))
        gl.addWidget(self.custom_x);gl.addWidget(self.result_x);gl.addWidget(self.result_unit)
        self.merge_peaks=QW.QCheckBox('合并不同峰（请确认物理含义）');gl.addWidget(self.merge_peaks)
        self.add_group_button=button('添加为新的统计组',self.add_statistical_group,True);gl.addWidget(self.add_group_button)
        self.append_group_button=button('本次统计追加到所选组',self.append_to_statistical_group);gl.addWidget(self.append_group_button)
        self.update_group_button=button('用当前选择更新所选统计组',self.update_statistical_group);self.update_group_button.setEnabled(False);gl.addWidget(self.update_group_button)
        self.update_target_note=note('选择已有统计组，设为更新 / 追加目标；载入设置可恢复该组原来的输入。');gl.addWidget(self.update_target_note)
        self.groups_table=table(['用','统计组','输入数','结果点','方法']);self.groups_table.setMinimumHeight(240);self.groups_table.setMaximumHeight(340);gl.addWidget(self.groups_table)
        self.groups_table.setSelectionMode(QW.QAbstractItemView.ExtendedSelection)
        gl.addWidget(button('载入所选组的设置 / 数据选择',self.restore_statistical_group));gl.addWidget(button('所选组并为同一曲线系列…',self.combine_groups));gl.addWidget(button('删除所选统计组',self.remove_statistical_group))
        history=QW.QHBoxLayout();self.undo_button=button('撤销编辑',self.undo_groups);self.redo_button=button('重做编辑',self.redo_groups);history.addWidget(self.undo_button);history.addWidget(self.redo_button);gl.addLayout(history)
        gl.addWidget(note('可反复选取同一压力下不同区域建立多个组；也可跨压力建立一个系列，每个压力分别一个点。勾选“用”控制绘图与汇总输出。'))
        self.grouping=QW.QComboBox()
        for key,label in GROUPS.items():self.grouping.addItem(label,key)
        self.grouping.hide();self.stats_button=button('快速统计预览（不加入组）',self.compute_stats);gl.addWidget(self.stats_button)
        self.control_tabs.addTab(group_page,'统计组')
        plot_page=QW.QWidget();pl=QW.QVBoxLayout(plot_page)
        self.source=QW.QComboBox();self.source.addItem('原始峰记录','raw')
        if not tracks_only:self.source.addItem('快速统计预览均值','statistics');self.source.addItem('勾选的统计组结果','custom')
        self.x_mode=QW.QComboBox();self.x_mode.addItem('设置的 X（压力、温度等）','condition');self.x_mode.addItem('序号','sequence')
        self.field=QW.QComboBox()
        for key,label in PLOT_FIELDS.items():
            if not tracks_only or key=='center':self.field.addItem(label,key)
        self.metric=QW.QComboBox()
        for key,label in METRICS.items():self.metric.addItem(label,key)
        self.plot_kind=QW.QComboBox();self.plot_kind.addItems(['散点图','点线图（按 X 排序）','误差棒图','线图（按 X 排序）','点线 + 误差棒'])
        self.error_source=QW.QComboBox();self.plot_data_note=note('')
        form=QW.QFormLayout()
        self.source.hide()
        for label,widget in [('图形',self.plot_kind),('横轴',self.x_mode),('Y 参数',self.field),('Y 值取法',self.metric),('Y 方向误差棒',self.error_source)]:form.addRow(label,widget)
        pl.addLayout(form);pl.addWidget(self.plot_data_note);pl.addWidget(button('绘制所选数据 / 更新图',self.plot_summary,True));pl.addWidget(button('选择汇总表输出列…',self.choose_summary_columns))
        pl.addWidget(button('所选统计结果 → 新数据项目…',self.results_to_project))
        self.degree=QW.QComboBox();self.degree.addItems(['线性（1 阶）','二次（2 阶）','三次（3 阶）'])
        self.breaks=QW.QLineEdit();self.breaks.setPlaceholderText('分界 X，例如 10, 25；留空单段')
        self.fit_range=QW.QLineEdit();self.fit_range.setPlaceholderText('范围 xmin, xmax；留空全部')
        for widget in (self.degree,self.breaks,self.fit_range):pl.addWidget(widget)
        pl.addWidget(button('对所选数据拟合分段趋势',self.compute_trend,True));pl.addWidget(note('各统计组 / 峰分别拟合。同一 X 可保留多个点，不自动平均；分界归右段，各段独立，不强制连续。统计误差棒为离散程度，不是峰位拟合误差。'))
        self.control_tabs.addTab(plot_page,'汇总 / 绘图 / 趋势')
        if tracks_only:self.control_tabs.setTabVisible(0,False);self.metric.hide()
        left.addStretch();self.save_button=button('保存分析与统计工作区到项目',self.save,True);self.save_button.hide()
        left.addWidget(note('分析工作区自动暂存；返回上一级“峰参数处理”统一保存项目。'))
        left.addWidget(button('导出所选统计 / 趋势数据…',self.export_tables));left.addWidget(button('导出当前分析图…',self.export_figure))
        self.controls_scroll=scrollable(controls,'statisticsMethodScroll');self.controls_scroll.setMinimumWidth(220);self.controls_scroll.setMaximumWidth(360);self.method_section=CollapsibleSection('② 统计组 / 绘图设置',self.controls_scroll,pane=True);self.splitter.addWidget(self.method_section)
        right=QW.QWidget();rl=QW.QVBoxLayout(right);rl.setContentsMargins(0,0,0,0);rl.setSpacing(8)
        self.plot=PlotWidget();self.plot.editor_callback=self.edit_plot;self.plot.toolbar._actions['edit_plot'].setVisible(True);self.plot.canvas.mpl_connect('button_release_event',self.capture_legend_position)
        self.plot_view=plot_scroll(self.plot,'resultPlotViewport');self.tables=QW.QTabWidget();self.tables.setMinimumHeight(100)
        self.detail_table=table([]);self.detail_table.setMinimumHeight(260);self.detail_table.itemChanged.connect(self.detail_edited)
        self.tables.addTab(self.detail_table,'所选统计组明细')
        self.summary_table=table([]);self.stat_table=table(['分组','参数','N','跳过','均值 / 重心','总体标准差','中位数','最小','最大','有效 N'])
        if not tracks_only:self.tables.addTab(self.summary_table,'统计组汇总（勾选点）');self.tables.addTab(self.stat_table,'完整描述统计')
        self.trend_table=table(['组 / 峰','段','X 最小','X 最大','N','a0','a1','a2','a3','RMSE','R²']);self.tables.addTab(self.trend_table,'趋势系数')
        self.input_table=table(['数据组','项目 / 谱','拟合文件夹','图片 / 来源','峰','X','峰位','FWHM','峰强','面积']);self.tables.addTab(self.input_table,'本次选择的原始峰记录')
        data_panel=QW.QWidget();dl=QW.QVBoxLayout(data_panel);dl.setContentsMargins(0,0,0,0);dl.addWidget(self.tables,1)
        self.result_order_controls=QW.QWidget();order_layout=QW.QVBoxLayout(self.result_order_controls);order_layout.setContentsMargins(0,0,0,0)
        order=QW.QHBoxLayout();order.addWidget(button('↑ 上移结果点',lambda:self.move_result(-1)));order.addWidget(button('↓ 下移结果点',lambda:self.move_result(1)))
        self.plot_order=QW.QComboBox();self.plot_order.addItem('连线按 X 排序','x');self.plot_order.addItem('连线按明细顺序','manual');order.addWidget(self.plot_order);order_layout.addLayout(order)
        order_layout.addWidget(note('点击左侧统计组查看明细。X / 单位可双击修改；均值由输入计算。多批次系列选中结果行后，可载入该批输入重新统计。上移 / 下移可调整连线顺序。'));dl.addWidget(self.result_order_controls)
        # A fixed corner entry remains reachable even when the data tabs scroll.
        # Its page shares the entire result area with the tables.
        self.plot_page_index=self.tables.addTab(self.plot_view,'图像（展开后绘制）');self.tables.setTabVisible(self.plot_page_index,False)
        self.plot_button=QW.QToolButton();self.plot_button.setText('图像（展开后绘制）');self.plot_button.setProperty('section',True)
        self.plot_button.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon);self.plot_button.setCheckable(True);self.plot_button.setArrowType(QC.Qt.RightArrow)
        self.plot_button.setToolTip('切换到完整图像区域；点击左侧数据选项卡返回表格。');self.tables.setCornerWidget(self.plot_button,QC.Qt.TopRightCorner)
        self._last_data_page=0;self.plot_button.clicked.connect(self.switch_result_view);self.tables.currentChanged.connect(self.result_page_changed)
        self.data_section=CollapsibleSection('③ 统计组数据',data_panel,True)
        rl.addWidget(self.data_section,1)
        self.data_section.expanded_changed.connect(self.result_section_changed)
        self.plot_order.currentIndexChanged.connect(self.plot_controls_changed)
        self.report=note('');rl.addWidget(self.report);self.splitter.addWidget(right);self.splitter.setStretchFactor(2,1);self.splitter.setSizes([260,290,900])
        for section in (self.selection_section,self.method_section):section.expanded_changed.connect(self.workflow_sections_changed)
        settings=workspace.get('plot_options') or project.settings.get('result_analysis_options',{}).get(context,{})
        self._preferred_error=settings.get('error_source');self.plot_order.setCurrentIndex(max(0,self.plot_order.findData(settings.get('plot_order','x'))))
        for key,widget in self.combos().items():
            if key in settings:
                index=widget.findData(settings[key])
                if index>=0:widget.setCurrentIndex(index)
        self.weighted.setChecked(settings.get('weighted',False) and not tracks_only);self.degree.setCurrentIndex(settings.get('degree',1)-1);self.plot_kind.setCurrentIndex(settings.get('plot_kind',0))
        self.breaks.setText(settings.get('breaks',''));self.fit_range.setText(settings.get('range',''));self.selector.restore(workspace.get('selection',{}))
        if self.statistical_groups and not tracks_only:self.source.setCurrentIndex(self.source.findData('custom'))
        self.selector.changed.connect(self.selection_changed)
        self.selector.filter_changed.connect(self.prefilter_changed);self.selector.confirm_requested.connect(self.confirm_filter_clicked)
        for widget in (self.group,self.spectrum,self.peak):widget.currentIndexChanged.connect(self.prefilter_changed)
        for widget in (self.grouping,self.weight):widget.currentIndexChanged.connect(self.selection_changed)
        for widget in (self.source,self.x_mode,self.field,self.metric,self.plot_kind):widget.currentIndexChanged.connect(self.plot_controls_changed)
        self.error_source.currentIndexChanged.connect(self.plot_controls_changed)
        self.weighted.toggled.connect(self.selection_changed);self.custom_x.toggled.connect(self.editor_controls);self.stat_mode.currentIndexChanged.connect(self.editor_controls)
        self.degree.currentIndexChanged.connect(self.trend_settings_changed);self.breaks.textChanged.connect(self.trend_settings_changed);self.fit_range.textChanged.connect(self.trend_settings_changed)
        self.intensity_enabled.toggled.connect(self.intensity_changed);self.intensity_comparison.currentIndexChanged.connect(self.intensity_changed)
        self.intensity_threshold.valueChanged.connect(self.intensity_changed);self.intensity_upper.valueChanged.connect(self.intensity_changed)
        self.groups_table.itemChanged.connect(self.group_visibility_changed);self.groups_table.currentCellChanged.connect(self.target_group_selected);self.summary_table.itemChanged.connect(self.point_visibility_changed)
        gl.setSizeConstraint(QW.QLayout.SetMinimumSize);pl.setSizeConstraint(QW.QLayout.SetMinimumSize);left.setSizeConstraint(QW.QLayout.SetMinimumSize)
        self.control_tabs.currentChanged.connect(self.size_method_page)
        self.install_group_actions();self.loading=False;self.refresh_groups();self.editor_controls();self.intensity_changed();self.invalidate();self.size_method_page()
        self.stats=copy.deepcopy(workspace.get('quick_statistics',[]));self.fits=copy.deepcopy(workspace.get('trends',[]));self.curves=copy.deepcopy(workspace.get('curves',[]))
        if self.stats:self.show_statistics(self.stats)
        if self.fits:self.fill_trend_table()

    def size_method_page(self,*args):
        page=self.control_tabs.currentWidget()
        if page and page.layout():
            page.ensurePolished()
            for control in page.findChildren(QW.QPushButton):
                control.ensurePolished()
                if hasattr(control,'protect_height'):control.protect_height()
            page.layout().invalidate();height=page.layout().totalSizeHint().height();page.setMinimumHeight(height)
            self.control_tabs.setFixedHeight(height+self.control_tabs.tabBar().sizeHint().height()+20);page.layout().activate()
    def result_section_changed(self,*args):
        if self.plot_is_active():self.result_page_changed(self.plot_page_index)
    def workflow_sections_changed(self,*args):
        self.splitter.setSizes([300 if self.selection_section.is_expanded() else 50,340 if self.method_section.is_expanded() else 50,1000])
    def plot_is_active(self):return self.tables.currentWidget() is self.plot_view and self.data_section.is_expanded()
    def show_plot(self):
        self.data_section.set_expanded(True);self.tables.setCurrentWidget(self.plot_view)
    def switch_result_view(self,show_plot):
        if show_plot:self.show_plot()
        else:self.tables.setCurrentIndex(self._last_data_page)
    def result_page_changed(self,index):
        active=index==self.plot_page_index
        if not active:self._last_data_page=index
        self.plot_button.setChecked(active);self.plot_button.setArrowType(QC.Qt.DownArrow if active else QC.Qt.RightArrow)
        self.result_order_controls.setVisible(not active)
        if active and not self.loading and self._plot_dirty:
            if self.source.currentData()=='custom' or self.selection_ready():self.plot_summary(reveal=False)
            else:self.report.setText('请先确认筛选并建立统计组，再绘图。')
    def refresh_detail(self):
        index=self.groups_table.currentRow();self._detail_rows=[]
        if 0<=index<len(self.statistical_groups):self._detail_rows=self.statistical_groups[index]['summary_rows']
        self._detail_keys=['子项目','峰','X','单位','峰位_均值','峰位_标准差','FWHM_均值','FWHM_标准差','峰强_均值','峰强_标准差','峰位_N','权重']
        self.detail_table.blockSignals(True);self.detail_table.setColumnCount(len(self._detail_keys));self.detail_table.setHorizontalHeaderLabels(self._detail_keys)
        fill_table(self.detail_table,[[r.get(k) for k in self._detail_keys] for r in self._detail_rows])
        for i in range(len(self._detail_rows)):
            for key in ('X','单位'):
                item=self.detail_table.item(i,self._detail_keys.index(key));item.setFlags(item.flags()|QC.Qt.ItemIsEditable)
        self.detail_table.blockSignals(False)
    def detail_edited(self,item):
        if self.loading:return
        key=self._detail_keys[item.column()]
        if key not in ('X','单位'):return
        try:
            value=float(item.text()) if key=='X' else item.text()
            if key=='X' and not finite(value):raise ValueError('X 必须为有限数值。')
            group=self.selected_group();identifier=self._detail_rows[item.row()]['result_id'];self.checkpoint_groups()
            for row in group['statistics']:
                if row['label']==identifier:row['x' if key=='X' else 'unit']=value
            group.setdefault('result_edits',[]).append(dict(result_id=identifier,column=key,value=value,created=now()))
            group['summary_rows']=summary_rows(group['statistics']);self.group_mutated('修改统计结果坐标',group)
        except ValueError as error:self.refresh_detail();QW.QMessageBox.warning(self,'修改未完成',str(error))
    def move_result(self,direction):
        group=self.selected_group();index=self.detail_table.currentRow();rows=group['summary_rows'];target=index+direction
        if not 0<=index<len(rows) or not 0<=target<len(rows):return
        self.checkpoint_groups();ids=[r['result_id'] for r in rows];ids[index],ids[target]=ids[target],ids[index]
        rank={identifier:i for i,identifier in enumerate(ids)};group['statistics'].sort(key=lambda r:rank[r['label']])
        group['result_order']=ids;group['summary_rows']=summary_rows(group['statistics']);self.plot_order.setCurrentIndex(self.plot_order.findData('manual'))
        self.group_mutated('调整统计结果顺序',group);self.detail_table.selectRow(target)
    def showEvent(self,event):
        super().showEvent(event);self.size_method_page();QC.QTimer.singleShot(0,self.size_method_page)
    def target_group_selected(self,*args):
        index=self.groups_table.currentRow()
        if self.loading or not 0<=index<len(self.statistical_groups):return
        group=self.statistical_groups[index];self.editing_group_id=group['id'];self.group_name.setText(group['name']);self.editing_batch_id=None;self.update_group_button.setEnabled(not group.get('batches'))
        self.update_group_button.setEnabled(not group.get('batches') and self.selection_ready())
        self.update_target_note.setText('当前目标：'+group['name']+('（多批次系列：可追加或删点）' if group.get('batches') else '；更新使用左侧已确认的待选记录。'))
        self.groups_table.blockSignals(True)
        for row,g in enumerate(self.statistical_groups):
            for column in range(self.groups_table.columnCount()):
                item=self.groups_table.item(row,column)
                if item:item.setBackground(QG.QBrush(QG.QColor('#385A6A')) if row==index else QG.QBrush())
        self.groups_table.blockSignals(False);self.refresh_detail();self.tables.setCurrentWidget(self.detail_table);self.editor_controls()

    def intensity_rule(self):
        return normalize_intensity_filter(dict(enabled=self.intensity_enabled.isChecked(),comparison=self.intensity_comparison.currentData(),threshold=self.intensity_threshold.value(),upper=self.intensity_upper.value()))
    def intensity_changed(self,*args):
        if self.loading:return
        active=self.intensity_enabled.isChecked();ranged=self.intensity_comparison.currentData() in ('between','outside')
        self.intensity_comparison.setEnabled(active);self.intensity_threshold.setEnabled(active);self.intensity_upper.setEnabled(active and ranged);self.intensity_lower_label.setText('下限' if ranged else '阈值')
        try:rule=self.intensity_rule()
        except ValueError as error:self.intensity_note.setText(str(error)+'；请修正后再统计。');self.prefilter_changed();return
        self._valid_intensity=rule;self.intensity_note.setText('填完峰强与名称条件后，点击下方“确认筛选”；数据池及已有统计结果不改写。');self.prefilter_changed()

    def selection_ready(self):return self.filter_confirmed and not self.filter_pending
    def prefilter_changed(self,*args):
        if self.loading or self._applying_filter:return
        self.filter_pending=True;self.selector.pending_note.setText(f'数据池共 {len(self.records)} 条峰记录。条件待确认；已显示的初筛结果在确认前不变。')
        self.editor_controls();self.report.setText('请确认峰筛选条件，再选数据用于统计或原始趋势。已有统计结果不受影响。')
    def filter_definition(self):
        return dict(group=self.group.currentData(),project=self.spectrum.currentData(),peak=self.peak.currentData(),intensity=self.intensity_rule(),name={k:v for k,v in self.selector.options().items() if k!='checked'})
    def confirm_filter_clicked(self):
        try:self.confirm_filters()
        except ValueError as error:QW.QMessageBox.warning(self,'筛选未完成',str(error))
    def confirm_filters(self):
        definition=self.filter_definition();rule=definition['intensity']
        keep=self.selector.checked_ids() if definition in (self.applied_filter,self._saved_filter) else None
        self.selector.predicate=lambda row:all(definition[key] is None or row.get(key)==definition[key] for key in ('group','project','peak')) and (not rule['enabled'] or intensity_matches(row.get('height'),rule))
        self._applying_filter=True
        try:
            self.selector.apply_filter(force=True)
            self.selector.set_checked(self.selector.visible_ids if keep is None else keep)
        finally:self._applying_filter=False
        self.applied_filter=copy.deepcopy(definition);self.filter_confirmed=True;self.filter_pending=False;self._valid_intensity=rule
        self.selector.pending_note.setText(f'已确认初筛：从 {len(self.records)} 条中纳入 {len(self.selector.visible_ids)} 条。可继续在树中勾选。')
        self.project.record('确认峰筛选',context=self.context,filters=definition,pool_count=len(self.records),candidate_count=len(self.selector.visible_ids))
        self.selection_changed();self.sync_workspace();self.committed.emit()
    def require_confirmed_selection(self):
        if not self.selection_ready():raise ValueError('请先点击左侧“确认筛选 / 更新数据选择”。修改初筛条件后也需要重新确认。')
    def receive_intensity_filter(self,rule):
        controls=(self.intensity_enabled,self.intensity_comparison,self.intensity_threshold,self.intensity_upper)
        for control in controls:control.blockSignals(True)
        self.intensity_enabled.setChecked(rule['enabled']);self.intensity_comparison.setCurrentIndex(self.intensity_comparison.findData(rule['comparison']));self.intensity_threshold.setValue(rule['threshold']);self.intensity_upper.setValue(rule['upper'])
        for control in controls:control.blockSignals(False)
        self.intensity_changed()
    def selection_changed(self,*args):
        if self.loading:return
        self.editor_controls();self.stats=[];self._selection_dirty=True
        if self.source.currentData()!='custom':
            self.fits=[];self.curves=[];self.trend_table.setRowCount(0);self.save_button.setEnabled(bool(self.statistical_groups))
        self.report.setText(f'待选 {len(self.selected_records())} 条峰记录。尚未计算；点击添加 / 追加统计组，或主动更新图形。已有统计结果保持不变。')
    def update_input_table(self):
        rows=self.selected_records();fill_table(self.input_table,[[r.get('source_display',r.get('source')) if key=='source' else r.get(key) for key in ('group','project','folder','source','peak','x','center','fwhm','height','area')] for r in rows]);self._selection_dirty=False
    def trend_settings_changed(self,*args):
        if self.loading:return
        self.fits=[];self.curves=[];self.trend_table.setRowCount(0)
        self.report.setText('趋势设置已改变；点击拟合按钮重新计算。')
    def refresh_plot_controls(self):
        raw=self.source.currentData()=='raw';field=self.field.currentData();error_plot=self.plot_kind.currentIndex() in (2,4)
        self.metric.blockSignals(True)
        for index,(key,label) in enumerate(METRICS.items()):self.metric.setItemText(index,PLOT_FIELDS[field]+'的'+label)
        if error_plot and not raw:self.metric.setCurrentIndex(self.metric.findData('mean'))
        self.metric.setEnabled(not raw and not error_plot);self.metric.blockSignals(False)
        choice=getattr(self,'_preferred_error',None)
        choices=[]
        if not raw:choices.append(('std',PLOT_FIELDS[field]+'的总体标准差 SD'))
        choices.append(('none','无误差棒'))
        self.error_source.blockSignals(True);self.error_source.clear()
        for key,label in choices:self.error_source.addItem(label,key)
        self.error_source.setCurrentIndex(max(0,self.error_source.findData(choice)));self.error_source.setEnabled(error_plot and len(choices)>1);self.error_source.blockSignals(False)
        source_label='左侧选中的原始峰记录' if raw else '快速统计预览' if self.source.currentData()=='statistics' else '已勾选的统计组结果'
        detail='；SD 对当前 Y 参数单独计算，误差棒为均值上下各一个 SD。' if error_plot and not raw else ''
        self.plot_data_note.setText('绘图数据：'+source_label+detail)
    def plot_controls_changed(self,*args):
        if self.loading:return
        if self.sender() is self.error_source:self._preferred_error=self.error_source.currentData()
        previous_metric=self.metric.currentData()
        if self.sender() in (self.source,self.x_mode,self.field,self.metric):self.fits=[];self.curves=[];self.trend_table.setRowCount(0)
        self.refresh_plot_controls()
        if previous_metric!=self.metric.currentData():self.fits=[];self.curves=[];self.trend_table.setRowCount(0)
        if self.plot_is_active() and (self.source.currentData()=='custom' or self.selection_ready()):self.plot_summary(reveal=False)
        else:self._plot_dirty=True
    def group_state(self):return copy.deepcopy(dict(groups=self.statistical_groups,visibility=self.point_visibility,styles=self.series_styles))
    def checkpoint_groups(self):
        self.undo_stack.append(self.group_state());self.undo_stack=self.undo_stack[-20:];self.redo_stack=[]
    def apply_group_state(self,state):
        self.statistical_groups=copy.deepcopy(state['groups']);self.point_visibility=copy.deepcopy(state['visibility']);self.series_styles=copy.deepcopy(state.get('styles',{}));self.editing_group_id=None;self.update_group_button.setEnabled(False)
    def undo_groups(self):
        if not self.undo_stack:return
        self.redo_stack.append(self.group_state());self.apply_group_state(self.undo_stack.pop());self.group_mutated('撤销统计组编辑',None)
    def redo_groups(self):
        if not self.redo_stack:return
        self.undo_stack.append(self.group_state());self.apply_group_state(self.redo_stack.pop());self.group_mutated('重做统计组编辑',None)
    def selected_group_indices(self):return sorted({index.row() for index in self.groups_table.selectionModel().selectedRows()})
    def append_to_statistical_group(self):
        self.require_confirmed_selection();group=self.selected_group();value=float(self.result_x.text()) if self.stat_mode.currentData()=='pooled' and self.custom_x.isChecked() else None
        self.intensity_rule();batch=make_statistical_group(self.selected_records(),group['name'],self.stat_mode.currentData(),self.weight.currentData() if self.weighted.isChecked() else None,value,self.result_unit.text(),self.merge_peaks.isChecked())
        self.checkpoint_groups();index=self.statistical_groups.index(group);batch['selection_filter']=copy.deepcopy(self.applied_filter);self.statistical_groups[index]=append_statistical_batch(group,batch)
        self.group_mutated('追加独立统计结果到系列',self.statistical_groups[index]);self.groups_table.selectRow(index)
    def combine_groups(self,name=None):
        indices=self.selected_group_indices()
        if len(indices)<2:raise ValueError('请用 Ctrl / Shift 选择至少两个统计组。')
        if name is None:
            name,ok=QW.QInputDialog.getText(self,'并为同一曲线系列','系列名称',text=self.statistical_groups[indices[0]]['name'])
            if not ok:return
        if any(g['name']==name.strip() and i not in indices for i,g in enumerate(self.statistical_groups)):raise ValueError('已有同名统计组，请使用其他名称。')
        combined=combine_statistical_groups([self.statistical_groups[i] for i in indices],name);self.checkpoint_groups()
        self.statistical_groups=[g for i,g in enumerate(self.statistical_groups) if i not in indices];self.statistical_groups.insert(indices[0],combined);self.group_mutated('并组为同一曲线系列',combined)
    def rename_group(self):
        group=self.selected_group();name,ok=QW.QInputDialog.getText(self,'重命名统计组','系列名称',text=group['name'])
        if not ok:return
        name=name.strip()
        if not name or any(g['name']==name and g['id']!=group['id'] for g in self.statistical_groups):raise ValueError('名称不能为空或重复。')
        self.checkpoint_groups();old=group['name'];group['name']=name
        for row in group['statistics']:row['group']=name;row['display_label']=name+' / '+row.get('project','')+' / '+row['peak']
        for key in list(self.series_styles):
            values=json.loads(key)
            if values[0]==old:self.series_styles[json.dumps([name,values[1]],ensure_ascii=False)]=self.series_styles.pop(key)
        group['summary_rows']=summary_rows(group['statistics']);self.group_mutated('重命名统计组',group)
    def remove_result_points(self):
        indices={index.row() for index in self.summary_table.selectionModel().selectedRows()}
        if not indices:raise ValueError('请先选择要删除的统计结果行。')
        identifiers={self._summary_rows[i]['result_id'] for i in indices};self.checkpoint_groups()
        for group in self.statistical_groups:
            group['statistics']=[row for row in group['statistics'] if row['label'] not in identifiers];group['summary_rows']=summary_rows(group['statistics'])
            for batch in group.get('batches',[]):
                batch['statistics']=[row for row in batch['statistics'] if row['label'] not in identifiers];batch['summary_rows']=summary_rows(batch['statistics'])
            if group.get('batches'):group['batches']=[batch for batch in group['batches'] if batch['statistics']]
        self.statistical_groups=[group for group in self.statistical_groups if group['statistics']];self.group_mutated('删除统计结果点',None,result_ids=list(identifiers))
    def install_group_actions(self):
        self._edit_actions=[]
        for widget,remove in ((self.groups_table,self.remove_statistical_group),(self.summary_table,self.remove_result_points)):
            actions=[]
            for label,shortcut,callback in [('删除所选条目','Delete',remove),('撤销编辑','Ctrl+Z',self.undo_groups),('重做编辑','Ctrl+Y',self.redo_groups)]:
                action=QW.QAction(label,widget);action.setShortcut(QG.QKeySequence(shortcut));action.setShortcutContext(QC.Qt.WidgetWithChildrenShortcut)
                def invoke(checked=False,fn=callback):
                    try:fn()
                    except Exception as error:QW.QMessageBox.warning(self,'操作未完成',str(error))
                action.triggered.connect(invoke);widget.addAction(action);actions.append(action)
            if widget is self.groups_table:
                action=QW.QAction('重命名所选组…',widget);action.triggered.connect(lambda:self.rename_group());widget.addAction(action)
            widget.setContextMenuPolicy(QC.Qt.ActionsContextMenu);self._edit_actions.extend(actions)
    def plot_series_keys(self):return list(dict.fromkeys((r['group'],r['peak']) for r in self._last_plot_data))
    def series_style(self,key):
        encoded=json.dumps(key,ensure_ascii=False)
        if encoded not in self.series_styles:
            index=len(self.series_styles);self.series_styles[encoded]=dict(color=self.project.style['colors'][index%len(self.project.style['colors'])],marker=['o','s','^','D','v','P','X','*'][index%8],markersize=5.5,linestyle='-',linewidth=1.4,elinewidth=1.,capsize=3.)
        return self.series_styles[encoded]
    def edit_plot(self):
        from .plot_appearance import PlotAppearanceDialog
        if not self.has_plot:raise ValueError('请先绘制需要编辑的图形。')
        self.appearance_dialog=PlotAppearanceDialog(self);self.appearance_dialog.show()
    def enable_legend_drag(self):
        legend=self.plot.ax.get_legend()
        if legend:legend.set_draggable(self.legend_options.get('draggable',False))
    def capture_legend_position(self,event=None):
        legend=self.plot.ax.get_legend()
        if legend and self.legend_options.get('draggable') and isinstance(legend._loc,tuple):
            position=list(legend._loc)
            if self.legend_options.get('position')!=position:self.legend_options['position']=position;self.sync_workspace();self.committed.emit()
    def combos(self):return dict(group=self.group,spectrum=self.spectrum,peak=self.peak,grouping=self.grouping,weight=self.weight,source=self.source,x_mode=self.x_mode,field=self.field,metric=self.metric)
    def options(self):return dict({key:widget.currentData() for key,widget in self.combos().items()},weighted=self.weighted.isChecked(),degree=self.degree.currentIndex()+1,breaks=self.breaks.text(),range=self.fit_range.text(),plot_kind=self.plot_kind.currentIndex(),error_source=self.error_source.currentData(),plot_order=self.plot_order.currentData())
    def selected_records(self):
        if not self.filter_confirmed:return []
        ids=self.selector.selected_ids()
        return [r for r in self.records if r['record_id'] in ids]
    def editor_controls(self,*args):
        pooled=self.stat_mode.currentData()=='pooled';self.custom_x.setEnabled(pooled);self.result_x.setEnabled(pooled and self.custom_x.isChecked());self.result_unit.setEnabled(pooled and self.custom_x.isChecked());self.weight.setEnabled(self.weighted.isChecked() and not self.tracks_only)
        ready=self.selection_ready();self.add_group_button.setEnabled(ready);self.append_group_button.setEnabled(ready and bool(self.statistical_groups));self.stats_button.setEnabled(ready)
        target=next((g for g in self.statistical_groups if g['id']==self.editing_group_id),None)
        self.update_group_button.setEnabled(ready and target is not None and (not target.get('batches') or self.editing_batch_id is not None))
    def invalidate(self,*args):
        if self.loading:return
        self.editor_controls();self.fits=[];self.curves=[];self.trend_table.setRowCount(0)
        self.save_button.setEnabled(bool(self.statistical_groups));self.refresh_summary()
        self.undo_button.setEnabled(bool(self.undo_stack));self.redo_button.setEnabled(bool(self.redo_stack));self.refresh_plot_controls();self.refresh_detail()
        self._plot_dirty=True
        if self.plot_is_active() and (self.statistical_groups or self.stats):self.plot_summary(reveal=False)
        elif self.plot_is_active():self.plot.toolbar.update();self.plot.ax.clear();self.plot.message('先确认筛选，再建立统计组','同一压力点可有多组统计结果','每个统计组独立保留选择范围和方法');self.plot.canvas.draw_idle()
        self.report.setText(f'已有 {len(self.statistical_groups)} 个统计组。勾选仅改变待选数据，添加 / 追加后才进行统计。')
    def compute_stats(self):
        self.require_confirmed_selection();self.intensity_rule();self.update_input_table();self.stats=statistics(self.selected_records(),self.weight.currentData() if self.weighted.isChecked() else None,self.grouping.currentData());self.show_statistics(self.stats)
        self.save_button.setEnabled(bool(self.stats or self.statistical_groups));self.report.setText('快速统计完成；如需积累多组结果，请使用“添加为新的统计组”。')
        if self.source.findData('statistics')>=0:self.source.blockSignals(True);self.source.setCurrentIndex(self.source.findData('statistics'));self.source.blockSignals(False)
    def show_statistics(self,rows):fill_table(self.stat_table,[[r.get('display_label',r['label']),FIELDS[r['field']],r['count'],r['skipped'],r['mean'],r['std'],r.get('median'),r['minimum'],r['maximum'],r['effective_n']] for r in rows])
    def build_group(self,identifier=None):
        self.require_confirmed_selection();self.intensity_rule()
        name=self.group_name.text().strip()
        allowed={identifier}
        if identifier is not None and identifier==self.editing_batch_id:allowed.add(self.editing_group_id)
        if any(group['name']==name and group['id'] not in allowed for group in self.statistical_groups):raise ValueError('统计组名称已存在，请使用不同名称或载入后更新该组。')
        value=float(self.result_x.text()) if self.stat_mode.currentData()=='pooled' and self.custom_x.isChecked() else None
        result=make_statistical_group(self.selected_records(),name,'pooled',self.weight.currentData() if self.weighted.isChecked() else None,value,self.result_unit.text(),self.merge_peaks.isChecked(),identifier)
        result['selection_filter']=copy.deepcopy(self.applied_filter);return result
    def add_statistical_group(self):
        group=self.build_group();self.checkpoint_groups();self.statistical_groups.append(group);self.editing_group_id=None;self.update_group_button.setEnabled(False)
        import re
        match=re.fullmatch(r'统计组\s*(\d+)',group['name']);number=int(match[1])+1 if match else len(self.statistical_groups)+1
        while any(g['name']=='统计组 '+str(number) for g in self.statistical_groups):number+=1
        self.group_mutated('添加统计组',group);self.groups_table.selectRow(len(self.statistical_groups)-1);self.group_name.setText('统计组 '+str(number))
    def update_statistical_group(self):
        if not self.editing_group_id:raise ValueError('请先载入要编辑的统计组或明细批次。')
        index=next(i for i,g in enumerate(self.statistical_groups) if g['id']==self.editing_group_id);before=copy.deepcopy(self.statistical_groups[index])
        if before.get('batches'):
            if not self.editing_batch_id:raise ValueError('请先选中明细行，再载入该批次的输入。')
            batch=self.build_group(self.editing_batch_id);batch['name']=before['name']
            batches=[batch if b['id']==self.editing_batch_id else b for b in before['batches']]
            group=copy.deepcopy(batches[0])
            for other in batches[1:]:group=append_statistical_batch(group,other)
            group['id']=before['id'];group['name']=before['name'];group['enabled']=before.get('enabled',True)
            for row in group['statistics']:row.update(group=group['name'],statistical_group_id=group['id'])
            group['summary_rows']=summary_rows(group['statistics'])
        else:group=self.build_group(self.editing_group_id)
        if before.get('result_order'):
            ranks={identifier:i for i,identifier in enumerate(before['result_order'])};group['statistics'].sort(key=lambda row:ranks.get(row['label'],len(ranks)))
            group['result_order']=before['result_order'];group['summary_rows']=summary_rows(group['statistics'])
        self.checkpoint_groups();self.statistical_groups[index]=group;self.group_mutated('更新统计组',group,before=before)
    def selected_group(self):
        index=self.groups_table.currentRow()
        if not 0<=index<len(self.statistical_groups):raise ValueError('请在统计组列表中选择一组。')
        return self.statistical_groups[index]
    def restore_statistical_group(self):
        target=self.selected_group();group=target
        if target.get('batches'):
            row=self.detail_table.currentRow()
            if not 0<=row<len(self._detail_rows):raise ValueError('此组包含多次统计；请在右侧明细中选中要编辑的结果点。')
            result_id=self._detail_rows[row]['result_id'];group=next((b for b in target['batches'] if any(r['result_id']==result_id for r in b['summary_rows'])),None)
            if group is None:raise ValueError('此结果无可用的原始批次，请删除该点并重新追加。')
        self.group.setCurrentIndex(0);self.spectrum.setCurrentIndex(0);self.peak.setCurrentIndex(0);self.intensity_enabled.setChecked(False)
        self.selector.mode.setCurrentIndex(0);self.selector.exclude.clear();self.confirm_filters();self.selector.set_checked([r['record_id'] for r in group['input_records']])
        self.group_name.setText(target['name']);self.stat_mode.setCurrentIndex(self.stat_mode.findData('pooled'));self.weighted.setChecked(group['weight'] is not None)
        if group['weight']:self.weight.setCurrentIndex(self.weight.findData(group['weight']))
        self.custom_x.setChecked(group.get('manual_x') is not None);self.result_x.setText('' if group.get('manual_x') is None else str(group['manual_x']));self.result_unit.setText(group.get('unit',''));self.merge_peaks.setChecked(group.get('merge_peaks',False))
        self.editing_group_id=target['id'];self.editing_batch_id=group['id'] if target.get('batches') else None;self.editor_controls()
        found=len(self.selector.selected_ids());self.report.setText(f'已载入 {target["name"]}：找到 {found}/{len(group["input_records"])} 条输入，可修改选择 / 权重后更新。旧快照仍保留。')
    def remove_statistical_group(self):
        indices=self.selected_group_indices() or [self.statistical_groups.index(self.selected_group())]
        self.checkpoint_groups();removed=[self.statistical_groups[i] for i in indices];self.statistical_groups=[group for i,group in enumerate(self.statistical_groups) if i not in indices]
        self.editing_group_id=None;self.update_group_button.setEnabled(False);self.group_mutated('删除统计组',removed)
    def group_mutated(self,action,group,**details):
        self.project.record(action,group=copy.deepcopy(group),context=self.context,**details);self.refresh_groups();self.source.blockSignals(True);self.source.setCurrentIndex(self.source.findData('custom' if self.statistical_groups else 'raw'));self.source.blockSignals(False)
        self.update_input_table();self.invalidate();self.sync_workspace();self.committed.emit()
    def refresh_groups(self):
        selected=self.statistical_groups[self.groups_table.currentRow()]['id'] if 0<=self.groups_table.currentRow()<len(self.statistical_groups) else None
        self.groups_table.blockSignals(True);fill_table(self.groups_table,[[None,g['name'],len(g['input_records']),len(g['summary_rows']),'多批次 / '+str(len(g['batches'])) if g.get('batches') else '等权' if g['weight'] is None else FIELDS[g['weight']]] for g in self.statistical_groups])
        for index,group in enumerate(self.statistical_groups):
            item=self.groups_table.item(index,0);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(QC.Qt.Checked if group.get('enabled',True) else QC.Qt.Unchecked)
        self.groups_table.blockSignals(False)
        index=next((i for i,g in enumerate(self.statistical_groups) if g['id']==selected),None)
        if index is not None:self.groups_table.selectRow(index);self.target_group_selected()
    def group_visibility_changed(self,item):
        if item.column()!=0 or self.loading:return
        self.statistical_groups[item.row()]['enabled']=item.checkState()==QC.Qt.Checked;self.invalidate();self.sync_workspace();self.committed.emit()
    def all_summary_rows(self):return [row for group in self.statistical_groups if group.get('enabled',True) for row in group['summary_rows']]
    def selected_summary_rows(self):return [row for row in self.all_summary_rows() if self.point_visibility.get(row['result_id'],True)]
    def refresh_summary(self):
        rows=self.all_summary_rows();keys=list(dict.fromkeys(key for row in rows for key in row if key not in ('result_id','statistical_group_id')))
        self._summary_keys=keys;self._summary_rows=rows
        self.summary_table.blockSignals(True);self.summary_table.setColumnCount(len(keys)+1);self.summary_table.setHorizontalHeaderLabels(['用']+keys);fill_table(self.summary_table,[[None]+[row.get(key) for key in keys] for row in rows])
        for index,row in enumerate(rows):
            item=self.summary_table.item(index,0);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(QC.Qt.Checked if self.point_visibility.get(row['result_id'],True) else QC.Qt.Unchecked)
        for index,key in enumerate(keys,1):self.summary_table.setColumnHidden(index,self.summary_columns is not None and key not in self.summary_columns)
        self.summary_table.blockSignals(False)
    def point_visibility_changed(self,item):
        if item.column()!=0 or self.loading:return
        self.point_visibility[self._summary_rows[item.row()]['result_id']]=item.checkState()==QC.Qt.Checked;self.fits=[];self.curves=[];self.trend_table.setRowCount(0);self._plot_dirty=True
        if self.plot_is_active():self.plot_summary(reveal=False)
        self.sync_workspace();self.committed.emit()
    def custom_statistics(self):return [row for group in self.statistical_groups if group.get('enabled',True) for row in group['statistics'] if self.point_visibility.get(row['label'],True)]
    def plot_summary(self,reveal=True):
        if reveal and not self.plot_is_active():
            self._plot_dirty=True;was_plot=self.tables.currentWidget() is self.plot_view;self.show_plot()
            if was_plot and self._plot_dirty:self.plot_summary(reveal=False)
            return
        self._plot_dirty=False;self.refresh_plot_controls();data=self.trend_input();raw=self.source.currentData()=='raw'
        self.plot_points(data,raw=raw);self.draw_trends()
        if self.source.currentData()=='custom':self.show_statistics(self.custom_statistics())
        if raw:self.update_input_table()
        self.save_button.setEnabled(bool(self.statistical_groups or self.stats or self.fits))
        self.report.setText(f'绘制 {len(data)} 个结果点。同一统计组 / 峰使用统一符号，可按 X 连线；不同结果点不自动平均。')
    def plot_points(self,data,raw=False):
        data=self.plot_records(data);self._last_plot_data=data;self._last_raw=raw
        self.capture_legend_position();ax=self.plot.ax;self.plot.toolbar.update();ax.clear();ax.set_axis_on();field=self.field.currentData();metric=self.metric.currentData();x_mode=self.x_mode.currentData();self.has_plot=False
        units={r.get('unit','') for r in data if finite(r.get('x')) and finite(r.get(field))}
        if x_mode=='condition' and len(units)>1:
            self.plot.message('所选结果的 X 单位不一致','请统一单位、分开绘制，或选择序号','各统计组的结果仍然保留');self.plot.canvas.draw_idle();return
        kind=self.plot_kind.currentIndex();self._plotted_errors=[]
        for key in self.plot_series_keys():
            rows=[r for r in data if (r['group'],r['peak'])==key];points=[(r.get('sequence') if x_mode=='sequence' else r.get('x'),r.get(field),self.error_value(r)) for r in rows]
            points=[p for p in points if finite(p[0]) and finite(p[1])]
            if not points:continue
            if kind in (1,3,4) and self.plot_order.currentData()=='x':points.sort(key=lambda p:p[0])
            x=[p[0] for p in points];y=[p[1] for p in points];style=self.series_style(key);marker=style['marker'];label=' / '.join(key)
            if kind in (2,4):
                errors=[p[2] if finite(p[2]) and p[2]>=0 else np.nan for p in points];self._plotted_errors.extend(errors)
                ax.errorbar(x,y,yerr=errors,fmt=marker or ('-' if kind==4 else 'none'),linestyle=style['linestyle'] if kind==4 else 'none',color=style['color'],markersize=style['markersize'],linewidth=style['linewidth'],elinewidth=style['elinewidth'],capsize=style['capsize'],label=label)
            elif kind in (1,3):ax.plot(x,y,marker=marker if kind==1 else '',color=style['color'],markersize=style['markersize'],linewidth=style['linewidth'],linestyle=style['linestyle'],label=label)
            else:ax.scatter(x,y,marker=marker or 'o',color=style['color'],s=style['markersize']**2,label=label)
            self.has_plot=True
        units={r.get('unit','') for r in data if r.get('unit')}
        ax.set(xlabel='序号' if x_mode=='sequence' else self.x_label+(' ('+next(iter(units))+')' if len(units)==1 else ''),ylabel=PLOT_FIELDS[field]+(' · 原始值' if raw else ' · '+METRICS[metric]))
        if ax.get_legend_handles_labels()[0] and self.legend_options.get('visible',True):
            position=self.legend_options.get('position');ax.legend(fontsize=self.legend_options.get('fontsize',8),loc=tuple(position) if position else 'best');self.enable_legend_drag()
        ax.tick_params(direction='in',top=True,right=True);self.plot.canvas.draw_idle()
    def plot_records(self,data):
        data=copy.deepcopy(data)
        for row in data:
            for suffix in ('','_std','_mean','_sem'):
                value=row.get('fwhm'+suffix);divisor=1 if suffix=='' and self.metric.currentData()=='count' and self.source.currentData()!='raw' else 2
                row['hwhm'+suffix]=float(value)/divisor if finite(value) else None
            row['hwhm_effective_n']=row.get('fwhm_effective_n')
        return data
    def error_value(self,row):
        if self.plot_kind.currentIndex() not in (2,4):return None
        mode=self.error_source.currentData();field=self.field.currentData()
        if mode in ('fwhm','hwhm') and field=='center':
            value=row.get('fwhm_mean',row.get('fwhm'));return float(value)/(2 if mode=='hwhm' else 1) if finite(value) else None
        if mode in ('std','sem'):return row.get(field+'_'+mode)
        return None
    def draw_trends(self):
        ax=self.plot.ax
        for key in dict.fromkeys((r['group'],r['peak']) for r in self.curves):
            style=self.series_style(key)
            for segment in sorted({r['segment'] for r in self.curves if (r['group'],r['peak'])==key}):
                curve=[r for r in self.curves if (r['group'],r['peak'])==key and r['segment']==segment];ax.plot([r['x'] for r in curve],[r['y'] for r in curve],color=style['color'],lw=style['linewidth'],ls=style['linestyle'])
        self.plot.canvas.draw_idle()
    def choose_summary_columns(self):
        if not self._summary_keys:raise ValueError('请先建立统计组。')
        dialog=AdaptiveDialog(self);dialog.setWindowTitle('汇总表展示 / 导出列');layout=QW.QVBoxLayout(dialog);choices=[]
        for key in self._summary_keys:
            check=QW.QCheckBox(key);check.setChecked(self.summary_columns is None or key in self.summary_columns);layout.addWidget(check);choices.append(check)
        buttons=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec_()==QW.QDialog.Accepted:
            columns=[check.text() for check in choices if check.isChecked()]
            if not columns:raise ValueError('请至少保留一个汇总输出列。')
            self.summary_columns=columns;self.refresh_summary();self.sync_workspace();self.committed.emit()
    def results_to_project(self,name=None):
        if not self.selected_summary_rows():raise ValueError('请先建立统计组，并勾选要转入新项目的结果点。')
        if name is None:
            name,ok=QW.QInputDialog.getText(self,'统计结果创建数据项目','新数据项目名称',text='统计结果_'+datetime.now().strftime('%Y%m%d_%H%M%S'))
            if not ok:return
        from .peak_database import create_statistics_project
        item=create_statistics_project(self.project,self.statistical_groups,self.point_visibility,name,x_label=self.x_label);self.sync_workspace();self.committed.emit();self.report.setText('已创建数据项目“'+item['name']+'”。在峰参数处理中可继续选择、再次统计、绘图和导出。');return item
    def trend_input(self):
        if self.source.currentData()=='custom':return self.plot_records(result_records(self.statistical_groups,self.metric.currentData(),self.point_visibility))
        self.require_confirmed_selection()
        if self.source.currentData()=='statistics':
            if not self.stats:self.compute_stats()
            rows=copy.deepcopy(self.stats)
            for row in rows:row['mean']=row.get(self.metric.currentData())
            data=statistics_records(rows)
            for item in data:
                for row in rows:
                    if row['label']==item['project']:item[row['field']+'_std']=row.get('std')
                    if row['label']==item['project']:
                        item[row['field']+'_mean']=row.get('mean');item[row['field']+'_sem']=row['std']/row['effective_n']**.5 if finite(row.get('std')) and row.get('effective_n',0)>0 else None
            return self.plot_records(data)
        return self.plot_records(self.selected_records())
    def compute_trend(self):
        cuts=[float(v) for v in self.breaks.text().replace('，',',').split(',') if v.strip()];bounds=[float(v) for v in self.fit_range.text().replace('，',',').split(',') if v.strip()]
        if bounds and len(bounds)!=2:raise ValueError('拟合范围填写 xmin, xmax。')
        data=self.trend_input();self.show_plot();field=self.field.currentData()
        if self.x_mode.currentData()=='condition' and len({r.get('unit','') for r in data if finite(r.get('x')) and finite(r.get(field))})>1:raise ValueError('所选数据 X 单位不同，请统一单位或使用序号。')
        self.fits,self.curves,messages=trend(data,field,self.degree.currentIndex()+1,cuts,self.x_mode.currentData(),*(bounds or [None,None]))
        self.fill_trend_table()
        self.plot_points(data,raw=self.source.currentData()=='raw');ax=self.plot.ax;self.draw_trends()
        for cut in cuts:ax.axvline(cut,color='#9AA1AA',ls='--',lw=.8)
        self.plot.canvas.draw_idle();self.tables.setCurrentWidget(self.trend_table);self.save_button.setEnabled(bool(self.stats or self.fits or self.statistical_groups));self.report.setText(f'完成 {len(self.fits)} 段拟合。系数 y = a0 + a1·x + a2·x² + a3·x³。'+'；'.join(messages))
        self.sync_workspace();self.committed.emit()
    def fill_trend_table(self):
        fill_table(self.trend_table,[[r['group']+' / '+r['peak'],r['segment'],r['xmin'],r['xmax'],r['count']]+r['coefficients']+[None]*(4-len(r['coefficients']))+[r['rmse'],r['r2']] for r in self.fits])
    def sync_workspace(self):
        self.project.settings.setdefault('statistical_group_workspaces',{})[self.context]=copy.deepcopy(dict(groups=self.statistical_groups,point_visibility=self.point_visibility,summary_columns=self.summary_columns,selection=self.selector.options(),confirmed_filter=self.applied_filter or self._saved_filter,intensity_filter=self._valid_intensity,undo=self.undo_stack,redo=self.redo_stack,series_styles=self.series_styles,legend=self.legend_options,plot_options=self.options(),quick_statistics=self.stats,trends=self.fits,curves=self.curves))
    def snapshot(self):
        if not self.stats and not self.fits and not self.statistical_groups:raise ValueError('请先建立统计组、计算预览或拟合趋势。')
        records=self.selected_records()
        if self.statistical_groups:records=list({r['record_id']:r for group in self.statistical_groups for r in group['input_records']}.values())
        return json_ready(dict(id=uid(),kind='result_analysis',created=now(),context=self.context,settings=self.options(),input_records=records,statistics=self.custom_statistics() if self.statistical_groups else self.stats,quick_statistics=self.stats,
                               statistical_groups=self.statistical_groups,summary_rows=self.selected_summary_rows(),summary_columns=self.summary_columns,point_visibility=self.point_visibility,trends=self.fits,curves=self.curves))
    def save(self):
        result=self.snapshot();self.project.analyses.append(result);self.project.settings.setdefault('result_analysis_options',{})[self.context]=self.options();self.sync_workspace()
        self.project.record('保存统计与趋势',analysis_id=result['id'],context=self.context,settings=self.options());self.committed.emit();self.report.setText('分析及统计组工作区已保存到项目内存；回主窗口 Ctrl+S 写入 .spectra。')
    def export_tables(self):
        result=self.snapshot();path=QW.QFileDialog.getExistingDirectory(self,'选择导出父目录')
        if not path:return
        folder=Path(path)/('统计趋势_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uid()[:4]);folder.mkdir();export_analysis(result,folder);self.report.setText('已导出到：'+str(folder))
    def export_figure(self):
        if not self.has_plot:raise ValueError('请先绘制统计结果或拟合趋势。')
        from .figure_export import FigureExportDialog
        FigureExportDialog(self.plot,self).exec_()

    def done(self,result):
        self.sync_workspace()
        if self.linked_peak:
            try:self.linked_peak.intensity_filter_changed.disconnect(self.receive_intensity_filter)
            except (TypeError,RuntimeError):pass
        super().done(result)


def export_analysis(result,folder,prefix=''):
    folder=Path(folder);pd.DataFrame(result['input_records']).to_csv(folder/(prefix+'输入峰记录.csv'),index=False,encoding='utf-8-sig')
    if result['statistics']:pd.DataFrame(result['statistics']).to_csv(folder/(prefix+'描述统计.csv'),index=False,encoding='utf-8-sig')
    if result.get('summary_rows'):
        frame=pd.DataFrame(result['summary_rows']).drop(columns=['result_id','statistical_group_id'],errors='ignore')
        if result.get('summary_columns') is not None:frame=frame.reindex(columns=result['summary_columns'])
        frame.to_csv(folder/(prefix+'统计组汇总.csv'),index=False,encoding='utf-8-sig')
    if result.get('statistical_groups'):(folder/(prefix+'统计组定义与输入快照.json')).write_text(json.dumps(result['statistical_groups'],ensure_ascii=False,indent=2),encoding='utf-8')
    if result['trends']:
        rows=[];points=[]
        for fit in result['trends']:
            row={key:value for key,value in fit.items() if key not in ('x','y','fitted','residual','sources','coefficients')};row.update({'a'+str(i):value for i,value in enumerate(fit['coefficients'])});rows.append(row)
            points.extend(dict(group=fit['group'],peak=fit['peak'],segment=fit['segment'],x=x,y=y,fitted=f,residual=e) for x,y,f,e in zip(fit['x'],fit['y'],fit['fitted'],fit['residual']))
        pd.DataFrame(rows).to_csv(folder/(prefix+'分段拟合系数.csv'),index=False,encoding='utf-8-sig');pd.DataFrame(points).to_csv(folder/(prefix+'拟合值与残差.csv'),index=False,encoding='utf-8-sig');pd.DataFrame(result['curves']).to_csv(folder/(prefix+'分段趋势曲线.csv'),index=False,encoding='utf-8-sig')
