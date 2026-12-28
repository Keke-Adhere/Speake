"""Native background / deconvolution / reference workspace approved in U--AA."""
from __future__ import annotations
import copy, hashlib
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from .core import uid, now, profile, fit_peaks
from .baseline import anchor_baseline, source_for_baseline
from .speake_widgets import icon
from .widgets import button, spin
from . import reference_peaks as rp

PALETTE=['#b17b54','#6a8fb6','#9c78b4','#6f9b85','#b69a54','#a36b87']
PARAMS=('center','height','width')
FIT_KEYS=('initial_peaks','initial_step','fit_revision')

def families(peak,index=0):return peak.get('fit_families') or [index+1]
def color(peak,index=0):return PALETTE[(families(peak,index)[0]-1)%len(PALETTE)]

class FitNumber(QW.QDoubleSpinBox):
    def textFromValue(self,value):return format(value,'.8g')
    def valueFromText(self,text):return float(text)
    def validate(self,text,position):
        try:
            value=float(text)
            if np.isfinite(value) and self.minimum()<=value<=self.maximum():return QG.QValidator.Acceptable,text,position
        except ValueError:pass
        return (QG.QValidator.Intermediate if text.strip() in ('','-','+','.') or text.lower().endswith(('e','e-','e+')) else QG.QValidator.Invalid),text,position

class ReferenceFileLabel(QW.QLabel):
    def __init__(self):
        super().__init__();self._file_name='';self.setMinimumWidth(0);self.setFixedHeight(29);self.setSizePolicy(QW.QSizePolicy.Ignored,QW.QSizePolicy.Fixed);self.setAccessibleName('参考峰位文件')
        self.setStyleSheet('QLabel{background:#303030;border:1px solid #707070;border-radius:3px;padding:3px 6px;} QLabel:disabled{color:#747B84;background:#2f3338;}')
    def show_filename(self,name):
        self._file_name=name
        self.setText(self.fontMetrics().elidedText(name or 'CSV / Excel…',QC.Qt.ElideRight,max(0,self.width()-16)))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'_file_name'):self.show_filename(self._file_name)

def swap_icon():
    svg='''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 32"><g fill="none" stroke="#dce2de" stroke-linecap="round" stroke-linejoin="round"><path transform="translate(0 -1.5)" stroke-width="1.75" d="M13 7.8 C16.2 3.5 24.1 3.5 27.6 7.9 M24.1 8.1 L27.9 8.3 L27.5 4.5"/><path transform="translate(0 1.5)" stroke-width="1.75" d="M27 24.2 C23.8 28.5 15.9 28.5 12.4 24.1 M15.9 23.9 L12.1 23.7 L12.5 27.5"/><path transform="translate(-1.8 0)" stroke-width="2.15" d="M5.8 14.1 L9.1 11.5 L9.1 22 M5.6 22 L12.6 22"/><path transform="translate(1.8 0)" stroke-width="2.15" d="M27.2 14.1 C27.4 10.3 34.4 10.4 34.4 14.4 C34.4 17.1 28 18.8 27.2 22 L34.8 22"/></g></svg>'''
    from PyQt5.QtSvg import QSvgRenderer
    renderer=QSvgRenderer(QC.QByteArray(svg.encode()));pix=QG.QPixmap(80,64);pix.fill(QC.Qt.transparent);p=QG.QPainter(pix);renderer.render(p);p.end();pix.setDevicePixelRatio(2);return QG.QIcon(pix)

def correspondence_icon(complete):
    return icon('lock' if complete else 'unlock','#39e879' if complete else '#bcc4bf')

class FitWorkspaceMixin:
    def __init__(self):
        self._fitui_ready=False;self._fit_refreshing=False;self.fit_past=[];self.fit_future=[];self._fit_selection=[];self._fit_drag=None;self._fit_anchor=None;self._fit_artists=[];self._fit_link_family=None
        super().__init__();self._fitui_ready=True;self._fit_draw_connection=self.plot.canvas.mpl_connect('draw_event',self.fit_place_labels);self.refresh_fit_workspace()

    def fit_panel(self):
        old=super().fit_panel();self._fit_legacy_panel=old
        panel,layout=self.panel();old.setParent(panel);old.hide();self._new_fit_layout=layout
        def box(title):
            widget=QW.QGroupBox(title);lay=QW.QVBoxLayout(widget);lay.setContentsMargins(8,9,8,9);lay.setSpacing(7);layout.addWidget(widget);return lay
        bg=box('① 背景');self.fit_current_label=QW.QLabel('当前谱');bg.addWidget(self.fit_current_label)
        row=QW.QHBoxLayout();bg.addLayout(row)
        row.addWidget(button('单谱编辑',lambda:self.fit_view('single')));row.addWidget(button('堆叠预览',lambda:self.fit_view('stack')))
        self.fit_bg_kind=QW.QComboBox();self.fit_bg_kind.addItem('手动锚点','control');self.fit_bg_kind.addItem('水平背景','constant');self.fit_bg_kind.addItem('无背景','none');bg.addWidget(self.fit_bg_kind)
        self.fit_bg_kind.currentIndexChanged.connect(lambda:self.invoke(self.fit_background_kind))
        self.fit_anchor_button=button('添加 / 调整锚点',lambda:self.set_mode('fit_background'));self.fit_anchor_button.setCheckable(True);bg.addWidget(self.fit_anchor_button)
        bg.addWidget(button('确认背景',lambda:self.invoke(self.fit_confirm_background),True))
        self.fit_show_background=QW.QCheckBox('显示各谱背景');self.fit_show_background.setChecked(True);self.fit_show_background.toggled.connect(lambda:self.draw(preserve=True));bg.addWidget(self.fit_show_background)
        fit=box('② 分峰拟合');fit.addWidget(self.model);self.model.clear();self.model.addItems(['Gaussian','Lorentzian','Voigt']);self.model.setToolTip('Voigt 为 Gaussian 与 Lorentzian 的混合近似（pseudo-Voigt）；不是严格卷积。')
        self.model.currentIndexChanged.connect(self.fit_model_changed);self.fit_formula=QW.QLabel();self.fit_formula.setAlignment(QC.Qt.AlignCenter);self.fit_formula.setStyleSheet('background:#33382f;padding:5px;font-size:9pt;');fit.addWidget(self.fit_formula)
        fit.addWidget(button('在图上标记初始峰',lambda:self.set_mode('fit_add'),True))
        self.fit_headers=QW.QWidget();headers=QW.QHBoxLayout(self.fit_headers);headers.setContentsMargins(0,0,0,0);headers.setSpacing(0);self.fit_header_buttons={}
        for key,text in [(None,''),('name','峰序号'),('center','峰位'),('height','峰高'),('width','FWHM')]:
            b=QW.QToolButton();b.setText(text);b.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon);b.setMinimumWidth(0);b.setStyleSheet('border:0;font-weight:600;background:#33382f;padding:2px 0;');b.setFixedHeight(29)
            if key!='name':b.clicked.connect(lambda checked=False,k=key:self.invoke(lambda:self.fit_lock_column(k)))
            self.fit_header_buttons[key]=b;headers.addWidget(b,1 if key else 0)
            if key is None:b.setFixedWidth(25)
        fit.addWidget(self.fit_headers)
        self.fit_grid=QW.QTableWidget(0,5);self.fit_grid.setHorizontalHeaderLabels(['锁','峰序号','峰位','峰高','FWHM']);self.fit_grid.horizontalHeader().hide();self.fit_grid.verticalHeader().hide();self.fit_grid.setSelectionBehavior(QW.QAbstractItemView.SelectRows);self.fit_grid.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.fit_grid.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);self.fit_grid.setShowGrid(False);self.fit_grid.setVerticalScrollMode(QW.QAbstractItemView.ScrollPerPixel);self.fit_grid.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch);self.fit_grid.horizontalHeader().setSectionResizeMode(0,QW.QHeaderView.Fixed);self.fit_grid.setColumnWidth(0,25);self.fit_grid.setFixedHeight(5*38+3);self.fit_grid.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.fit_grid.customContextMenuRequested.connect(self.fit_peak_menu);self.fit_grid.itemSelectionChanged.connect(self.fit_selection_changed);fit.addWidget(self.fit_grid)
        self.fit_grid.installEventFilter(self)
        commands=QW.QHBoxLayout();fit.addLayout(commands)
        self.fit_buttons={}
        for key,label,callback,glyph in [('add','添加峰',self.fit_add_peak,'plus'),('delete','删除峰',self.fit_delete_peaks,'minus'),('swap','交换序号',self.fit_swap,'swap'),('undo','撤销拟合步骤',lambda:self.fit_undo(False),'undo'),('redo','重做拟合步骤',lambda:self.fit_undo(True),'redo')]:
            if key=='undo':commands.addStretch()
            b=QW.QToolButton();b.setAccessibleName(label);b.setToolTip(label);b.setFixedSize(33,30);b.setIconSize(QC.QSize(28,24));b.setIcon(swap_icon() if glyph=='swap' else icon(glyph));b.clicked.connect(lambda checked=False,f=callback:self.invoke(f));commands.addWidget(b);self.fit_buttons[key]=b
            if key in ('add','delete'):b.setIcon(QG.QIcon());b.setText('＋' if key=='add' else '−');b.setStyleSheet('font-size:17pt;')
        self.fit_target=QW.QLabel();fit.addWidget(self.fit_target)
        row=QW.QHBoxLayout();self.fit_current_button=button('拟合当前谱',lambda:self.invoke(lambda:self.run_fit(True)));self.fit_current_button.setStyleSheet('QPushButton{background:#35574c;border:1px solid #708e80;color:#edf5ec;padding:6px;}');self.fit_all_button=button('批量拟合',lambda:self.invoke(self.run_fit),True);row.addWidget(self.fit_current_button);row.addWidget(self.fit_all_button);fit.addLayout(row)
        result=box('③ 结果与追踪')
        def subheading(text):
            label=QW.QLabel(text);label.setStyleSheet('color:#d2c7ad;font-weight:600;padding:2px 0;');result.addWidget(label)
        subheading('拟合显示')
        self.fit_display=QW.QCheckBox('包含背底');self.fit_display.setChecked(True)
        options=QW.QGridLayout();options.setColumnStretch(0,1);options.setColumnStretch(1,1);result.addLayout(options)
        self.fit_total=QW.QCheckBox('总拟合线');self.fit_parts=QW.QCheckBox('分峰拟合线');self.fit_links=QW.QCheckBox('显示峰位连线')
        self.fit_edit_links=button('编辑对应峰序列',lambda:self.invoke(lambda:self.fit_correspondence_edit(self.fit_edit_links.isChecked())),True);self.fit_edit_links.setCheckable(True);self.fit_edit_links.setFixedHeight(34);self.fit_edit_links.setIconSize(QC.QSize(20,20));self.fit_edit_links.setStyleSheet('QPushButton:checked{background:#35574c;border:1px solid #d9bd7c;color:#edf5ec;}')
        for w in (self.fit_total,self.fit_parts,self.fit_links):w.setChecked(True)
        for i,w in enumerate((self.fit_total,self.fit_parts,self.fit_display,self.fit_links)):options.addWidget(w,i//2,i%2);w.toggled.connect(lambda:self.draw(preserve=True))
        separator=QW.QFrame();separator.setFixedHeight(1);separator.setStyleSheet('background:#66635d;border:0;');result.addSpacing(3);result.addWidget(separator);result.addSpacing(3)
        subheading('参考与编辑');result.addWidget(self.fit_edit_links)
        ref=QW.QHBoxLayout();self.fit_reference_check=QW.QCheckBox('导入参考峰位');self.fit_reference_check.toggled.connect(self.fit_reference_toggled);ref.addWidget(self.fit_reference_check)
        self.fit_reference_path=ReferenceFileLabel();ref.addWidget(self.fit_reference_path,1)
        self.fit_reference_button=QW.QToolButton();self.fit_reference_button.setIcon(icon('folder'));self.fit_reference_button.setToolTip('选择参考峰位文件');self.fit_reference_button.clicked.connect(lambda:self.invoke(self.choose_reference_peaks));ref.addWidget(self.fit_reference_button);result.addLayout(ref)
        self.fit_trace_button=button('使用拟合峰位建立轨迹',lambda:self.invoke(self.fit_to_tracks),True);self.fit_trace_button.setFixedHeight(34);result.addWidget(self.fit_trace_button)
        row=QW.QHBoxLayout();row.addWidget(button('查看参数表',lambda:self.invoke(lambda:self.save_result_table('fit'))));row.addWidget(button('保存拟合结果',lambda:self.invoke(lambda:self.save_result_table('fit'))));result.addLayout(row)
        layout.addStretch();self.background.setCurrentIndex(0);return panel

    def fit_correspondence_button(self):
        active=self.stage=='fit' and self.mode=='fit_links'
        complete=not active and bool(self.fit_rows()) and bool(self.current_view().get('fit_correspondence_confirmed',any(self.latest_fit(sp) for sp in self.fit_members())))
        self.fit_edit_links.blockSignals(True);self.fit_edit_links.setChecked(active);self.fit_edit_links.blockSignals(False)
        self.fit_edit_links.setProperty('complete',complete);self.fit_edit_links.setIcon(correspondence_icon(complete))

    def fit_correspondence_edit(self,active):
        before=self.capture_view();self.current_view()['fit_correspondence_confirmed']=not active
        self.set_mode('fit_links' if active else 'browse');self.draw(preserve=True)
        self.commit_view(before,'编辑对应峰序列' if active else '确认对应峰序列');self.refresh_fit_workspace()

    def fit_members(self):
        fig=self.figure_record();by_id={sp.id:sp for sp in self.workspace_spectra()}
        return [by_id[sid] for sid in fig['inputs'] if sid in by_id] if fig else list(by_id.values())

    def fit_rows(self):
        return [(sp,p,j,i) for i,sp in enumerate(self.fit_members()) for j,p in enumerate(self.initial_peaks(sp))]

    def fit_snapshot(self):
        return dict(spectra={sp.id:{key:copy.deepcopy(sp.metadata.get(key)) for key in FIT_KEYS} for sp in self.project.spectra},fits=copy.deepcopy(self.project.fits),model=self.project.settings.get('fit_default_model','Gaussian'))

    def fit_apply(self,value):
        for sid,fields in value['spectra'].items():
            sp=next((s for s in self.project.spectra if s.id==sid),None)
            if not sp:continue
            for key,value_ in fields.items():
                if value_ is None:sp.metadata.pop(key,None)
                else:sp.metadata[key]=copy.deepcopy(value_)
        self.project.fits=copy.deepcopy(value['fits']);self.project.settings['fit_default_model']=value.get('model','Gaussian');self.model.blockSignals(True);self.model.setCurrentText(self.project.settings['fit_default_model']);self.model.blockSignals(False);self.refresh_fit_workspace();self.draw(preserve=True)

    def fit_record(self,before,label):
        command=dict(kind='fit_workspace',before=before,after=self.fit_snapshot(),label=label)
        if command['before']==command['after']:return
        self.fit_past.append(command);self.fit_past=self.fit_past[-60:];self.fit_future.clear();self.command_past.append(command);self.command_future.clear();self.mark_dirty(label);self.refresh_fit_workspace();self.draw(preserve=True)

    def fit_undo(self,redo=False):
        source,target=(self.fit_future,self.fit_past) if redo else (self.fit_past,self.fit_future)
        if not source:return
        command=source.pop();before=self.fit_snapshot();self.fit_apply(command['after' if redo else 'before']);target.append(command)
        self.command_past.append(dict(kind='fit_workspace',before=before,after=self.fit_snapshot(),label='重做拟合步骤' if redo else '撤销拟合步骤'));self.command_future.clear();self.mark_dirty('拟合步骤重做' if redo else '拟合步骤撤销');self.refresh_fit_workspace()

    def apply_command(self,command,side):
        if command['kind']=='fit_workspace':
            self.fit_apply(command[side]);self.fit_past.clear();self.fit_future.clear();self.mark_dirty(command['label']);return
        if command['kind']=='fit_background':
            sp=self.project.spectrum(command['sid']);value=command[side]
            if value is None:sp.metadata.pop('manual_baseline',None)
            else:sp.metadata['manual_baseline']=copy.deepcopy(value)
            self.mark_dirty(command['label']);self.draw(preserve=True);self.refresh_fit_workspace();return
        return super().apply_command(command,side)

    def fit_background_record(self,sp,before,label):
        after=copy.deepcopy(sp.metadata.get('manual_baseline'))
        if before==after:return
        self.command_past.append(dict(kind='fit_background',sid=sp.id,before=before,after=after,label=label));self.command_future.clear();self.mark_dirty(label);self.draw(preserve=True)

    def fit_config(self,sp):
        source=source_for_baseline(sp);saved=sp.metadata.get('manual_baseline')
        if saved and saved.get('source_step')==source.id:return copy.deepcopy(saved)
        valid=source.y[np.isfinite(source.y)];level=float(np.percentile(valid,10)) if len(valid) else 0
        return dict(source_step=source.id,method='constant',anchors=[[float(source.x[0]),level],[float(source.x[-1]),level]],confirmed=False)

    def fit_baseline(self,sp,x):
        cfg=self.fit_config(sp);method=cfg.get('method','control')
        if method=='none':return np.zeros_like(np.asarray(x,float))
        if method=='constant':return np.full_like(np.asarray(x,float),cfg['anchors'][0][1])
        return anchor_baseline(np.asarray(x,float),cfg['anchors'],method)

    def fit_background_kind(self):
        if self._fit_refreshing or not self._fitui_ready:return
        sp=self.current(False)
        if not sp:return
        before=copy.deepcopy(sp.metadata.get('manual_baseline'));cfg=self.fit_config(sp);cfg.update(method=self.fit_bg_kind.currentData(),confirmed=False)
        if cfg['method']=='constant':
            level=cfg['anchors'][0][1];cfg['anchors']=[[float(sp.data.x[0]),level],[float(sp.data.x[-1]),level]]
        sp.metadata['manual_baseline']=cfg;self.fit_background_record(sp,before,'设置背景方式')

    def fit_confirm_background(self):
        sp=self.current();before=copy.deepcopy(sp.metadata.get('manual_baseline'));cfg=self.fit_config(sp);cfg['confirmed']=True;sp.metadata['manual_baseline']=cfg;self.set_mode('browse');self.fit_background_record(sp,before,'确认背景');self.refresh_fit_workspace()

    def fit_model_changed(self,*args):
        if self._fitui_ready and not self._fit_refreshing:
            before=self.fit_snapshot();self.project.settings['fit_default_model']=self.model.currentText()
            for sp in self.fit_members():sp.metadata['fit_revision']=sp.metadata.get('fit_revision',0)+1
            self.fit_record(before,'更改峰形（保留初值）')

    def fit_view(self,view):
        self.presentation.setCurrentIndex(self.presentation.findData(view));self.only_current.setChecked(view=='single');self.draw(preserve=False)

    def fit_row_label(self,sp,p,j=0):
        index=next((i for i,s in enumerate(self.fit_members()) if s.id==sp.id),0)
        return '\n'.join(f'{index+1}.{n}' for n in families(p,j))

    def fit_peak_free(self,sp,p):return self.spectrum_editable(sp) and self.peak_selected(p) and any(not p.get('lock_'+key) for key in PARAMS)

    def refresh_fit_workspace(self):
        if not self._fitui_ready or self._fit_refreshing:return
        selected=self.current(False);rows_for_stamp=self.fit_rows();view_for_stamp=self.current_view()
        stamp=(id(self.project),self.stage,self.mode,self.current_sid,self.model.currentText(),tuple(self._fit_selection),len(self.fit_past),len(self.fit_future),repr(self.fit_config(selected)) if selected else '',repr(view_for_stamp.get('fit_reference')),view_for_stamp.get('fit_reference_enabled'),view_for_stamp.get('fit_correspondence_confirmed'),
               tuple((sp.id,p['id'],tuple(p[k] for k in PARAMS),tuple(bool(p.get('lock_'+k)) for k in PARAMS),tuple(families(p,j))) for sp,p,j,i in rows_for_stamp),tuple((s.id,(self.latest_fit(s) or {}).get('id')) for s in self.fit_members()))
        if stamp==getattr(self,'_fit_refresh_stamp',None):return
        self._fit_refresh_stamp=stamp
        self._fit_refreshing=True
        try:
            sp=self.current(False);rows=self.fit_rows();self.fit_current_label.setText('当前谱：'+(sp.name if sp else '未选择'))
            if sp:self.fit_current_label.setStyleSheet(f'color:{self.curve_color(sp)};font-weight:600;');self.fit_bg_kind.setCurrentIndex(max(0,self.fit_bg_kind.findData(self.fit_config(sp)['method'])))
            self.fit_anchor_button.setChecked(getattr(self,'mode','')=='fit_background')
            formula={'Gaussian':'h · exp[−(x − x₀)² / (2σ²)]','Lorentzian':'h / [1 + ((x − x₀)/γ)²]','Voigt':'h · [(1 − η)g(x) + ηl(x)]'};self.fit_formula.setText(formula.get(self.model.currentText(),''))
            self.fit_formula.setToolTip({'Gaussian':'h 为峰高，x₀ 为峰位，σ 为高斯标准差。','Lorentzian':'h 为峰高，x₀ 为峰位，γ 为洛伦兹宽度参数。','Voigt':'g 和 l 是单位峰高的高斯和洛伦兹形状，η 是混合比例。'}.get(self.model.currentText(),''))
            scroll=self.fit_grid.verticalScrollBar().value();self.fit_grid.blockSignals(True)
            identifiers=[(s.id,p['id']) for s,p,j,i in rows]
            reuse=getattr(self,'_fit_table_project',None) is self.project and getattr(self,'_fit_table_rows',None)==identifiers
            if not reuse:
                for old in self.fit_grid.findChildren(QW.QDoubleSpinBox):old.blockSignals(True)
                for old_row in range(self.fit_grid.rowCount()):
                    for old_col in range(self.fit_grid.columnCount()):
                        old=self.fit_grid.cellWidget(old_row,old_col)
                        if old:old.hide()
                self.fit_grid.setRowCount(0);self.fit_grid.setRowCount(len(rows))
            self.fit_grid.clearSelection();self._fit_table_rows=identifiers;self._fit_table_project=self.project
            for row,(source,p,j,i) in enumerate(rows):
                self.fit_grid.setRowHeight(row,38);label=self.fit_row_label(source,p,j);item=self.fit_grid.item(row,1) if reuse else QW.QTableWidgetItem();item.setText(label);item.setTextAlignment(QC.Qt.AlignCenter);item.setForeground(QG.QColor(color(p,j)))
                if not reuse:self.fit_grid.setItem(row,1,item);self.fit_grid.setItem(row,0,QW.QTableWidgetItem(''))
                lock=self.fit_grid.cellWidget(row,0) if reuse else QW.QToolButton();lock.setIcon(icon('lock' if all(p.get('lock_'+k) for k in PARAMS) else 'unlock'));lock.setIconSize(QC.QSize(15,15))
                if not reuse:lock.clicked.connect(lambda checked=False,sid=source.id,pid=p['id']:self.invoke(lambda:self.fit_lock_peak(sid,pid)));self.fit_grid.setCellWidget(row,0,lock)
                for col,key in enumerate(PARAMS,2):
                    if reuse:
                        cell=self.fit_grid.cellWidget(row,col);b=cell.findChild(QW.QToolButton);number=cell.findChild(FitNumber);number.blockSignals(True);number.setValue(float(p[key]));number.blockSignals(False)
                    else:
                        cell=QW.QWidget();lay=QW.QHBoxLayout(cell);lay.setContentsMargins(0,0,0,0);lay.setSpacing(0);b=QW.QToolButton();b.setFixedWidth(17);b.setIconSize(QC.QSize(13,13));b.clicked.connect(lambda checked=False,sid=source.id,pid=p['id'],k=key:self.invoke(lambda:self.fit_lock_peak(sid,pid,k)));lay.addWidget(b)
                        number=FitNumber();number.setDecimals(12);number.setRange(-1e12 if key=='center' else 1e-12,1e12);number.setValue(float(p[key]));number.setSingleStep(.1);number.setButtonSymbols(QW.QAbstractSpinBox.NoButtons);number.setAlignment(QC.Qt.AlignCenter);number.setMinimumWidth(0);number.setStyleSheet('font-size:9pt;');number.editingFinished.connect(lambda s=source,pid=p['id'],k=key,w=number:self.invoke(lambda:self.fit_parameter(s,pid,k,w.value())));lay.addWidget(number,1);self.fit_grid.setCellWidget(row,col,cell)
                    b.setIcon(icon('lock' if p.get('lock_'+key) else 'unlock'));number.setEnabled(not p.get('lock_'+key) and self.peak_selected(p))
                if p['id'] in self._fit_selection:
                    selection=QC.QItemSelection(self.fit_grid.model().index(row,0),self.fit_grid.model().index(row,4));self.fit_grid.selectionModel().select(selection,QC.QItemSelectionModel.Select|QC.QItemSelectionModel.Rows)
            self.fit_grid.blockSignals(False);self.fit_grid.verticalScrollBar().setValue(scroll)
            for key,b in self.fit_header_buttons.items():
                if key=='name':continue
                values=[bool(p.get('lock_'+k)) for s,p,j,i in rows for k in (PARAMS if key is None else (key,))]
                full=bool(values) and all(values);mixed=bool(values) and any(values) and not full;b.setIcon(icon('lock' if full else 'unlock'));b.setText(('■ ' if mixed else '')+('' if key is None else {'center':'峰位','height':'峰高','width':'FWHM'}[key]));b.setIconSize(QC.QSize(13,13))
            self.fit_target.setText(f'当前谱：{sp.name if sp else "未选择"}　　{len(rows)} 个峰');self.fit_current_button.setEnabled(bool(sp) and any(self.fit_peak_free(sp,p) for p in self.initial_peaks(sp)))
            self.fit_all_button.setEnabled(any(self.fit_peak_free(s,p) for s,p,j,i in rows));self.fit_buttons['undo'].setEnabled(bool(self.fit_past));self.fit_buttons['redo'].setEnabled(bool(self.fit_future));self.fit_buttons['delete'].setEnabled(bool(self._fit_selection));selected=[r for r in rows if r[1]['id'] in self._fit_selection];self.fit_buttons['swap'].setEnabled(len(selected)==1 and len(self.initial_peaks(selected[0][0]))>1 or len(selected)==2 and selected[0][0].id==selected[1][0].id)
            view=self.current_view();record=view.get('fit_reference',{});enabled=bool(view.get('fit_reference_enabled'));available=bool(record) or any(self.latest_fit(s) for s in self.fit_members());self.fit_reference_check.blockSignals(True);self.fit_reference_check.setChecked(enabled);self.fit_reference_check.setEnabled(available);self.fit_reference_check.blockSignals(False);self.fit_reference_path.show_filename(Path(record['path']).name if record.get('path') else '');self.fit_reference_path.setToolTip(record.get('path',''));self.fit_reference_path.setEnabled(enabled and available);self.fit_reference_button.setEnabled(enabled and available)
            self.fit_edit_links.setEnabled(self.fit_links.isChecked())
            self.fit_correspondence_button()
        finally:self._fit_refreshing=False

    def fit_find(self,sid,pid):
        sp=self.project.spectrum(sid);return sp,next(p for p in self.initial_peaks(sp) if p['id']==pid)

    def fit_selection_changed(self):
        if self._fit_refreshing:return
        selected=sorted({index.row() for index in self.fit_grid.selectedIndexes()});self._fit_selection=[self._fit_table_rows[i][1] for i in selected if i<len(self._fit_table_rows)]
        if selected:self.current_sid=self._fit_table_rows[selected[-1]][0]
        self.draw(preserve=True)

    def fit_parameter(self,sp,pid,key,value):
        p=next(p for p in self.initial_peaks(sp) if p['id']==pid)
        if self._fit_refreshing or p.get('lock_'+key) or not self.peak_selected(p) or np.isclose(p[key],value,rtol=0,atol=1e-10):return
        before=self.fit_snapshot();p[key]=float(np.clip(value,p['min'],p['max']) if key=='center' else np.clip(value,p['wmin'],p['wmax']) if key=='width' else max(value,1e-12));sp.metadata['fit_revision']=sp.metadata.get('fit_revision',0)+1;self.current_sid=sp.id;self._fit_selection=[pid];self.fit_record(before,'调整峰参数')

    def fit_lock_peak(self,sid,pid,key=None):
        sp,p=self.fit_find(sid,pid);before=self.fit_snapshot();keys=PARAMS if key is None else (key,);locked=not all(p.get('lock_'+k) for k in keys)
        for k in keys:p['lock_'+k]=locked
        if key is None:p['lock_eta']=locked
        self.fit_record(before,'切换峰参数锁定')

    def fit_lock_column(self,key):
        rows=self.fit_rows();keys=PARAMS if key is None else (key,);locked=not all(p.get('lock_'+k) for s,p,j,i in rows for k in keys);before=self.fit_snapshot()
        for sp,p,j,i in rows:
            for k in keys:p['lock_'+k]=locked
            if key is None:p['lock_eta']=locked
        self.fit_record(before,'切换整列参数锁定')

    def fit_add_peak(self,x=None,sp=None):
        sp=sp or self.current();self.ensure_spectrum_editable(sp);before=self.fit_snapshot();peaks=self.initial_peaks(sp)
        for j,p in enumerate(peaks):p.setdefault('fit_families',[j+1])
        x=float(np.mean(sp.data.x)) if x is None else float(x);p=self.make_peak(sp,x);p['fit_families']=[max([n for old in peaks for n in families(old)]+[0])+1];cfg=self.fit_baseline(sp,np.asarray(sp.data.x));p['height']=max(float(np.interp(x,sp.data.x,sp.data.y)-np.interp(x,sp.data.x,cfg)),1e-6);sp.metadata.setdefault('initial_peaks',[]).append(p);sp.metadata['initial_step']=sp.data.id;sp.metadata['fit_revision']=sp.metadata.get('fit_revision',0)+1;self.current_sid=sp.id;self._fit_selection=[p['id']];self.fit_record(before,'新增峰')

    def fit_delete_peaks(self):
        before=self.fit_snapshot()
        for sp in self.fit_members():
            rows=self.initial_peaks(sp);retained=[p for p in rows if p['id'] not in self._fit_selection or not self.peak_selected(p)]
            if len(retained)!=len(rows):sp.metadata['initial_peaks']=retained;sp.metadata['fit_revision']=sp.metadata.get('fit_revision',0)+1
        self._fit_selection=[];self.fit_record(before,'删除峰')

    def fit_swap(self,parameters=False):
        rows=[r for r in self.fit_rows() if r[1]['id'] in self._fit_selection]
        if len(rows)==1:
            sp,p,j,i=rows[0];others=[r for r in self.fit_rows() if r[0].id==sp.id and r[1]['id']!=p['id']]
            if not others:return
            labels=[self.fit_row_label(r[0],r[1],r[2]).replace('\n',' / ') for r in others];value,ok=QW.QInputDialog.getItem(self,'交换参数' if parameters else '交换序号','同一条谱的另一个峰',labels,editable=False)
            if not ok:return
            rows.append(others[labels.index(value)])
        if len(rows)!=2 or rows[0][0].id!=rows[1][0].id:raise ValueError('交换序号和参数仅限同一条谱，不允许跨谱。')
        if any(not self.peak_selected(r[1]) for r in rows):raise ValueError('关联轨迹已锁定，不能交换。')
        before=self.fit_snapshot();a,b=rows[0][1],rows[1][1]
        if parameters:
            for key in PARAMS:a[key],b[key]=b[key],a[key]
            rows[0][0].metadata['fit_revision']=rows[0][0].metadata.get('fit_revision',0)+1
        else:
            a['fit_families'],b['fit_families']=list(families(b,rows[1][2])),list(families(a,rows[0][2]))
            self.fit_sync_families(rows[0][0])
        self.fit_record(before,'交换同谱参数' if parameters else '交换同谱序号')

    def fit_sync_families(self,sp):
        result=self.latest_fit(sp)
        if result:
            for entry in result.get('options',{}).get('peaks',[]):
                actual=next((p for p in self.initial_peaks(sp) if p['id']==entry.get('id')),None)
                if actual:entry['fit_families']=list(families(actual))

    def fit_peak_menu(self,pos):
        menu=QW.QMenu(self)
        for text,fn in [('＋ 新增峰',self.fit_add_peak),('× 删除峰',self.fit_delete_peaks),('交换序号',self.fit_swap),('交换参数',lambda:self.fit_swap(True))]:menu.addAction(text,lambda checked=False,f=fn:self.invoke(f))
        menu.exec_(self.fit_grid.viewport().mapToGlobal(pos))

    def run_fit(self,current_only=False,advance=False):
        if not self._fitui_ready or self.stage!='fit':return super().run_fit(current_only,advance)
        targets=[self.current()] if current_only else [s for s in self.fit_members() if s.id in set(self.checked_ids())]
        targets=[s for s in targets if any(self.fit_peak_free(s,p) for p in self.initial_peaks(s))]
        if not targets:raise ValueError('所有所需参数已锁定，或尚未添加峰。')
        before=self.fit_snapshot();jobs=[];model='Pseudo-Voigt' if self.model.currentText()=='Voigt' else self.model.currentText();a,b=self.get_range()
        for sp in targets:
            self.ensure_spectrum_editable(sp);cfg=self.fit_config(sp)
            if not cfg.get('confirmed'):raise ValueError(f'{sp.name} 的背景尚未确认。')
            peaks=copy.deepcopy(self.initial_peaks(sp));base=self.fit_baseline(sp,sp.data.x)
            for j,p in enumerate(peaks):
                p.setdefault('fit_families',[j+1])
                if not self.peak_selected(p):
                    for key in (*PARAMS,'eta'):p['lock_'+key]=True
            jobs.append((sp.id,sp.data.id,sp.data.x.copy(),sp.data.y.copy(),base,peaks,cfg,sp.metadata.get('fit_revision',0)))
        def compute(job):
            sid,step,x,y,base,peaks,cfg,revision=job;result=fit_peaks(x,y-base,peaks,model,-1,a,b);baseline=np.interp(result['x'],x,base)
            result.update(spectrum_id=sid,step_id=step,peak_revision=revision,baseline_config=cfg,manual_baseline=baseline.tolist(),input_before_subtraction=(np.asarray(result['y'])+baseline).tolist(),total_fit_on_input=(np.asarray(result['fitted'])+baseline).tolist());return result
        def complete(results,errors,cancelled):
            for sid,result in results:
                sp=self.project.spectrum(sid)
                if sp.data.id!=result['step_id']:errors.append((sid,'源数据版本已变化'));continue
                self.project.fits.append(result);peaks=copy.deepcopy(result['options']['peaks'])
                for p,fitted in zip(peaks,result['peaks']):p.update(center=fitted['center'],height=fitted['height'],width=fitted['fwhm'],eta=fitted['eta'] if fitted['eta'] is not None else p.get('eta',.5))
                sp.metadata['initial_peaks']=peaks;sp.metadata['initial_step']=sp.data.id
            self.fit_record(before,'拟合当前谱' if current_only else '批量分峰拟合');self.refresh_results();self.refresh_tree();self.status_text.setText(f'拟合完成 {len(results)} 条，失败 {len(errors)} 条'+('，已取消后续' if cancelled else ''))
            for sid,error in errors:self.log_message(str(error))
        self.start_jobs(jobs,compute,complete)

    def latest_fit(self,sp):
        result=super().latest_fit(sp)
        if result and 'peak_revision' in result and result['peak_revision']!=sp.metadata.get('fit_revision',0):return None
        if result and 'peak_revision' in result and result.get('baseline_config')!=self.fit_config(sp):return None
        return result

    def fit_reference_toggled(self,checked):
        if not self._fitui_ready or self._fit_refreshing:return
        before=self.capture_view();self.current_view()['fit_reference_enabled']=bool(checked);self.commit_view(before,'显示参考峰位',redraw=True);self.refresh_fit_workspace()

    def choose_reference_peaks(self):
        previous=self.current_view().get('fit_reference',{}).get('path','')
        path,_=QW.QFileDialog.getOpenFileName(self,'导入参考峰位',previous,rp.FILTER)
        if path:self.import_reference_peaks(path)

    def import_reference_peaks(self,path,mapping=None,sheet=0,matches=None,interactive=True):
        path=Path(path);choose=interactive and len(rp.sheets(path))>1
        if not choose:
            frame=rp.load(path,sheet);guess=mapping or rp.infer(frame);rows,_=rp.normalize(frame,guess);matched,issues=rp.match_conditions(rows,self.fit_members());matched=matches or matched;details=dict(mapping=guess,sheet=sheet,matches=matched)
            mismatch=rp.incompatible_condition(frame.columns[guess['condition']],self.fit_members())
            if mismatch and not interactive and matches is None:raise ValueError('参考条件的类型或单位不同，需要明确指定匹配；不自动换算单位。')
            choose=interactive and (guess.get('ambiguous') or issues or mismatch)
        if choose:
            from .reference_dialog import ReferenceImportDialog
            dialog=ReferenceImportDialog(path,self.fit_members(),self)
            if dialog.exec_()!=QW.QDialog.Accepted:return None
            bound,details=dialog.values()
        else:
            if issues and matches is None:raise ValueError('参考条件存在未匹配或一对多，请明确选择光谱。')
            bound=rp.bind_rows(rows,matched)
        payload=path.read_bytes();source_key=hashlib.sha256(payload).hexdigest()+path.suffix.lower();before=self.capture_view();self.project.sources[source_key]=payload
        self.current_view().update(fit_reference=dict(path=str(path),source_key=source_key,rows=bound,created=now(),**details),fit_reference_enabled=True)
        self.commit_view(before,'导入参考峰位',redraw=True);self.refresh_fit_workspace();return bound

    def fit_to_tracks(self):
        rows=[];spectra=self.fit_members()
        for sp in spectra:
            fit=self.latest_fit(sp)
            if not fit:continue
            for j,p in enumerate(fit['peaks']):
                seed=fit['options']['peaks'][j]
                for family in families(seed,j):rows.append((sp,p,family))
        if not rows:raise ValueError('请先完成拟合。')
        for family in sorted({r[2] for r in rows}):
            points={sp.id:dict(x=p['center'],y=p['height'],width=p['fwhm'],status='拟合待审核',step_id=sp.data.id) for sp,p,f in rows if f==family}
            self.project.tracks.append(dict(id=uid(),name=f'拟合峰 {family}',order=[s.id for s in spectra],points=points,visible=True,connect=True,symbol='o',locked=False,created=now(),source='fit'))
        self.mark_dirty('拟合峰位建立轨迹');self.refresh_tracks();self.set_stage('track')

    def draw(self,preserve=False):
        result=super().draw(preserve)
        if self._fitui_ready and self.stage=='fit' and not self._fit_drag:self.refresh_fit_workspace()
        return result

    def set_stage(self,stage,save=True):
        result=super().set_stage(stage,save)
        if self._fitui_ready:
            if stage=='fit':self.display_panel.hide();self.fit_choice.hide();self.fit_choice_label.hide()
            self.refresh_fit_workspace()
        return result

    def reset_workspace(self,*args,**kwargs):
        self.fit_past.clear();self.fit_future.clear();self._fit_selection=[];self._fit_anchor=None;self._fit_drag=None;self._fit_refresh_stamp=None
        result=super().reset_workspace(*args,**kwargs)
        if self._fitui_ready:
            model=self.project.settings.get('fit_default_model','Gaussian');self.model.setCurrentText('Voigt' if model=='Pseudo-Voigt' else model);self.refresh_fit_workspace()
        return result

    def closeEvent(self,event):
        result=super().closeEvent(event)
        if event.isAccepted():
            self._fitui_ready=False;self._fit_refreshing=True;self._fit_drag=None
            self.fit_grid.blockSignals(True)
            for control in self.fit_grid.findChildren(QW.QDoubleSpinBox):control.blockSignals(True)
            if self.worker:self.worker.wait(5000)
            if getattr(self,'_fit_draw_connection',None) is not None:self.plot.canvas.mpl_disconnect(self._fit_draw_connection);self._fit_draw_connection=None
        return result

    def set_mode(self,mode):
        was_correspondence=getattr(self,'mode','')=='fit_links'
        if self._fitui_ready and mode in ('fit_add','fit_background','fit_links') and self.mode==mode:mode='browse'
        if mode=='fit_background' and self._fitui_ready:self.fit_view('single')
        result=super().set_mode(mode)
        if self._fitui_ready:
            self.fit_anchor_button.setChecked(mode=='fit_background')
            if was_correspondence and mode!='fit_links':self._fit_drag=None
            self.fit_correspondence_button()
        return result

    def eventFilter(self,obj,event):
        if self._fitui_ready and self.stage=='fit' and event.type()==QC.QEvent.KeyPress and (obj is self.fit_grid or obj is self.plot.canvas):
            if event.key()==QC.Qt.Key_Delete and self.stage=='fit':
                if self.mode=='fit_background' and self._fit_anchor is not None:self.invoke(self.fit_delete_anchor)
                elif self._fit_selection:self.invoke(self.fit_delete_peaks)
                return True
            if event.key()==QC.Qt.Key_Escape:self._fit_selection=[];self._fit_anchor=None;self.set_mode('browse');self.draw(preserve=True);return True
        return super().eventFilter(obj,event)

    def fit_delete_anchor(self):
        sp=self.current();before=copy.deepcopy(sp.metadata.get('manual_baseline'));cfg=self.fit_config(sp)
        if len(cfg['anchors'])<=2:raise ValueError('背景至少保留两个锚点；可拖动它们或选择水平 / 无背景。')
        cfg['anchors'].pop(self._fit_anchor);cfg['confirmed']=False;sp.metadata['manual_baseline']=cfg;self._fit_anchor=None;self.fit_background_record(sp,before,'删除背景锚点')

    def render_fit_layers(self,ax,interactive=False):
        self._fit_draw_positions=[];self._fit_labels=[];self._fit_label_obstacles=[];self._fit_correspondence_artists=[]
        corrected=not self.fit_display.isChecked();positions={};fs=self.project.style['fontsize'];curve_styles=self.current_view().get('curves',{})
        for sp in self.visible:
            x,y=sp.data.x,sp.data.y;base=self.fit_baseline(sp,x);bg=np.zeros_like(x) if corrected else base;col=self.curve_color(sp)
            plotted=self.transform(sp,y-base if corrected else y);ax.plot(x,plotted,color=col,lw=self.project.style['linewidth'],label=self.project.group_name(sp)+' / '+sp.name,zorder=2)
            self._fit_label_obstacles.append(np.c_[x,plotted])
            if self.fit_show_background.isChecked():ax.plot(x,self.transform(sp,bg),color='#b38e45',lw=.85,ls='--',alpha=.65,zorder=1)
            result=self.latest_fit(sp)
            if result and self.fit_total.isChecked():
                xx=np.asarray(result['x']);total=np.asarray(result['fitted'])+(0 if corrected else np.asarray(result.get('manual_baseline',result['baseline'])));ax.plot(xx,self.transform(sp,total),color=col,lw=1.6,zorder=4)
            peaks=self.initial_peaks(sp);sum_values=np.zeros_like(x)
            for j,p in enumerate(peaks):
                values=profile(x,'Pseudo-Voigt' if self.model.currentText()=='Voigt' else self.model.currentText(),p['height'],p['center'],p['width'],p.get('eta',.5));sum_values+=values
                if self.fit_parts.isChecked():ax.plot(x,self.transform(sp,bg+values),color=color(p,j),lw=1.0,alpha=.85,zorder=3)
            for j,p in enumerate(peaks):
                cx=p['center'];bottom=float(np.interp(cx,x,bg));py=float(self.transform(sp,bottom+np.interp(cx,x,sum_values)));top=float(self.transform(sp,bottom+p['height']));half=float(self.transform(sp,bottom+p['height']/2));low=float(self.transform(sp,bottom));colp=color(p,j)
                ax.plot(cx,py,'o',ms=3.2,color=colp,zorder=9)
                label=ax.annotate(self.fit_row_label(sp,p,j),(cx,py),xytext=(0,5),textcoords='offset points',ha='center',va='bottom',fontsize=max(7,min(9,fs-2)),color=colp,zorder=12,clip_on=True)
                self._fit_labels.append(label);positions[(sp.id,p['id'])]=(cx,py)
                self._fit_draw_positions.append(dict(sid=sp.id,pid=p['id'],x=cx,y=py,top=top,base=low,half=half,width=p['width']))
                if p['id'] in self._fit_selection:
                    ax.plot([cx,cx],[low,top],color=colp,lw=.8,ls='--',zorder=7)
                    ax.plot([cx-p['width']/2,cx+p['width']/2],[half,half],color=colp,lw=.8,ls='--',zorder=7)
                    for hx,hy,key,filled in [(cx,top,'height',True),(cx-p['width']/2,half,'width',False),(cx+p['width']/2,half,'width',False)]:
                        if not p.get('lock_'+key):ax.plot(hx,hy,'o',ms=4.5,mfc=colp if filled else 'white',mec=colp,zorder=10)
            if self.mode=='fit_background' and sp.id==self.current_sid:
                cfg=self.fit_config(sp)
                if cfg['method']!='none':
                    for j,(xx,yy) in enumerate(cfg['anchors']):ax.plot(xx,float(self.transform(sp,yy)),'o',mfc='#f2d28e' if j==self._fit_anchor else 'white',mec='#ac8439',ms=5,zorder=11)
        if self.fit_links.isChecked():
            all_families=sorted({family for sp in self.visible for j,p in enumerate(self.initial_peaks(sp)) for family in families(p,j)})
            for family in all_families:
                values=[]
                for sp in self.visible:
                    found=next((p for j,p in enumerate(self.initial_peaks(sp)) if family in families(p,j)),None)
                    if found:values.append(positions[(sp.id,found['id'])])
                if values:
                    points=np.asarray(values);line,=ax.plot(points[:,0],points[:,1],color=PALETTE[(family-1)%len(PALETTE)] if self.fit_edit_links.isChecked() else '#a6b0a8',lw=1.7 if self._fit_link_family==family and self.fit_edit_links.isChecked() else 1.1 if self.fit_edit_links.isChecked() else .7,ls='--',alpha=.7 if self.fit_edit_links.isChecked() else .32,zorder=5,picker=7);self._fit_correspondence_artists.append((family,line))
        reference=self.current_view().get('fit_reference',{})
        if self.current_view().get('fit_reference_enabled'):
            visible={sp.id:sp for sp in self.visible};paths={}
            for row in reference.get('rows',[]):
                sp=visible.get(row['sid'])
                if not sp:continue
                x=row['x'];height=row.get('height')
                # A missing reference height changes only its display position:
                # sample the spectrum at X; never invent or store a measured height.
                y=float(np.interp(x,sp.data.x,sp.data.y)) if height is None else float(self.fit_baseline(sp,np.asarray(sp.data.x))[np.argmin(abs(sp.data.x-x))]+height)
                if corrected:y-=float(np.interp(x,sp.data.x,self.fit_baseline(sp,sp.data.x)))
                y=float(self.transform(sp,y));ax.plot(x,y,'o',mfc='none',mec='#527e8c',ms=5.7,mew=1.2,zorder=10);paths.setdefault(row['family'],{})[sp.id]=(x,y)
            for path in paths.values():
                points=np.asarray([path[sp.id] for sp in self.visible if sp.id in path])
                if len(points)>1:ax.plot(points[:,0],points[:,1],color='#527e8c',lw=.9,ls=':',alpha=.6,zorder=6)
        style=self.project.style;ax.set(xlabel=style['xlabel'],ylabel=style['ylabel'],title=style['title']);ax.tick_params(direction='in',top=True,right=True,labelsize=max(7,fs-1));ax.xaxis.label.set_size(fs);ax.yaxis.label.set_size(fs);ax.margins(x=.025,y=.12);self.handles=[]

    def fit_place_labels(self,event):
        if not self._fitui_ready or self.stage!='fit' or getattr(self,'_fit_label_busy',False):return
        self._fit_label_busy=True
        try:
            ax=self.plot.ax;trans=ax.transData;arrays=[trans.transform(points[np.isfinite(points).all(axis=1)]) for points in getattr(self,'_fit_label_obstacles',[])];points=np.concatenate(arrays) if arrays else np.empty((0,2));used=[];changed=False
            for label in getattr(self,'_fit_labels',[]):
                old=label.get_position();chosen=old
                for dy in (4,7,10,14,19,25):
                    success=False
                    for dx in (0,5,-5,9,-9,14,-14):
                        label.set_position((dx,dy));rect=label.get_window_extent(event.renderer).expanded(1.08,1.08)
                        collision=((points[:,0]>=rect.x0-1)&(points[:,0]<=rect.x1+1)&(points[:,1]>=rect.y0-1)&(points[:,1]<=rect.y1+1)).any()
                        if not collision and not any(rect.overlaps(other) for other in used) and ax.bbox.contains(rect.x0,rect.y0) and ax.bbox.contains(rect.x1,rect.y1):chosen=(dx,dy);used.append(rect);success=True;break
                    if success:break
                label.set_position(chosen);changed|=old!=chosen
            if changed:self.plot.canvas.draw_idle()
        finally:self._fit_label_busy=False

    def canvas_click(self,event):
        if not self._fitui_ready or self.stage!='fit' or self.mode not in ('browse','fit_add','fit_background','fit_links') or self.plot.toolbar.mode:return super().canvas_click(event)
        if getattr(event,'dblclick',False) and self.mode=='browse':return super().canvas_click(event)
        if event.button!=1 or event.inaxes is not self.plot.ax or event.xdata is None:return
        self.plot.canvas.setFocus();ax=self.plot.ax;pixel=np.asarray([event.x,event.y]);rows=getattr(self,'_fit_draw_positions',[])
        if self.mode=='fit_add':
            candidates=[]
            for sp in self.visible:
                valid=np.isfinite(sp.data.y);points=ax.transData.transform(np.c_[sp.data.x[valid],self.transform(sp,sp.data.y[valid]-(self.fit_baseline(sp,sp.data.x)[valid] if not self.fit_display.isChecked() else 0))]);candidates.append((np.min(np.linalg.norm(points-pixel,axis=1)),sp))
            if candidates:self.invoke(lambda:self.fit_add_peak(event.xdata,min(candidates,key=lambda pair:pair[0])[1]))
            return
        if self.mode=='fit_background':
            sp=self.current();before=copy.deepcopy(sp.metadata.get('manual_baseline'));cfg=self.fit_config(sp)
            if cfg['method']=='none':return
            distances=[np.linalg.norm(ax.transData.transform([x,float(self.transform(sp,y))])-pixel) for x,y in cfg['anchors']];index=int(np.argmin(distances))
            if distances[index]>10:
                x=float(event.xdata)
                if min(abs(p[0]-x) for p in cfg['anchors'])<max(np.ptp(sp.data.x)*1e-8,1e-12):return
                y=float((event.ydata-self.offsets.get(sp.id,0))*self.scales[sp.id][1]+self.scales[sp.id][0]);cfg['anchors'].append([x,y]);cfg['anchors'].sort();index=next(i for i,p in enumerate(cfg['anchors']) if p[0]==x)
            cfg['confirmed']=False;sp.metadata['manual_baseline']=cfg;self._fit_anchor=index;self._fit_drag=dict(kind='anchor',sid=sp.id,index=index,before=before);self.draw(preserve=True);return
        nearest=sorted(((np.linalg.norm(ax.transData.transform([r['x'],r['y']])-pixel),r) for r in rows),key=lambda pair:pair[0])
        if self.mode=='fit_links':
            if nearest and nearest[0][0]<12:
                row=nearest[0][1];sp,peak=self.fit_find(row['sid'],row['pid']);options=families(peak)
                family=self._fit_link_family if self._fit_link_family in options else options[0]
                if len(options)>1 and self._fit_link_family not in options:
                    chosen,ok=QW.QInputDialog.getItem(self,'选择对应峰序列','此位置共用的序号',[str(n) for n in options],editable=False)
                    if not ok:return
                    family=int(chosen)
                self._fit_link_family=family;self._fit_drag=dict(kind='link',source=row,family=family);self._fit_selection=[row['pid']]
            else:
                for family,line in self._fit_correspondence_artists:
                    if line.contains(event)[0]:self._fit_link_family=family;self.draw(preserve=True);break
            return
        hits=[]
        for row in rows:
            sp,p=self.fit_find(row['sid'],row['pid'])
            if not self.peak_selected(p):continue
            if p['id'] in self._fit_selection:
                for side in (-1,1):
                    distance=np.linalg.norm(ax.transData.transform([row['x']+side*row['width']/2,row['half']])-pixel)
                    if distance<9 and not p.get('lock_width'):hits.append((distance,row,'width'))
            distance=np.linalg.norm(ax.transData.transform([row['x'],row['top']])-pixel)
            if distance<9 and not p.get('lock_height'):hits.append((distance,row,'height'))
            low,high=ax.transData.transform([[row['x'],row['base']],[row['x'],row['top']]])
            if abs(pixel[0]-low[0])<7 and min(low[1],high[1])-5<=pixel[1]<=max(low[1],high[1])+5 and not p.get('lock_center'):hits.append((abs(pixel[0]-low[0])+2,row,'center'))
        if hits:
            _,row,key=min(hits,key=lambda hit:hit[0]);self._fit_selection=[row['pid']];self.current_sid=row['sid'];self._fit_drag=dict(kind='parameter',sid=row['sid'],pid=row['pid'],key=key,before=self.fit_snapshot());self.draw(preserve=True);return
        if nearest and nearest[0][0]<10:self._fit_selection=[nearest[0][1]['pid']];self.current_sid=nearest[0][1]['sid']
        else:self._fit_selection=[]
        self.draw(preserve=True)

    def canvas_motion(self,event):
        drag=self._fit_drag
        if not drag:return super().canvas_motion(event)
        if event.xdata is None or event.ydata is None:return
        sp=self.project.spectrum(drag.get('sid',drag.get('source',{}).get('sid')))
        if drag['kind']=='anchor':
            cfg=self.fit_config(sp);index=drag['index'];anchors=cfg['anchors'];lower=anchors[index-1][0]+1e-9 if index else float(sp.data.x[0]);upper=anchors[index+1][0]-1e-9 if index<len(anchors)-1 else float(sp.data.x[-1]);x=float(np.clip(event.xdata,lower,upper));y=float((event.ydata-self.offsets.get(sp.id,0))*self.scales[sp.id][1]+self.scales[sp.id][0]);anchors[index]=[x,y];cfg['confirmed']=False;sp.metadata['manual_baseline']=cfg
        elif drag['kind']=='parameter':
            sp,p=self.fit_find(drag['sid'],drag['pid']);key=drag['key']
            if key=='center':p[key]=float(np.clip(event.xdata,p['min'],p['max']))
            elif key=='width':p[key]=float(np.clip(2*abs(event.xdata-p['center']),p['wmin'],p['wmax']))
            else:
                base=0 if not self.fit_display.isChecked() else float(np.interp(p['center'],sp.data.x,self.fit_baseline(sp,sp.data.x)));p[key]=max(1e-12,float((event.ydata-self.offsets.get(sp.id,0))*self.scales[sp.id][1]+self.scales[sp.id][0]-base))
        self.draw(preserve=True)

    def canvas_release(self,event):
        drag=self._fit_drag
        if not drag:return super().canvas_release(event)
        self._fit_drag=None
        if drag['kind']=='anchor':self.fit_background_record(self.project.spectrum(drag['sid']),drag['before'],'添加 / 调整背景锚点')
        elif drag['kind']=='parameter':
            sp=self.project.spectrum(drag['sid']);sp.metadata['fit_revision']=sp.metadata.get('fit_revision',0)+1;self.fit_record(drag['before'],'拖动峰参数')
        elif event.x is not None and event.y is not None:
            source=drag['source'];pixel=np.asarray([event.x,event.y]);candidates=[(np.linalg.norm(self.plot.ax.transData.transform([r['x'],r['y']])-pixel),r) for r in self._fit_draw_positions if r['sid']==source['sid'] and r['pid']!=source['pid']]
            if candidates:
                distance,target=min(candidates,key=lambda pair:pair[0])
                if distance<18:
                    sp,a=self.fit_find(source['sid'],source['pid']);_,b=self.fit_find(target['sid'],target['pid']);before=self.fit_snapshot();peaks=self.initial_peaks(sp)
                    for j,p in enumerate(peaks):p.setdefault('fit_families',[j+1])
                    family=drag['family'];a['fit_families']=[n for n in families(a) if n!=family]
                    if not a['fit_families']:a['fit_families']=[max(n for s,p,j,i in self.fit_rows() for n in families(p,j))+1]
                    if family not in families(b):b.setdefault('fit_families',list(families(b))).append(family)
                    self.fit_sync_families(sp);self._fit_selection=[b['id']];self.fit_record(before,'编辑同谱对应峰序列')
        self.refresh_fit_workspace();self.draw(preserve=True)
