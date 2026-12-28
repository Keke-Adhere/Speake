from __future__ import annotations
import copy
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .ui_layout import AdaptiveDialog, scrollable, plot_scroll,protect_vertical_layout
from PyQt5 import QtCore as QC,QtWidgets as QW
from .dioptas_data import (scan_dioptas,master_table,write_summaries,output_plan,
                          FOLDER_FILTER_MODES,normalize_folder_filter,discover_fit_folders,_target_name,
                          normalize_intensity_filter,filtered_subproject,intensity_filter_stats)
from .widgets import button,note,table,fill_table,PlotWidget,spin,help_button
from .peak_database import ensure_database,store_active,activate,active_projects,database_records,prepare_collection
from .peak_project_view import PeakProjectView
from .dataio import natural_key
from .mapping_editor import MappingEditor, MAPPING_FILES

DEFAULT_ROOT=r'F:\NanoMax data\MaxIV all data in whole'

class ScanWorker(QC.QThread):
    progress=QC.pyqtSignal(int,int,str)
    done=QC.pyqtSignal(object,str)
    def __init__(self,root,target,previous,folder_filter=None,preview_only=False):
        super().__init__();self.root=root;self.target=target;self.previous=previous;self.folder_filter=folder_filter;self.preview_only=preview_only
    def run(self):
        try:
            progress=lambda i,n,name:self.progress.emit(i,n,name)
            if self.preview_only:result=discover_fit_folders(self.root,self.target,self.folder_filter,progress,self.isInterruptionRequested)
            else:result=scan_dioptas(self.root,self.target,self.previous,progress,self.isInterruptionRequested,folder_filter=self.folder_filter)
            self.done.emit(result,'')
        except Exception as e:self.done.emit(None,str(e))

class DioptasDialog(AdaptiveDialog):
    def __init__(self,project,parent=None):
        super().__init__(parent);self.project=project;self.changed=prepare_collection(project);self.state=copy.deepcopy(project.dioptas);self.collection_only=True;self.worker=None;self.scanning=False;self.loading=False
        self.setWindowTitle('峰参数处理 · 数据收集 / 数据池');self.resize(1230,900);self.setMinimumSize(1000,760)
        outer=QW.QVBoxLayout(self);outer.setContentsMargins(8,8,8,8)
        header=QW.QHBoxLayout();header.addWidget(QW.QLabel('峰参数数据项目'));header.addStretch();self.context_help=help_button(self,'峰参数数据结构与常用操作','<h2>峰参数数据结构</h2><p><b>母项目 → 子项目（对应 X）→ 拟合文件夹 → 图片 / 数据记录。</b>母项目默认使用导入母文件夹的名称。子项目默认折叠，右侧显示记录数；展开后查看峰位、FWHM、峰强等。</p><h3>选择与整理</h3><p>Ctrl / Shift 可多选。树中按 Delete 仅移除软件内条目，磁盘原始文件不改写；右键“撤销上次编辑”可恢复。Delete 只在该树获得焦点时生效。右键还可重命名、新建数据项目、从其他项目复制数据；同名子项目 X 不同会分开，单位不同时须先统一。</p><p>勾选“混合平铺显示”切换为表格；表中保留子项目标识与 X。此页保留完整数据，筛选、统计与绘图在分析入口中完成；统计按钮优先使用树中选中条目，没有选中时使用当前项目。</p><h3>输入格式</h3><p>Dioptas、拉曼、其他目前共用 CSV 格式：首列名称，后续为 Peak1 / 峰位1、FWHM1 / 峰宽1、Intensity1 / 峰强1 等数值列。X 是独立对应表，可以是压力、温度或序号。缺失值留空，FWHM 是全宽；HWHM 为其一半，不是峰位误差。</p><h3>统计与保存</h3><p>在统计窗口选择记录、建立独立统计组，再选择要展示的结果。统计均值可创建为新的数据项目，再次统计时以这些汇总点为输入，不自动回到原始点。所有数据项目、来源与编辑历史保存在同一个 .spectra 内；回主窗口 Ctrl+S 写入磁盘。</p>');header.addWidget(self.context_help);outer.addLayout(header)
        self.splitter=QW.QSplitter();outer.addWidget(self.splitter,1)
        controls=QW.QWidget();left=QW.QVBoxLayout(controls);left.setContentsMargins(4,4,8,4)
        self.data_project_choice=QW.QComboBox();left.addWidget(QW.QLabel('当前数据项目（数据池 / 对应表）'));left.addWidget(self.data_project_choice)
        type_box=QW.QGroupBox('数据类型');type_layout=QW.QVBoxLayout(type_box);self.data_type=QW.QComboBox()
        for key,label in [('dioptas','Dioptas'),('raman','拉曼'),('other','其他')]:self.data_type.addItem(label,key)
        self.data_type.setCurrentIndex(max(0,self.data_type.findData(self.state.get('data_type','dioptas'))));type_layout.addWidget(self.data_type)
        type_layout.addWidget(note('三种类型目前共用同一汇总 CSV 读取方式：首列名称，其余为 Peak / 峰位、FWHM / 峰宽、Intensity / 峰强等列。'));left.addWidget(type_box)
        file_box=QW.QGroupBox('① 选择母文件夹');file_form=QW.QVBoxLayout(file_box)
        self.path=QW.QLineEdit(self.state.get('root',DEFAULT_ROOT));file_form.addWidget(QW.QLabel('母文件夹'));file_form.addWidget(self.path)
        self.choose_button=button('选择母文件夹…',self.choose_root);file_form.addWidget(self.choose_button);left.addWidget(file_box)
        filters=QW.QGroupBox('② 拟合结果文件夹筛选');fl=QW.QVBoxLayout(filters)
        draft=self.state.get('folder_filter_draft',self.state.get('folder_filter',{}));self.folder_mode=QW.QComboBox()
        if draft.get('mode')=='b0digit':draft=dict(draft,mode='regex',pattern='B0[0-9]')
        for key,label in FOLDER_FILTER_MODES:self.folder_mode.addItem(label,key)
        self.folder_mode.setCurrentIndex(max(0,self.folder_mode.findData(draft.get('mode','all'))));fl.addWidget(self.folder_mode)
        self.folder_pattern=QW.QLineEdit(draft.get('pattern',''));fl.addWidget(self.folder_pattern)
        self.folder_exclude=QW.QLineEdit(draft.get('exclude',''));self.folder_exclude.setPlaceholderText('排除通配符：例如 *-O');fl.addWidget(self.folder_exclude)
        self.folder_case=QW.QCheckBox('区分大小写');self.folder_case.setChecked(draft.get('case_sensitive',False));fl.addWidget(self.folder_case)
        self.folder_recursive=QW.QCheckBox('包括命中文件夹内更深层的结果');self.folder_recursive.setChecked(draft.get('recursive',False));fl.addWidget(self.folder_recursive)
        self.filter_hint=note('');fl.addWidget(self.filter_hint);left.addWidget(filters)
        csv_box=QW.QGroupBox('③ 匹配结果 CSV');csv_layout=QW.QVBoxLayout(csv_box)
        csv_layout.addWidget(note('每个拟合文件夹内的结果 CSV 文件名，可不写 .csv。'))
        self.filename=QW.QLineEdit(self.state.get('target','峰位峰宽汇总'));csv_layout.addWidget(self.filename);left.addWidget(csv_box)
        scan_box=QW.QGroupBox('④ 预览并收集数据');scan_layout=QW.QVBoxLayout(scan_box)
        self.folder_preview_button=button('预览文件夹筛选',self.preview_folders);scan_layout.addWidget(self.folder_preview_button)
        line=QW.QHBoxLayout();self.scan_button=button('扫描 / 更新',self.scan,True);self.cancel_button=button('取消扫描',self.cancel_scan);self.cancel_button.setEnabled(False)
        line.addWidget(self.scan_button);line.addWidget(self.cancel_button);scan_layout.addLayout(line);left.addWidget(scan_box)
        mapping_box=QW.QGroupBox('⑤ 子项目与实验条件对应表');ll=QW.QVBoxLayout(mapping_box)
        form=QW.QFormLayout();self.xlabel=QW.QLineEdit(self.state.get('x_label','压力'));self.unit=QW.QLineEdit(self.state.get('x_unit','GPa'));form.addRow('X 列名称',self.xlabel);form.addRow('X 单位',self.unit);ll.addLayout(form)
        self.only_valid=QW.QCheckBox('仅显示已有有效数据的子项目');self.only_valid.setChecked(True);self.only_valid.toggled.connect(self.filter_mapping);ll.addWidget(self.only_valid)
        self.mapping=table(['项目名称（键）','X 数值','有效行数']);self.mapping.setMinimumHeight(240);self.mapping.setMaximumHeight(320);self.mapping.setSelectionBehavior(QW.QAbstractItemView.SelectItems);ll.addWidget(self.mapping)
        self.edit_mapping_button=button('编辑对应表…',self.edit_mapping,True);ll.addWidget(self.edit_mapping_button)
        self.import_mapping_button=button('导入对应表…（CSV / Excel）',self.import_mapping);ll.addWidget(self.import_mapping_button)
        ll.addWidget(button('导出对应表 CSV…',self.export_mapping))
        self.mapping_note=note('双击 X 单元格修改后自动更新预览；也可批量编辑或导入。');ll.addWidget(self.mapping_note);left.addWidget(mapping_box)
        output=QW.QGroupBox('保存与导出');ol=QW.QVBoxLayout(output)
        self.save_project_button=button('保存到当前 project',self.save_complete_project,True);ol.addWidget(self.save_project_button)
        ol.addWidget(button('生成到原母文件夹及子项目',self.write_original));ol.addWidget(button('生成到其他目录…',self.write_elsewhere));left.addWidget(output)
        left.addWidget(note('保持各文件行序与峰列顺序，缺少的字段留空。母表使用项目名称与实验条件 X；不会自动求平均。'));left.addStretch()
        protect_vertical_layout(controls)
        self.controls_scroll=scrollable(controls,'dioptasControlsScroll');self.controls_scroll.setMinimumWidth(270);self.controls_scroll.setMaximumWidth(440);self.splitter.addWidget(self.controls_scroll)
        result_panel=QW.QWidget();rpl=QW.QVBoxLayout(result_panel);rpl.setContentsMargins(4,0,0,0)
        rpl.addWidget(note('本页收集并展示完整数据池；峰强、名称等分析条件在下方分析入口确认，不会改变数据池。'))
        self.tabs=QW.QTabWidget();rpl.addWidget(self.tabs,1)
        right=QW.QWidget();rl=QW.QVBoxLayout(right);self.flat_view=QW.QCheckBox('混合平铺显示当前项目的子项目数据');self.flat_view.setChecked(self.state.get('preview_flat',False));rl.addWidget(self.flat_view)
        self.preview_stack=QW.QStackedWidget();rl.addWidget(self.preview_stack,1);self.peak_view=PeakProjectView(project,self);self.preview_stack.addWidget(self.peak_view)
        flat=QW.QWidget();flat_layout=QW.QVBoxLayout(flat);self.preview_choice=QW.QComboBox();self.preview_choice.currentIndexChanged.connect(self.refresh_preview);flat_layout.addWidget(self.preview_choice)
        self.preview=table([]);flat_layout.addWidget(self.preview,1);self.preview_stack.addWidget(flat);self.preview_stack.setCurrentIndex(int(self.flat_view.isChecked()));self.tabs.addTab(right,'数据项目 / 汇总预览')
        # Retain the table-to-curve adapter for old project/API compatibility;
        # plotting is exposed only through the analysis workflow.
        self.plot=PlotWidget(self);self.plot.hide();self.plot_message=note('');self.plot_message.setParent(self);self.plot_message.hide()
        self.ycol=QW.QComboBox(self);self.kind=QW.QComboBox(self);self.kind.addItems(['散点图','折线图','误差棒图'])
        self.yerr=QW.QComboBox(self);self.xerr=QW.QComboBox(self);self.sort_x=QW.QCheckBox(self);self.ytitle=QW.QLineEdit(self)
        for control in (self.ycol,self.kind,self.yerr,self.xerr,self.sort_x,self.ytitle):control.hide()
        self.report=QW.QTextEdit();self.report.setReadOnly(True);self.tabs.addTab(self.report,'扫描记录')
        folder_page=QW.QWidget();fpl=QW.QVBoxLayout(folder_page);self.folder_preview_note=note('先预览名称规则，再扫描 CSV；预览不改变已汇总数据。');fpl.addWidget(self.folder_preview_note)
        self.folder_table=table(['子项目','拟合文件夹','筛选结果','原因','匹配 CSV 数']);fpl.addWidget(self.folder_table,1);self.folder_tab_index=self.tabs.addTab(folder_page,'文件夹筛选预览')
        self.analysis_button=button('所选条目 / 当前项目 → 峰筛选 / 统计 / 绘图…',self.result_analysis);rpl.addWidget(self.analysis_button)
        self.splitter.addWidget(result_panel);self.splitter.setStretchFactor(1,1);self.splitter.setSizes([330,880])
        self.status=note('尚未扫描。');outer.addWidget(self.status)
        self.scan_controls=(self.data_project_choice,self.peak_view,self.flat_view,self.data_type,self.path,self.filename,self.mapping,self.xlabel,self.unit,self.choose_button,self.folder_mode,self.folder_pattern,self.folder_exclude,self.folder_case,self.folder_recursive,self.folder_preview_button,self.edit_mapping_button,self.import_mapping_button)
        self.mapping.cellChanged.connect(self.mapping_cell_changed)
        self.xlabel.editingFinished.connect(self.mapping_cell_changed);self.unit.editingFinished.connect(self.mapping_cell_changed)
        self.folder_mode.currentIndexChanged.connect(self.folder_filter_changed)
        for field in (self.folder_pattern,self.folder_exclude,self.path,self.filename):field.textChanged.connect(self.folder_filter_changed)
        for field in (self.folder_case,self.folder_recursive):field.toggled.connect(self.folder_filter_changed)
        self.data_type.currentIndexChanged.connect(self.type_changed)
        self.data_project_choice.currentIndexChanged.connect(self.project_selected);self.peak_view.changed.connect(self.database_edited);self.flat_view.toggled.connect(self.flat_changed)
        self.refresh_project_choices()
        self.refresh_all()
        self.show_folder_preview(self.state.get('folder_preview',[]),'上次扫描的文件夹清单')
        self.folder_filter_changed()
        self.sync_state();self.persist_state()
        self.capture_saved_state()

    def capture_saved_state(self):
        self._saved_state={key:copy.deepcopy(getattr(self.project,key)) for key in ('dioptas','peak_projects','settings','analyses','audit','sources')}
        self._saved_signature=self.module_signature()
    def module_signature(self):
        return json.dumps({key:getattr(self.project,key) for key in ('dioptas','peak_projects','settings','analyses','audit')},ensure_ascii=False,sort_keys=True,default=lambda value:value.tolist() if isinstance(value,np.ndarray) else str(value))
    def save_complete_project(self):
        self.save_to_project();parent=self.parentWidget()
        if parent is not None and hasattr(parent,'save') and hasattr(parent,'path'):
            if not parent.save():return False
            self.changed=False
        else:
            path,_=QW.QFileDialog.getSaveFileName(self,'保存完整项目','未命名项目.spectra','谱析项目 (*.spectra)')
            if not path:return False
            self.project.save(Path(path).with_suffix('.spectra'));self.changed=False
        self.capture_saved_state();self.status.setText('完整项目已保存，包含数据池、对应表及统计分析工作区。');return True

    def persist_state(self):
        item=store_active(self.project,self.state)
        if item:self.state=copy.deepcopy(item['state'])
    def refresh_project_choices(self):
        self.data_project_choice.blockSignals(True);self.data_project_choice.clear()
        for item in active_projects(self.project):self.data_project_choice.addItem(item['name'],item['id'])
        index=self.data_project_choice.findData(self.state.get('data_project_id'));self.data_project_choice.setCurrentIndex(index);self.data_project_choice.blockSignals(False)
    def project_selected(self,*args):
        identifier=self.data_project_choice.currentData()
        if self.loading or self.scanning or not identifier or identifier==self.state.get('data_project_id'):return
        try:
            self.sync_state();self.persist_state();activate(self.project,identifier);self.reload_database();self.changed=True
        except ValueError as error:
            self.status.setText(str(error)+' 请先修正当前项目设置。');self.refresh_project_choices()
    def reload_database(self):
        prepare_collection(self.project)
        self.state=copy.deepcopy(self.project.dioptas);self.loading=True
        controls=(self.path,self.filename,self.data_type,self.xlabel,self.unit,self.folder_mode,self.folder_pattern,self.folder_exclude,self.folder_case,self.folder_recursive,self.flat_view)
        for control in controls:control.blockSignals(True)
        self.path.setText(self.state.get('root',DEFAULT_ROOT));self.filename.setText(self.state.get('target','峰位峰宽汇总'));self.data_type.setCurrentIndex(max(0,self.data_type.findData(self.state.get('data_type','dioptas'))))
        self.xlabel.setText(self.state.get('x_label','压力'));self.unit.setText(self.state.get('x_unit','GPa'))
        draft=self.state.get('folder_filter_draft',self.state.get('folder_filter',{}))
        if draft.get('mode')=='b0digit':draft=dict(draft,mode='regex',pattern='B0[0-9]')
        self.folder_mode.setCurrentIndex(max(0,self.folder_mode.findData(draft.get('mode','all'))));self.folder_pattern.setText(draft.get('pattern',''));self.folder_exclude.setText(draft.get('exclude',''));self.folder_case.setChecked(draft.get('case_sensitive',False));self.folder_recursive.setChecked(draft.get('recursive',False))
        self.flat_view.setChecked(self.state.get('preview_flat',False));self.preview_stack.setCurrentIndex(int(self.flat_view.isChecked()))
        for control in controls:control.blockSignals(False)
        self.loading=False;self.refresh_project_choices();self.refresh_all();self.folder_filter_changed()
        try:self.render_plot()
        except ValueError:
            self.plot.toolbar.update();self.plot.ax.clear();self.plot.ax.text(.5,.5,'请先扫描新范围后更新图形。',ha='center',transform=self.plot.ax.transAxes);self.plot.canvas.draw_idle()
    def database_edited(self):
        self.changed=True;self.reload_database()
    def flat_changed(self,checked):
        self.preview_stack.setCurrentIndex(int(checked))
        if not self.loading:self.state['preview_flat']=checked;self.persist_state();self.changed=True
    def type_changed(self,*args):
        self.state['data_type']=self.data_type.currentData();self.persist_state();self.changed=True
        self.project.record('设置峰参数数据类型',data_type=self.state['data_type'])
    def result_analysis(self):
        from .analysis_dialog import ResultAnalysisDialog
        from .result_analysis import dioptas_records
        self.ensure_current_scan();self.sync_state();self.persist_state()
        refs=self.peak_view.selected_refs() or [dict(dataset=self.state.get('data_project_id'))]
        dialog=ResultAnalysisDialog(database_records(self.project,refs,unfiltered=True),self.project,'峰参数拟合结果',self.xlabel.text(),self)
        dialog.committed.connect(self.analysis_saved);dialog.exec_()
    def analysis_saved(self):
        self.changed=True
        if self.project.dioptas.get('data_project_id')!=self.state.get('data_project_id'):self.reload_database()
        else:self.peak_view.refresh()
        self.status.setText('统计工作区 / 数据项目已写入项目内存；回主窗口 Ctrl+S 保存完整项目。')
    def folder_rule(self,validate=True):
        rule=dict(mode=self.folder_mode.currentData(),pattern=self.folder_pattern.text(),exclude=self.folder_exclude.text(),case_sensitive=self.folder_case.isChecked(),recursive=self.folder_recursive.isChecked())
        return normalize_folder_filter(rule) if validate else rule
    def request_differs(self):
        if self.state.get('kind') in ('manual','statistics') and not self.path.text().strip():return False
        if not (self.state.get('subprojects') or self.state.get('scanned_at')):return False
        return (str(Path(self.path.text()).resolve()).casefold()!=str(Path(self.state.get('root','')).resolve()).casefold()
                or _target_name(self.filename.text()).casefold()!=_target_name(self.state.get('target','峰位峰宽汇总')).casefold()
                or self.folder_rule()!=normalize_folder_filter(self.state.get('folder_filter')))
    def folder_filter_changed(self,*args):
        mode=self.folder_mode.currentData()
        self.folder_pattern.setEnabled(not self.scanning and mode in ('prefix','suffix','glob','regex'))
        hints={'all':'全部名称；可用排除通配符剔除某类。','digits':'仅 001、123 等纯数字名称；B01 和 001-O 不匹配。',
               'b0digit':'仅 B00～B09；B01-O、B010 不匹配。','ends_digit':'例如 001、B01、B2-001；B01-O 不匹配。',
               'prefix':'输入开头，例如 B0（会包括 B01-O，可另填排除规则）。','suffix':'输入后缀，例如 -O。',
               'glob':'例如 B0[0-9]、B*、*-O；* 表示任意字符，? 表示一个字符。',
               'regex':'完整名称匹配，例如 B[0-9]{2} 或 (?:[0-9]+|B0[0-9])。'}
        self.folder_pattern.setPlaceholderText(hints[mode])
        try:
            rule=self.folder_rule();pending=self.request_differs()
            extra='规则已改变；预览与汇总仍是旧快照，必须重新扫描后才能绘图或导出。' if pending else '先预览名称，再扫描有效 CSV。'
            if rule['mode']!='all' or rule['exclude'] or not rule['recursive']:extra+=' 筛选时不复用来源范围不明的旧子项目汇总。'
        except ValueError as e:extra=str(e)
        self.filter_hint.setText(hints[mode]+' '+extra)
    def ensure_current_scan(self):
        if self.scanning:raise ValueError('请等待扫描完成后再绘图或导出。')
        if self.request_differs():raise ValueError('文件夹规则、母目录或 CSV 名称已改变。请点击“扫描 / 更新数据”，避免使用旧范围结果。')
    def show_folder_preview(self,entries,title):
        fill_table(self.folder_table,[[e['project'],e['folder'],'纳入' if e['included'] else '排除',e['reason'],len(e['files']) if e['included'] else '未读取'] for e in entries])
        included=sum(e['included'] for e in entries);files=sum(len(e['files']) for e in entries)
        self.folder_preview_note.setText(f'{title}：纳入 {included} 个，排除 {len(entries)-included} 个；命中 {files} 个 CSV（有效性由正式扫描检查）。排除目录的内容不会读取。')

    def choose_root(self):
        path=QW.QFileDialog.getExistingDirectory(self,'选择峰参数数据母文件夹',self.path.text())
        if path:self.path.setText(path)
    def collect_mapping(self):
        mapping=copy.deepcopy(self.state.get('mapping',{}))
        for i in range(self.mapping.rowCount()):
            key=self.mapping.item(i,0).text();cell=self.mapping.item(i,1);text=cell.text().strip() if cell else ''
            try:value=float(text) if text else None
            except ValueError:raise ValueError(f'第 {i+1} 行项目 {key} 的 X“{text}”不是有效数值。')
            if value is not None and not np.isfinite(value):raise ValueError(f'{key} 的 X 必须为有限数。')
            mapping[key]=value
        return mapping
    def sync_state(self):
        self.state['data_type']=self.data_type.currentData()
        self.state['intensity_filter']=normalize_intensity_filter({'enabled':False})
        self.state['folder_filter_draft']=self.folder_rule(validate=False)
        self.state['preview_flat']=self.flat_view.isChecked()
        self.state['mapping']=self.collect_mapping();self.state['x_label']=self.xlabel.text().strip() or 'X';self.state['x_unit']=self.unit.text().strip()
        self.state['plot']=dict(y=self.ycol.currentText(),kind=self.kind.currentIndex(),yerr=self.yerr.currentText(),xerr=self.xerr.currentText(),sort_x=self.sort_x.isChecked(),ylabel=self.ytitle.text())
    def save_to_project(self):
        self.sync_state();self.persist_state();self.project.record('保存峰参数模块',mapping=self.state['mapping'],x_label=self.state['x_label'],x_unit=self.state['x_unit'],plot=self.state['plot'],folder_filter=self.state.get('folder_filter'),folder_filter_draft=self.state['folder_filter_draft'],intensity_filter=self.state['intensity_filter']);self.changed=True
        self.status.setText('已写入当前项目内存。关闭模块后 Ctrl+S 保存完整 project 文件。')
    def apply_mapping(self):
        before=copy.deepcopy(self.state.get('mapping',{}))
        self.sync_state();self.persist_state();self.changed=True
        if before!=self.state['mapping']:self.project.record('修改 Dioptas 对应表',before=before,mapping=copy.deepcopy(self.state['mapping']))
        self.refresh_preview()
        if not self.scanning and not self.request_differs():self.render_plot()
        self.mapping_note.setText('对应表已自动更新到预览与当前项目。未填写 X 的记录仍汇总，绘图时跳过。关闭模块后 Ctrl+S 保存完整项目。')
    def mapping_cell_changed(self,*args):
        if self.loading:return
        try:
            self.apply_mapping()
        except ValueError as error:
            self.mapping_note.setText(str(error)+' 请修改该单元格；修正后自动更新。')
    def scan(self):
        self.start_scan(False)
    def preview_folders(self):
        self.start_scan(True)
    def start_scan(self,preview_only):
        if self.scanning:return
        if not self.path.text().strip():raise ValueError('请先选择要扫描的母文件夹；手工或统计数据项目也可直接从其他项目添加记录。')
        rule=self.folder_rule();_target_name(self.filename.text())
        self.sync_state();self.scanning=True;self.scan_button.setEnabled(False);self.cancel_button.setEnabled(True)
        self.previewing=preview_only
        for w in self.scan_controls:w.setEnabled(False)
        self.worker=ScanWorker(self.path.text(),self.filename.text(),copy.deepcopy(self.state),rule,preview_only)
        self.worker.progress.connect(lambda i,n,name:self.status.setText(f'扫描 {i}/{n}：{name}'))
        self.worker.done.connect(self.scan_done);self.worker.start()
    def scan_done(self,state,error):
        self.scanning=False;self.scan_button.setEnabled(True);self.cancel_button.setEnabled(False)
        for w in self.scan_controls:w.setEnabled(True)
        self.folder_filter_changed()
        if error:QW.QMessageBox.warning(self,'扫描未完成',error);return
        if self.previewing:
            self.show_folder_preview(state['folders'],'名称筛选预览（未更新汇总）')
            self.tabs.setCurrentIndex(self.folder_tab_index)
            self.status.setText('文件夹预览完成；原有汇总保持不变。确认后点击“扫描 / 更新数据”。')
            if state['report']:self.report.setPlainText('\n'.join(json.dumps(r,ensure_ascii=False) for r in state['report']))
            return
        state.setdefault('analysis_filter_defaults',self.state.get('analysis_filter_defaults',{}));self.state=state;self.flat_view.setChecked(False);self.persist_state();self.refresh_project_choices();self.changed=True
        self.project.record('扫描 Dioptas',root=state['root'],target=state['target'],folder_filter=state['folder_filter'],subprojects=[s['name'] for s in state['subprojects']],report=state['report'])
        self.refresh_all()
        self.show_folder_preview(state['folder_preview'],'本次扫描的文件夹清单');self.folder_filter_changed()
    def cancel_scan(self):
        if self.worker:self.worker.requestInterruption()
    def refresh_all(self):
        self.loading=True;mapping=self.state.get('mapping',{});counts={s['name']:len(s['rows']) for s in self.state.get('subprojects',[])}
        names=sorted(set(self.state.get('project_names',[]))|set(counts)|set(mapping),key=natural_key);self.mapping.setRowCount(len(names))
        for i,name in enumerate(names):
            item=QW.QTableWidgetItem(name);item.setFlags(item.flags() & ~QC.Qt.ItemIsEditable);self.mapping.setItem(i,0,item)
            self.mapping.setItem(i,1,QW.QTableWidgetItem('' if mapping.get(name) is None else str(mapping[name])))
            item=QW.QTableWidgetItem(str(counts.get(name,0)));item.setFlags(item.flags() & ~QC.Qt.ItemIsEditable);self.mapping.setItem(i,2,item)
        self.preview_choice.blockSignals(True);self.preview_choice.clear();self.preview_choice.addItem('母项目汇总（项目名称 + X + 峰列）',None)
        for sub in self.state.get('subprojects',[]):self.preview_choice.addItem(sub['name']+' · 子项目汇总',sub['name'])
        self.preview_choice.blockSignals(False)
        cols,_=master_table(self.state);settings=self.state.get('plot',{})
        for w in (self.ycol,self.yerr,self.xerr):w.clear()
        self.ycol.addItems(cols[2:]);self.yerr.addItem('无');self.xerr.addItem('无')
        self.yerr.addItems(cols[2:]);self.xerr.addItems(cols[2:])
        for w,k in [(self.ycol,'y'),(self.yerr,'yerr'),(self.xerr,'xerr')]:
            if settings.get(k):w.setCurrentText(settings[k])
        self.kind.setCurrentIndex(settings.get('kind',0));self.sort_x.setChecked(settings.get('sort_x',False));self.ytitle.setText(settings.get('ylabel',''))
        self.report.setPlainText('\n'.join(json.dumps(r,ensure_ascii=False) for r in self.state.get('report',[])))
        n=len(self.state.get('subprojects',[]));rows=sum(len(s['rows']) for s in self.state.get('subprojects',[]));missing=sum(mapping.get(s['name']) is None for s in self.state.get('subprojects',[]))
        self.status.setText(f'发现 {len(self.state.get("project_names",[]))} 个子项目；有效 {n} 个，共 {rows} 行；{missing} 个有效项目尚未填 X。')
        self.loading=False;self.filter_mapping();self.refresh_preview()
    def filter_mapping(self):
        for i in range(self.mapping.rowCount()):self.mapping.setRowHidden(i,self.only_valid.isChecked() and self.mapping.item(i,2).text()=='0')
    def refresh_preview(self,*args):
        if self.loading:return
        self.peak_view.refresh()
        try:
            name=self.preview_choice.currentData()
            if name:
                sub=next(s for s in self.state.get('subprojects',[]) if s['name']==name);columns,rows,_=filtered_subproject(sub,self.state.get('intensity_filter'))
            else:columns,rows=master_table(self.state)
            project_name=next((item['name'] for item in active_projects(self.project) if item['id']==self.state.get('data_project_id')),'当前项目');details=[]
            for sub in self.state.get('subprojects',[]):
                if name and sub['name']!=name:continue
                for index,row in enumerate(sub['rows']):
                    origin=sub.get('provenance',[])[index] if index<len(sub.get('provenance',[])) else {};parts=(origin.get('source') or '').replace('\\','/').split('/')
                    folder=parts[1] if len(parts)>=3 else '统计结果' if origin.get('kind')=='statistics' else '未记录'
                    details.append([project_name,sub.get('display_name',sub['name']),sub.get('folder_aliases',{}).get(folder,folder),row[0],origin.get('source_dataset_name',project_name),origin.get('source_subproject',sub['name'])])
            original_count=len(columns);columns=list(columns)+['母项目','子项目显示名','拟合文件夹','来源图片名','来源母项目','来源子项目'];rows=[list(row)+details[i] for i,row in enumerate(rows)]
            self.preview.setColumnCount(len(columns));self.preview.setHorizontalHeaderLabels(columns);fill_table(self.preview,rows[:10000])
            header=self.preview.horizontalHeader()
            for logical,visual in [(original_count,0),(original_count+1,1),(original_count+2,2),(original_count+3,3)]:header.moveSection(header.visualIndex(logical),visual)
        except Exception as e:QW.QMessageBox.warning(self,'预览失败',str(e))
    def import_mapping(self):
        path,_=QW.QFileDialog.getOpenFileName(self,'导入对应表','',MAPPING_FILES)
        if not path:return
        editor=MappingEditor({},self.mapping_names(),self,path=path)
        if editor.exec_()==QW.QDialog.Accepted:
            mapping=self.collect_mapping();mapping.update(editor.result_mapping)
            self.commit_mapping(mapping,'导入 Dioptas 对应表',source=Path(path).name)
    def mapping_names(self):
        names=set(self.state.get('project_names',[]))|{s['name'] for s in self.state.get('subprojects',[])}
        return names or set(self.state.get('mapping',{}))
    def edit_mapping(self):
        mapping=self.collect_mapping()
        for name in sorted(self.mapping_names(),key=natural_key):mapping.setdefault(name,None)
        editor=MappingEditor(mapping,self.mapping_names(),self)
        if editor.exec_()==QW.QDialog.Accepted:
            self.commit_mapping(editor.result_mapping,'编辑 Dioptas 对应表')
    def commit_mapping(self,mapping,operation,**details):
        before=copy.deepcopy(self.state.get('mapping',{}))
        for name in self.state.get('project_names',[]):mapping.setdefault(name,None)
        self.state['mapping']=copy.deepcopy(mapping)
        self.project.record(operation,before=before,mapping=copy.deepcopy(mapping),**details)
        self.persist_state();self.changed=True;self.refresh_all()
        self.apply_mapping()
    def export_mapping(self):
        self.sync_state();path,_=QW.QFileDialog.getSaveFileName(self,'导出对应表','项目条件对应表.csv','CSV (*.csv)')
        if path:pd.DataFrame(list(self.state['mapping'].items()),columns=['项目名称',self.state['x_label']]).to_csv(path,index=False,encoding='utf-8-sig')
    def write_original(self):
        if not self.state.get('root'):raise ValueError('这个数据项目没有磁盘母目录，请使用“生成到其他目录”。')
        self.write_to(None)
    def write_elsewhere(self):
        path=QW.QFileDialog.getExistingDirectory(self,'选择导出母目录')
        if path:self.write_to(path)
    def write_to(self,path):
        self.ensure_current_scan()
        self.save_to_project();plan=output_plan(self.state,path)
        existing=[str(p) for p,_,_ in plan if p.exists()]
        if existing:
            message=f'将更新 {len(existing)} 个已存在汇总文件，先保存带时间戳的 .bak 副本。\n'+ '\n'.join(existing[:8])
            if QW.QMessageBox.question(self,'更新汇总文件',message)!=QW.QMessageBox.Yes:return
        report=write_summaries(self.state,path);self.project.record('生成 Dioptas 汇总',**report);self.changed=True
        self.status.setText(f'生成 {len(report["paths"])} 个 CSV，共 {report["rows"]} 行；X 留空项目 {len(report["missing_x"])} 个。')
        QW.QMessageBox.information(self,'生成完成','\n'.join(report['paths'][:12])+('\n未填写的 X 保持空白，可填对应表后再次生成。' if report['missing_x'] else ''))
    def plot_data(self):
        self.ensure_current_scan()
        self.sync_state();cols,rows=master_table(self.state);frame=pd.DataFrame(rows,columns=cols)
        if self.ycol.currentText() not in cols:return pd.DataFrame(),0
        result=pd.DataFrame({'项目名称':frame[cols[0]],'X':pd.to_numeric(frame[cols[1]],errors='coerce'),'Y':pd.to_numeric(frame[self.ycol.currentText()],errors='coerce')})
        for key,w in [('X_error',self.xerr),('Y_error',self.yerr)]:
            if w.currentText() in cols:result[key]=pd.to_numeric(frame[w.currentText()],errors='coerce')
        valid=np.isfinite(result['X']) & np.isfinite(result['Y'])
        if self.kind.currentIndex()==2:
            for key in ('X_error','Y_error'):
                if key in result:valid&=np.isfinite(result[key]) & (result[key]>=0)
        skipped=int((~valid).sum());result=result[valid]
        if self.sort_x.isChecked():result=result.sort_values('X',kind='stable')
        return result,skipped
    def render_plot(self):
        data,skipped=self.plot_data();ax=self.plot.ax;self.plot.toolbar.update();ax.clear()
        if data.empty:ax.text(.5,.5,'请填写对应表 X 并选择有效的 Y 列。',ha='center',transform=ax.transAxes)
        elif self.kind.currentIndex()==0:ax.scatter(data['X'],data['Y'],s=32,color='#2864AE')
        elif self.kind.currentIndex()==1:ax.plot(data['X'],data['Y'],'o-',color='#2864AE',lw=1.3,ms=4)
        else:
            ax.errorbar(data['X'],data['Y'],xerr=data['X_error'] if 'X_error' in data else None,yerr=data['Y_error'] if 'Y_error' in data else None,fmt='o',color='#2864AE',ecolor='#657D92',capsize=3,ms=4)
        ax.set(xlabel=self.state['x_label']+(' ('+self.state['x_unit']+')' if self.state.get('x_unit') else ''),ylabel=self.ytitle.text() or self.ycol.currentText())
        ax.tick_params(direction='in',top=True,right=True);self.plot.canvas.draw_idle()
        self.plot_message.setText(f'绘制 {len(data)} 条记录，跳过缺少 X/Y 或所选误差值的 {skipped} 条。不对同一项目多行自动平均。')
        self.persist_state();self.changed=True
    def export_plot(self):
        self.render_plot();data,_=self.plot_data()
        if data.empty:raise ValueError('没有可绘制数据，请填写 X 对应表。')
        path,_=QW.QFileDialog.getSaveFileName(self,'导出图形','峰参数_结果.png','PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;TIFF (*.tiff)')
        if path:self.plot.figure.savefig(path,dpi=600,bbox_inches='tight')
    def export_plot_data(self):
        data,_=self.plot_data()
        if data.empty:raise ValueError('没有有效绘图数据。')
        path,_=QW.QFileDialog.getSaveFileName(self,'导出绘图数据','峰参数_绘图数据.csv','CSV (*.csv)')
        if path:data.to_csv(path,index=False,encoding='utf-8-sig')
    def reject(self):
        if self.scanning:QW.QMessageBox.information(self,'扫描中','请先取消扫描或等待完成。');return
        try:
            self.sync_state();self.persist_state()
            if hasattr(self,'_saved_signature') and self.module_signature()!=self._saved_signature:
                choice=QW.QMessageBox.question(self,'项目有未保存修改','当前 project 的数据或分析尚未保存。是否保存后退出？\n放弃会恢复到上次保存（或本次打开）时的模块状态。',QW.QMessageBox.Save|QW.QMessageBox.Discard|QW.QMessageBox.Cancel,QW.QMessageBox.Save)
                if choice==QW.QMessageBox.Cancel:return
                if choice==QW.QMessageBox.Save:
                    if not self.save_complete_project():return
                else:
                    for key,value in self._saved_state.items():setattr(self.project,key,copy.deepcopy(value))
                    self.changed=False
            super().reject()
        except Exception as e:QW.QMessageBox.warning(self,'对应表错误',str(e))
