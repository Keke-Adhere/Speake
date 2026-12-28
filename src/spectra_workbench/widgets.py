from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
from .ui_layout import AdaptiveDialog, scrollable, plot_scroll,protect_vertical_layout
from PyQt5 import QtCore as QC, QtWidgets as QW
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT

from .core import fit_pv, json_ready, uid, now
from .dataio import read_table, numbers
from .plot_navigation import SpectraToolbar, adapt_axis, adapt_figure, visible_values


class ActionButton(QW.QPushButton):
    def event(self,event):
        result=super().event(event)
        if event.type() in (QC.QEvent.Polish,QC.QEvent.StyleChange,QC.QEvent.FontChange):
            QC.QTimer.singleShot(0,self.protect_height)
        return result

    def protect_height(self):
        self.setMinimumHeight(self.sizeHint().height())


def button(text, callback, primary=False):
    b = ActionButton(text)
    b.setAutoDefault(False)
    b.setSizePolicy(QW.QSizePolicy.Preferred,QW.QSizePolicy.Fixed)
    def invoke():
        try:
            callback()
        except Exception as e:
            QW.QMessageBox.warning(b.window(), '操作未完成', str(e))
    b.clicked.connect(lambda checked=False: invoke())
    if primary:
        b.setProperty('primary', True)
    b.ensurePolished();b.protect_height()
    return b


def note(text):
    w = QW.QLabel(text)
    w.setWordWrap(True)
    w.setProperty('note', True)
    return w


def help_button(parent,title,html):
    control=QW.QToolButton(parent);control.setText('?');control.setFixedSize(28,28);control.setToolTip(title)
    control.setStyleSheet('QToolButton {border:1px solid #8D99A7;border-radius:13px;font-weight:bold;font-size:15px;padding:0;} QToolButton:hover {background:#526675;}')
    def show():
        dialog=AdaptiveDialog(parent);dialog.setWindowTitle(title);dialog.resize(700,570);layout=QW.QVBoxLayout(dialog)
        view=QW.QTextBrowser();view.setHtml(html);view.setOpenExternalLinks(True);view.setMinimumHeight(180);layout.addWidget(view,1);layout.addWidget(button('关闭提示',dialog.accept));dialog.exec_()
    control.clicked.connect(show);return control


def spin(value, low=-1e9, high=1e9, decimals=4):
    w = QW.QDoubleSpinBox()
    w.setDecimals(decimals); w.setRange(low, high); w.setValue(value)
    w.setKeyboardTracking(False)
    return w


class LayoutSafeTable(QW.QTableWidget):
    def __init__(self,rows,columns):
        super().__init__(rows,columns);self._container_timer=QC.QTimer(self);self._container_timer.setSingleShot(True);self._container_timer.timeout.connect(self.protect_containers)
    def event(self,event):
        result=super().event(event)
        if hasattr(self,'_container_timer') and event.type() in (QC.QEvent.ParentChange,QC.QEvent.Show,QC.QEvent.FontChange,QC.QEvent.StyleChange):self._container_timer.start(0)
        return result
    def protect_containers(self):
        parent=self.parentWidget()
        while parent is not None and not isinstance(parent,(QW.QAbstractScrollArea,QW.QSplitter,QW.QTabWidget,QW.QStackedWidget,QW.QDialog,QW.QMainWindow)):
            if parent.layout():protect_vertical_layout(parent)
            parent=parent.parentWidget()


def table(headers, rows=0):
    w = LayoutSafeTable(rows, len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.horizontalHeader().setSectionResizeMode(QW.QHeaderView.ResizeToContents)
    w.horizontalHeader().setStretchLastSection(True)
    w.setAlternatingRowColors(True)
    w.setSelectionBehavior(QW.QAbstractItemView.SelectRows)
    return w


def fill_table(widget, rows):
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            text = '' if val is None else f'{val:.7g}' if isinstance(val, (float, np.floating)) else str(val)
            item = QW.QTableWidgetItem(text)
            item.setFlags(item.flags() & ~QC.Qt.ItemIsEditable)
            widget.setItem(i, j, item)


class PlotWidget(QW.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.figure = Figure(figsize=(7.2, 5), layout='constrained', facecolor='white')
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumSize(240,260)
        self.setMinimumHeight(310)
        self.ax = self.figure.add_subplot(111)
        self.toolbar = SpectraToolbar(self.canvas, self)
        self.toolbar.setObjectName('plotToolbar')
        layout = QW.QVBoxLayout(self); layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.toolbar)
        self.zoom_direction=QW.QComboBox(self);self.zoom_direction.addItem('XY','xy');self.zoom_direction.addItem('X','x');self.zoom_direction.addItem('Y','y');self.zoom_direction.hide()
        self.zoom_direction.currentIndexChanged.connect(self.toolbar.sync_direction)
        layout.addWidget(self.canvas,1)
        self.wheel_enabled=False
        self.canvas.mpl_connect('scroll_event',self.wheel)
        self.canvas.mpl_connect('resize_event',self.resize_message)

    def adapt(self,target):
        self.toolbar.push_current()
        adapt_figure(self.figure,target)
        self.toolbar.push_current();self.canvas.draw_idle()

    def reset_all(self):
        self.toolbar.push_current()
        adapt_figure(self.figure,'x',False);adapt_figure(self.figure,'y',False)
        self.toolbar.push_current();self.canvas.draw_idle()

    def wheel(self,event):
        return

    def zoom_wheel(self,event):
        return
        ax=event.inaxes
        if ax not in self.figure.axes or event.xdata is None or event.ydata is None:return
        factor=.8 if event.button=='up' else 1.25
        mode=self.zoom_direction.currentData()
        self.toolbar.push_current()
        for target,anchor in [('x',event.xdata),('y',event.ydata)]:
            if mode!='xy' and mode!=target:continue
            get,setter=(ax.get_xlim,ax.set_xlim) if target=='x' else (ax.get_ylim,ax.set_ylim)
            limits=np.asarray(get());scale=ax.get_xscale() if target=='x' else ax.get_yscale()
            if scale=='log' and anchor>0:setter(np.exp(np.log(anchor)+(np.log(limits)-np.log(anchor))*factor))
            else:setter(anchor+(limits-anchor)*factor)
        if mode!='xy':adapt_axis(ax,'y' if mode=='x' else 'x')
        if event.button!='up':
            targets=('x','y') if mode=='xy' else (mode,)
            covered=[]
            for target in targets:
                values=visible_values(ax,target,False)
                limits=sorted(ax.get_xlim() if target=='x' else ax.get_ylim())
                covered.append(bool(len(values) and limits[0]<=values.min() and limits[1]>=values.max()))
            if all(covered):
                for target in targets:adapt_axis(ax,target,False)
                if mode!='xy':adapt_axis(ax,'y' if mode=='x' else 'x')
        self.toolbar.push_current();self.canvas.draw_idle()

    def message(self,title,subtitle,detail):
        self.ax.set_axis_off()
        self._message=[self.ax.text(.5,y,text,ha='center',va='center',transform=self.ax.transAxes,color=color,in_layout=False)
                       for y,text,color in [(.72,title,'#303640'),(.46,subtitle,'#68727f'),(.22,detail,'#68727f')]]
        self.resize_message()

    def resize_message(self,*args):
        if not getattr(self,'_message',None) or self._message[0] not in self.ax.texts:return
        width=self.figure.bbox.width/self.figure.dpi*72
        height=self.figure.bbox.height/self.figure.dpi*72
        for i,artist in enumerate(self._message):
            size=max(6,min(15 if i==0 else 10,width/max(1,len(artist.get_text()))*.82,height*.12))
            artist.set_fontsize(size)


class ImportDialog(AdaptiveDialog):
    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.setWindowTitle('导入预览 · 同一列规则应用到所选文件')
        self.resize(830, 560)
        self.paths = paths
        self.frame = None
        layout = QW.QVBoxLayout(self)
        layout.addWidget(note(f'已选择 {len(paths)} 个文件。预览第一个文件；列编号规则应用到全部文件。原文件内容将内嵌到项目中。'))
        form = QW.QFormLayout()
        self.sheet = QW.QComboBox()
        if Path(paths[0]).suffix.lower() in ('.xlsx','.xlsm'):
            with pd.ExcelFile(paths[0], engine='openpyxl') as book:
                self.sheet.addItems(book.sheet_names)
        else:
            self.sheet.addItem('文本数据')
        self.mode = QW.QComboBox(); self.mode.addItems(['共用 X：一列 X，多列 Y','成对 XY：X₁ Y₁ X₂ Y₂ …'])
        self.xcol = QW.QComboBox()
        self.ycols = QW.QLineEdit(); self.ycols.setPlaceholderText('例如 2,3,4；留空导入 X 之外所有列')
        self.duplicates = QW.QComboBox(); self.duplicates.addItems(['遇到重复 X 停止并提示','同一 X 的 Y 取均值（明确合并）'])
        form.addRow('工作表',self.sheet); form.addRow('布局',self.mode); form.addRow('X 列', self.xcol)
        form.addRow('Y 列编号（从 1 起）', self.ycols); form.addRow('重复 X', self.duplicates)
        layout.addLayout(form)
        self.preview = table([]); layout.addWidget(self.preview)
        self.summary = note(''); layout.addWidget(self.summary)
        buttons = QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.sheet.currentIndexChanged.connect(self.reload)
        self.reload()

    def reload(self):
        try:
            self.frame = read_table(self.paths[0], self.sheet.currentIndex())
            self.xcol.clear(); self.xcol.addItems([f'{i+1} · {c}' for i,c in enumerate(self.frame.columns)])
            self.preview.setColumnCount(self.frame.shape[1]); self.preview.setHorizontalHeaderLabels([str(c) for c in self.frame.columns])
            fill_table(self.preview, self.frame.head(30).where(pd.notna(self.frame), None).values.tolist())
            self.summary.setText(f'{len(self.frame)} 行 × {self.frame.shape[1]} 列。导入时排序 X；缺失/非数值行会报告，原文件保留。')
        except Exception as e:
            self.summary.setText(str(e)); self.frame = None

    def options(self):
        raw = numbers(self.ycols.text())
        if any(v != int(v) or v < 1 or v > self.frame.shape[1] for v in raw):
            raise ValueError('Y 列编号须为有效整数。')
        return dict(xcol=self.xcol.currentIndex(), ycols=[int(v)-1 for v in raw] if raw else None,
                    paired=self.mode.currentIndex() == 1, duplicate='mean' if self.duplicates.currentIndex() else 'error',
                    sheet=self.sheet.currentIndex())

    def validate(self):
        try:
            if self.frame is None:
                raise ValueError('请先选取有效的数据表。')
            self.options(); self.accept()
        except Exception as e:
            QW.QMessageBox.warning(self, '导入设置', str(e))


class PeakEditor(AdaptiveDialog):
    HEADERS = ['峰位','峰高','FWHM','峰位下限','峰位上限','宽度下限','宽度上限','η','锁峰位','锁峰宽','锁峰高']
    KEYS = ['center','height','width','min','max','wmin','wmax','eta']

    def __init__(self, peaks, parent=None):
        super().__init__(parent)
        self.setWindowTitle('逐峰参数与约束'); self.resize(1120, 430)
        layout=QW.QVBoxLayout(self)
        layout.addWidget(note('峰高为相对背景的高度，宽度为 FWHM，单位与 X 相同。η 仅用于伪 Voigt；0 为高斯，1 为洛伦兹。锁定值不参与优化。'))
        self.grid = table(self.HEADERS, len(peaks)); self.grid.setSelectionBehavior(QW.QAbstractItemView.SelectItems)
        for i, peak in enumerate(peaks):
            for j,k in enumerate(self.KEYS):
                self.grid.setItem(i,j,QW.QTableWidgetItem(f'{peak[k]:.8g}'))
            self.grid.item(i,0).setData(QC.Qt.UserRole,dict(id=peak.get('id'),track_id=peak.get('track_id')))
            for j,k in enumerate(('center','width','height'),8):
                item=QW.QTableWidgetItem(); item.setFlags(QC.Qt.ItemIsEnabled|QC.Qt.ItemIsUserCheckable)
                item.setCheckState(QC.Qt.Checked if peak.get('lock_'+k) else QC.Qt.Unchecked)
                self.grid.setItem(i,j,item)
        layout.addWidget(self.grid)
        layout.addWidget(button('移除所选峰',self.remove_rows))
        bb=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.validate); bb.rejected.connect(self.reject); layout.addWidget(bb)

    def remove_rows(self):
        for row in sorted({i.row() for i in self.grid.selectedIndexes()}, reverse=True):
            self.grid.removeRow(row)

    def values(self):
        peaks=[]
        for i in range(self.grid.rowCount()):
            row={k:float(self.grid.item(i,j).text()) for j,k in enumerate(self.KEYS)}
            if not np.all(np.isfinite(list(row.values()))):
                raise ValueError('参数不能包含 NaN 或无穷值。')
            row.update(self.grid.item(i,0).data(QC.Qt.UserRole) or {})
            for j,k in enumerate(('center','width','height'),8):
                row['lock_'+k]=self.grid.item(i,j).checkState()==QC.Qt.Checked
            peaks.append(row)
        return peaks

    def validate(self):
        try:
            self.values(); self.accept()
        except Exception as e:
            QW.QMessageBox.warning(self,'参数错误',str(e))


class AnalysisDialog(AdaptiveDialog):
    def __init__(self, project, mode='PV', parent=None):
        super().__init__(parent)
        self.project, self.mode, self.result = project, mode, None
        self.input_table=None;self._loading_values=False
        self.setWindowTitle('P–V 状态方程' if mode=='PV' else '通用曲线拟合')
        self.resize(1040,700)
        root=QW.QHBoxLayout(self);controls=QW.QWidget();left=QW.QVBoxLayout(controls)
        self.controls_scroll=scrollable(controls,'curveControlsScroll');self.controls_scroll.setMinimumWidth(270);self.controls_scroll.setMaximumWidth(430);root.addWidget(self.controls_scroll,1)
        self.plot=PlotWidget();self.plot_view=plot_scroll(self.plot,'curvePlotViewport');root.addWidget(self.plot_view,2)
        left.addWidget(note('P–V：第 1 列压力 P（GPa），第 2 列体积 V。V₀ 须明确指定；若输入 V/V₀，则设置 V₀=1。' if mode=='PV' else '第 1 列 X，第 2 列 Y。支持编辑表格或导入列映射。'))
        left.addWidget(button('从项目数据选择 / 计算列…',self.import_project_data,True))
        left.addWidget(button('从 CSV / Excel 导入 / 计算…',self.import_data))
        self.data=table(['P (GPa)','V'] if mode=='PV' else ['X','Y'],12)
        self.data.setMinimumHeight(160);self.data.setMaximumHeight(320);left.addWidget(self.data,1)
        left.addWidget(button('添加一行', lambda:self.data.insertRow(self.data.rowCount())))
        form=QW.QFormLayout()
        self.model=QW.QComboBox(); self.model.addItems(['BM3：B₀、B′','BM2：固定 B′=4'] if mode=='PV' else ['线性（1 阶）','二次多项式','三次多项式'])
        form.addRow('模型',self.model)
        self.v0=spin(1.,1e-10,1e10,8); self.free=QW.QCheckBox('同时拟合 V₀（此值作为初值）')
        if mode=='PV':
            form.addRow('V₀',self.v0); form.addRow(self.free)
        left.addLayout(form)
        left.addWidget(button('拟合并预览',self.fit,True))
        self.report=QW.QTextEdit(); self.report.setReadOnly(True); self.report.setMaximumHeight(150); left.addWidget(self.report)
        left.addWidget(button('保存结果到当前项目',self.commit))
        left.addWidget(button('导出图形…',self.export_figure))
        self.data.itemChanged.connect(self.data_edited)
        self.model.currentIndexChanged.connect(self.invalidate); self.v0.valueChanged.connect(self.invalidate); self.free.toggled.connect(self.invalidate)

    def invalidate(self):
        self.result=None; self.report.setPlainText('数据或模型已改变，请重新拟合。')
        self.plot.toolbar.update();ax=self.plot.ax;ax.clear()
        rows=[]
        for i in range(self.data.rowCount()):
            try:row=[float(self.data.item(i,j).text()) for j in (0,1)]
            except (ValueError,AttributeError):continue
            if np.isfinite(row).all():rows.append(row)
        if rows:
            values=np.asarray(rows)
            if self.mode=='PV':ax.scatter(values[:,1],values[:,0],s=20,color='#2864AE');ax.set(xlabel='Volume',ylabel='Pressure (GPa)')
            else:ax.scatter(values[:,0],values[:,1],s=20,color='#2864AE');ax.set(xlabel='X',ylabel='Y')
        self.plot.canvas.draw_idle()

    def data_edited(self,*args):
        if self._loading_values:return
        if self.input_table:self.input_table['manual_edits_after_import']=True
        self.invalidate()

    def import_project_data(self,path=None):
        from .project_data_dialog import ProjectDataDialog
        dialog=ProjectDataDialog(self.project,self,select_xy=True,path=path,target=self.mode)
        if dialog.exec_()==QW.QDialog.Accepted:
            selection=copy.deepcopy(dialog.selection);values=selection.pop('values')
            self.load_values(values,selection)

    def import_data(self):
        from .mapping_editor import MAPPING_FILES
        path,_=QW.QFileDialog.getOpenFileName(self,'导入数据表','',MAPPING_FILES)
        if path:self.import_project_data(path)

    def load_values(self,values,metadata=None):
        values=np.asarray(values,dtype=float)
        if values.ndim!=2 or values.shape[1]!=2:raise ValueError('需要两列 X / Y 数据。')
        self._loading_values=True
        self.data.setRowCount(len(values))
        for i,row in enumerate(values):
            for j,value in enumerate(row):self.data.setItem(i,j,QW.QTableWidgetItem(str(value)))
        self._loading_values=False;self.input_table=copy.deepcopy(metadata or {});self.invalidate()
        self.report.setPlainText(f'已接入 {len(values)} 行，跳过 {self.input_table.get("skipped",0)} 行。来源：{self.input_table.get("table_name","项目共享数据")}。可以继续编辑后拟合。')

    def fit(self):
        try:
            rows=[]
            for i in range(self.data.rowCount()):
                cells=[self.data.item(i,j).text().strip() if self.data.item(i,j) else '' for j in (0,1)]
                if not any(cells):continue
                if not all(cells):raise ValueError(f'第 {i+1} 行缺少数值。')
                rows.append(list(map(float,cells)))
            values=np.asarray(rows,float)
            if values.ndim!=2 or len(values)<5 or not np.isfinite(values).all():raise ValueError('至少需要 5 对有效数据。')
            ax=self.plot.ax; ax.clear()
            if self.mode=='PV':
                self.result=fit_pv(values[:,1],values[:,0],self.v0.value(),3 if self.model.currentIndex()==0 else 2,self.free.isChecked())
                r=self.result
                ax.scatter(r['volume'],r['pressure'],color='#DC6257',label='Data',s=22)
                ax.plot(r['curve_v'],r['curve_p'],color='#2864AE',label=r['model'])
                ax.set(xlabel='Volume' if self.v0.value()!=1 else 'Volume / V₀',ylabel='Pressure (GPa)')
                self.report.setPlainText('\n'.join(f'{k} = {v:.7g}  ± {r["standard_errors"].get(k,"固定/不可用")}' for k,v in r['params'].items())+f'\nRMSE = {r["rmse"]:.6g}\n'+'\n'.join(r['warnings']))
            else:
                x,y=values.T; degree=self.model.currentIndex()+1
                if len(np.unique(x))<=degree:raise ValueError('不同 X 的数量不足。')
                poly=np.polynomial.Polynomial.fit(x,y,degree)
                fitted=poly(x); xx=np.linspace(x.min(),x.max(),500)
                self.result=json_ready(dict(id=uid(),kind='polynomial',created=now(),degree=degree,x=x,y=y,fitted=fitted,
                                            residual=y-fitted,coefficients_ascending=poly.convert().coef,curve_x=xx,curve_y=poly(xx)))
                ax.scatter(x,y,s=22,color='#DC6257'); ax.plot(xx,poly(xx),color='#2864AE'); ax.set(xlabel='X',ylabel='Y')
                self.report.setPlainText('多项式系数（从常数项起）：\n'+str(self.result['coefficients_ascending']))
            self.result['input_table']=copy.deepcopy(self.input_table)
            self.plot.toolbar.update();ax.tick_params(direction='in',top=True,right=True); self.plot.canvas.draw_idle()
        except Exception as e:
            self.result=None; QW.QMessageBox.warning(self,'拟合失败',str(e))

    def commit(self):
        if self.result is None:
            QW.QMessageBox.information(self,'尚无结果','请先拟合数据。'); return
        if not any(r['id']==self.result['id'] for r in self.project.analyses):
            self.project.analyses.append(copy.deepcopy(self.result)); self.project.record('保存曲线分析',result_id=self.result['id'])
        self.accept()

    def export_figure(self):
        if self.result is None:return
        path,_=QW.QFileDialog.getSaveFileName(self,'导出图形','PV.png' if self.mode=='PV' else 'curve.png','PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;TIFF (*.tiff)')
        if path:
            try:self.plot.figure.savefig(path,dpi=600,bbox_inches='tight')
            except Exception as e:QW.QMessageBox.warning(self,'导出失败',str(e))


class BatchWorker(QC.QThread):
    progress=QC.pyqtSignal(int,str)
    completed=QC.pyqtSignal(object,object,bool)

    def __init__(self,jobs,function):
        super().__init__(); self.jobs=jobs; self.function=function

    def run(self):
        results,errors=[],[]
        for i,job in enumerate(self.jobs):
            if self.isInterruptionRequested():break
            try:results.append((job[0],self.function(job)))
            except Exception as e:errors.append((job[0],str(e)))
            self.progress.emit(int((i+1)/len(self.jobs)*100),str(job[0]))
        self.completed.emit(results,errors,self.isInterruptionRequested())
