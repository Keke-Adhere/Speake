import copy
import hashlib
import io
import csv
import json
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from .core import now
from .mapping_editor import read_mapping_book, MAPPING_FILES
from .shared_data import project_tables, frame_from_table, table_record, calculate_column, filter_rows, xy_values
from .ui_layout import AdaptiveDialog, scrollable, plot_scroll
from .widgets import PlotWidget, button, note, table

TABLE_FILES=MAPPING_FILES.replace('*.txt','*.txt *.dat *.xy *.xye')


class DataGrid(QW.QTableWidget):
    def keyPressEvent(self,event):
        if event.matches(QG.QKeySequence.Paste):
            rows=list(csv.reader(io.StringIO(QW.QApplication.clipboard().text()),delimiter='\t'))
            start_row,start_col=max(0,self.currentRow()),max(0,self.currentColumn())
            for i,row in enumerate(rows):
                for j,value in enumerate(row):
                    if start_row+i<self.rowCount() and start_col+j<self.columnCount():self.setItem(start_row+i,start_col+j,QW.QTableWidgetItem(value))
            return
        if event.matches(QG.QKeySequence.Copy) and self.selectedRanges():
            area=self.selectedRanges()[0]
            text='\n'.join('\t'.join(self.item(i,j).text() if self.item(i,j) else '' for j in range(area.leftColumn(),area.rightColumn()+1)) for i in range(area.topRow(),area.bottomRow()+1))
            QW.QApplication.clipboard().setText(text);return
        if event.key()==QC.Qt.Key_Delete:
            for index in self.selectedIndexes():self.setItem(index.row(),index.column(),QW.QTableWidgetItem(''))
            return
        super().keyPressEvent(event)


class ProjectDataDialog(AdaptiveDialog):
    committed=QC.pyqtSignal()

    def __init__(self,project,parent=None,select_xy=False,path=None,target='通用曲线'):
        super().__init__(parent)
        self.project=project;self.select_xy=select_xy;self.target=target
        self.catalog=project_tables(project);self.frame=pd.DataFrame();self.steps=[];self.source={};self.grid_dirty=False;self.loading=False
        self.external_books=None;self.external_path=None;self.external_bytes=None;self.selection=None;self.saved=False
        self.setWindowTitle('项目数据共享 · 选择 / 计算列 / 筛选行');self.resize(1230,850)
        root=QW.QVBoxLayout(self);root.addWidget(note('从项目内的数据直接继续处理，或导入外部表。每次保存都会建立新快照，包含来源、各步数据和公式。'))
        splitter=QW.QSplitter();root.addWidget(splitter,1)
        controls=QW.QWidget();left=QW.QVBoxLayout(controls)
        self.source_choice=QW.QComboBox()
        for item in self.catalog:self.source_choice.addItem(item['name'],item['id'])
        left.addWidget(QW.QLabel('选择项目内数据'));left.addWidget(self.source_choice)
        left.addWidget(button('从 CSV / Excel 导入…',self.import_external))
        self.external_options=QW.QGroupBox('外部表设置');form=QW.QFormLayout(self.external_options)
        self.sheet=QW.QComboBox();self.header=QW.QCheckBox('首行为列名')
        form.addRow('工作表',self.sheet);form.addRow(self.header);left.addWidget(self.external_options);self.external_options.hide()
        self.name=QW.QLineEdit();self.name.setPlaceholderText('保存到项目时的数据表名称');left.addWidget(self.name)
        calculation=QW.QGroupBox('新增计算列');cl=QW.QVBoxLayout(calculation)
        self.column_name=QW.QLineEdit();self.column_name.setPlaceholderText('新列名称，例如 V 或归一化峰强')
        self.expression=QW.QLineEdit();self.expression.setPlaceholderText('col("Intensity1") / sum(col("Intensity1"))')
        cl.addWidget(self.column_name);cl.addWidget(self.expression);cl.addWidget(button('计算并新增列',self.calculate,True))
        self.insert_column=QW.QComboBox();cl.addWidget(self.insert_column);cl.addWidget(button('插入列引用',self.insert_reference))
        cl.addWidget(note('用 col("列名") 或 c1、c2 引用数值列；支持 + − * /、幂 ** 或 ^，sqrt、abs、log、log10、exp、sin、cos、mean、sum、std、minimum、maximum、where 等。row 为行序号，pi 为圆周率。'))
        left.addWidget(calculation)
        filtering=QW.QGroupBox('保留符合条件的行');fl=QW.QVBoxLayout(filtering)
        self.condition=QW.QLineEdit();self.condition.setPlaceholderText('col("压力") >= 10')
        fl.addWidget(self.condition);fl.addWidget(button('应用行筛选',self.filter_rows));fl.addWidget(note('文字筛选：text("项目名称") == "000207"。多个条件可用 and / or；缺失值不会自动补齐。'));left.addWidget(filtering)
        left.addWidget(button('撤销这一步表格操作',self.undo_step))
        mapping=QW.QGroupBox('选择 X / Y');ml=QW.QFormLayout(mapping)
        self.x_column=QW.QComboBox();self.y_column=QW.QComboBox()
        ml.addRow('压力 P' if target=='PV' else 'X 列',self.x_column);ml.addRow('体积 V' if target=='PV' else 'Y 列',self.y_column)
        self.skip_invalid=QW.QCheckBox('使用时跳过缺失或非数值 X/Y');self.skip_invalid.setChecked(True);ml.addRow(self.skip_invalid)
        ml.addRow(button('绘图预览',self.preview_plot));left.addWidget(mapping)
        if target=='PV':left.addWidget(note('P–V 需要压力与体积（或 V/V₀）列。峰位到体积的换算公式及单位请自行确认后填写，不自动把峰位当作体积。'))
        left.addWidget(button('保存共享表到当前项目',self.save_table,True))
        if select_xy:left.addWidget(button('使用所选 X / Y 继续',self.use_xy,True))
        else:
            left.addWidget(button('所选 X/Y → P–V 拟合…',lambda:self.send_to_analysis('PV')))
            left.addWidget(button('所选 X/Y → 通用曲线…',lambda:self.send_to_analysis('polynomial')))
        left.addStretch();area=scrollable(controls,'projectDataControls');area.setMinimumWidth(280);area.setMaximumWidth(420);splitter.addWidget(area)
        self.tabs=QW.QTabWidget();splitter.addWidget(self.tabs);splitter.setStretchFactor(1,1);splitter.setSizes([340,880])
        self.grid=DataGrid();self.grid.setAlternatingRowColors(True);self.grid.horizontalHeader().setSectionResizeMode(QW.QHeaderView.ResizeToContents)
        self.tabs.addTab(self.grid,'数据表 · 可双击编辑')
        self.plot=PlotWidget();self.plot_view=plot_scroll(self.plot,'projectDataPlotViewport');self.tabs.addTab(self.plot_view,'XY 预览')
        self.message=note('');root.addWidget(self.message)
        self.source_choice.currentIndexChanged.connect(self.load_source)
        self.sheet.currentIndexChanged.connect(self.load_external_sheet);self.header.toggled.connect(self.load_external_sheet)
        self.grid.itemChanged.connect(self.cell_changed)
        if path:self.import_external(path)
        elif self.catalog:self.load_source()
        else:self.message.setText('项目内暂时没有可用表格，请先导入外部文件或在 Dioptas 等模块生成数据。')

    def cell_changed(self,*args):
        if not self.loading:self.grid_dirty=True

    def snapshot_step(self,label,**parameters):
        step=table_record(label,self.frame);step.update(label=label,parameters=parameters,time=now());self.steps.append(step)

    def load_source(self,*args):
        index=self.source_choice.currentIndex()
        if not 0<=index<len(self.catalog):return
        item=self.catalog[index];self.external_options.hide();self.external_bytes=None
        self.frame=frame_from_table(item);self.source=dict(kind='project',table_id=item['id'],name=item['name'],details=copy.deepcopy(item.get('source',{})))
        self.steps=copy.deepcopy(item.get('steps',[]));self.snapshot_step('选择项目数据',source=copy.deepcopy(self.source))
        self.name.setText(item['name'].replace(' / ','_')+'_计算表');self.refresh()

    def import_external(self,path=None):
        if not path:
            path,_=QW.QFileDialog.getOpenFileName(self,'导入数据表','',TABLE_FILES)
        if not path:return
        self.external_books=read_mapping_book(path);self.external_path=Path(path);self.external_bytes=self.external_path.read_bytes()
        self.external_options.show();self.sheet.blockSignals(True);self.sheet.clear();self.sheet.addItems(list(self.external_books));self.sheet.blockSignals(False)
        rows=next(iter(self.external_books.values()),[])
        first=rows[0] if rows else []
        numeric=sum(pd.notna(pd.to_numeric(value,errors='coerce')) for value in first)
        self.header.blockSignals(True);self.header.setChecked(bool(first) and numeric<len(first)/2);self.header.blockSignals(False)
        self.name.setText(self.external_path.stem+'_计算表');self.load_external_sheet()

    def load_external_sheet(self,*args):
        if not self.external_books:return
        rows=copy.deepcopy(self.external_books.get(self.sheet.currentText(),[]));count=max((len(r) for r in rows),default=0)
        columns=[str(rows[0][i]).strip() if self.header.isChecked() and rows and i<len(rows[0]) and str(rows[0][i]).strip() else f'列{i+1}' for i in range(count)]
        unique=[]
        for column in columns:
            candidate=column;index=2
            while candidate in unique:candidate=f'{column}_{index}';index+=1
            unique.append(candidate)
        self.frame=pd.DataFrame(rows[1:] if self.header.isChecked() else rows).reindex(columns=range(count));self.frame.columns=unique
        self.source=dict(kind='external',filename=self.external_path.name,sha256=hashlib.sha256(self.external_bytes).hexdigest(),sheet=self.sheet.currentText(),header=self.header.isChecked())
        self.steps=[];self.snapshot_step('导入外部表',source=copy.deepcopy(self.source));self.refresh()

    def refresh(self):
        self.loading=True;self.grid.setColumnCount(len(self.frame.columns));self.grid.setHorizontalHeaderLabels([f'c{i+1} · {name}' for i,name in enumerate(self.frame.columns)])
        preview=self.frame.iloc[:5000];self.grid.setRowCount(len(preview))
        for i,row in enumerate(preview.itertuples(index=False,name=None)):
            for j,value in enumerate(row):self.grid.setItem(i,j,QW.QTableWidgetItem('' if pd.isna(value) else str(value)))
        previous=(self.x_column.currentText(),self.y_column.currentText())
        self.insert_column.clear();self.insert_column.addItems(list(map(str,self.frame.columns)))
        for combo in (self.x_column,self.y_column):combo.clear();combo.addItems(list(map(str,self.frame.columns)))
        for combo,value in zip((self.x_column,self.y_column),previous):
            if combo.findText(value)>=0:combo.setCurrentText(value)
        if self.y_column.count()>1 and self.x_column.currentIndex()==self.y_column.currentIndex():self.y_column.setCurrentIndex(1)
        for label in ('压力','实验条件','压力 (GPa)','X','x'):
            if label in self.frame.columns:self.x_column.setCurrentText(label);break
        if self.target=='PV':
            candidates=[c for c in ('体积','V','Volume','volume','V/V0','V/V₀') if c in self.frame.columns]
            self.y_column.setCurrentText(candidates[0]) if candidates else self.y_column.setCurrentIndex(-1)
        elif self.y_column.currentText()==self.x_column.currentText():
            self.y_column.setCurrentIndex(next((i for i,c in enumerate(self.frame.columns) if c!=self.x_column.currentText()),-1))
        self.loading=False;self.grid_dirty=False;self.saved=False
        self.plot.toolbar.update();self.plot.ax.clear();self.plot.message('先选择列，再预览图形','计算和筛选使用当前表的数据','点击左侧“绘图预览”');self.plot.canvas.draw_idle();self.tabs.setCurrentIndex(0)
        self.message.setText(f'{len(self.frame)} 行，{len(self.frame.columns)} 列；{len(self.steps)} 个数据步骤。'+('仅展示前 5000 行，计算与保存使用完整数据。' if len(self.frame)>5000 else ''))

    def sync_edits(self):
        if not self.grid_dirty:return
        self.frame=self.frame.astype(object)
        for i in range(self.grid.rowCount()):
            for j in range(self.grid.columnCount()):
                item=self.grid.item(i,j);text=item.text().strip() if item else ''
                self.frame.iat[i,j]=None if text=='' else text
        self.snapshot_step('手动编辑表格');self.grid_dirty=False

    def calculate(self):
        self.sync_edits();self.frame=calculate_column(self.frame,self.column_name.text(),self.expression.text())
        self.snapshot_step('新增计算列',column=self.column_name.text().strip(),expression=self.expression.text());self.refresh()
        missing=int(self.frame[self.column_name.text().strip()].isna().sum())
        self.message.setText(f'已新增 {self.column_name.text().strip()}；{missing} 个无效或非有限计算结果留空。完整步骤可保存到项目。')

    def insert_reference(self):
        if self.insert_column.currentIndex()>=0:self.expression.insert('col('+json.dumps(self.insert_column.currentText(),ensure_ascii=False)+')')

    def filter_rows(self):
        self.sync_edits();before=len(self.frame);self.frame=filter_rows(self.frame,self.condition.text())
        self.snapshot_step('筛选保留行',expression=self.condition.text());self.refresh()
        self.message.setText(f'筛选后保留 {len(self.frame)} 行，排除 {before-len(self.frame)} 行。上一步数据仍保留，可撤销。')

    def undo_step(self):
        self.sync_edits()
        if len(self.steps)<2:return
        self.steps.pop();self.frame=frame_from_table(self.steps[-1]);self.refresh()

    def current_xy(self):
        self.sync_edits();values,skipped=xy_values(self.frame,self.x_column.currentText(),self.y_column.currentText(),self.skip_invalid.isChecked())
        if not len(values):raise ValueError('所选列没有有效 X / Y 数据。')
        return values,skipped

    def preview_plot(self):
        values,skipped=self.current_xy();self.plot.toolbar.update();self.plot.ax.clear();self.plot.ax.scatter(values[:,0],values[:,1],s=20,color='#2864AE')
        self.plot.ax.set(xlabel=self.x_column.currentText(),ylabel=self.y_column.currentText());self.plot.canvas.draw_idle();self.tabs.setCurrentIndex(1)
        self.message.setText(f'预览 {len(values)} 行，跳过 {skipped} 行。')

    def save_table(self):
        self.sync_edits()
        if not len(self.frame.columns):raise ValueError('没有可保存的数据列。')
        record=table_record(self.name.text().strip() or '共享数据表',self.frame,self.source,self.steps)
        if self.external_bytes is not None:
            key='table_'+hashlib.sha256(self.external_bytes).hexdigest()+self.external_path.suffix.lower()
            self.project.sources[key]=self.external_bytes;record['source']['embedded_source']=key
        self.project.tables.append(record);self.project.record('保存共享数据表',table_id=record['id'],name=record['name'],source=record['source'],steps=len(self.steps))
        self.saved=True;self.committed.emit();self.message.setText('共享数据表及完整步骤已写入当前项目内存，回主窗口 Ctrl+S 保存。')
        return record

    def use_xy(self):
        values,skipped=self.current_xy();record=self.save_table()
        self.selection=dict(values=values.tolist(),skipped=skipped,table_id=record['id'],table_name=record['name'],x_column=self.x_column.currentText(),y_column=self.y_column.currentText(),source=copy.deepcopy(record['source']))
        self.accept()

    def send_to_analysis(self,mode):
        values,skipped=self.current_xy();record=self.save_table()
        from .widgets import AnalysisDialog
        dialog=AnalysisDialog(self.project,mode,self)
        dialog.load_values(values,dict(table_id=record['id'],table_name=record['name'],x_column=self.x_column.currentText(),y_column=self.y_column.currentText(),skipped=skipped,source=record['source']))
        before=len(self.project.analyses);dialog.exec_()
        if len(self.project.analyses)!=before:self.committed.emit()
