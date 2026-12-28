"""One batch matrix: file order, first X, and checkable Y columns."""
from pathlib import Path
import copy
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from .speake_import import load_frame,import_mapped
from .core import Spectrum
from .sheet_links import spectrum_xy
from .speake_widgets import icon


class ImportHeader(QW.QHeaderView):
    def __init__(self,owner):super().__init__(QC.Qt.Horizontal,owner.matrix);self.owner=owner
    def paintSection(self,painter,rect,index):
        painter.save();super().paintSection(painter,rect,index);painter.restore()
        if index<1:return
        if index==1:checked=int(self.owner.use_x);total=1
        else:
            items=[self.owner.matrix.item(r,index) for r in range(self.owner.matrix.rowCount())]
            items=[item for item in items if item is not None and item.flags()&QC.Qt.ItemIsUserCheckable]
            if not items:return
            checked=sum(item.checkState()==QC.Qt.Checked for item in items);total=len(items)
        option=QW.QStyleOptionButton();option.rect=QC.QRect(rect.left()+7,rect.center().y()-7,14,14);option.state=QW.QStyle.State_Enabled|(QW.QStyle.State_On if checked==total else QW.QStyle.State_Off if checked==0 else QW.QStyle.State_NoChange);self.style().drawPrimitive(QW.QStyle.PE_IndicatorCheckBox,option,painter,self)


class CenteredCheckDelegate(QW.QStyledItemDelegate):
    def check_rect(self,rect):return QC.QRect(rect.center().x()-8,rect.center().y()-8,17,17)
    def paint(self,painter,option,index):
        state=index.data(QC.Qt.CheckStateRole)
        if state is None:return super().paint(painter,option,index)
        opt=QW.QStyleOptionViewItem(option);self.initStyleOption(opt,index);opt.features&=~QW.QStyleOptionViewItem.HasCheckIndicator;opt.text='';widget=option.widget;style=widget.style() if widget else QW.QApplication.style();style.drawControl(QW.QStyle.CE_ItemViewItem,opt,painter,widget)
        check=QW.QStyleOptionButton();check.rect=self.check_rect(option.rect);check.state=(QW.QStyle.State_Enabled if index.flags()&QC.Qt.ItemIsUserCheckable else QW.QStyle.State_None)|(QW.QStyle.State_On if state==QC.Qt.Checked else QW.QStyle.State_Off);style.drawPrimitive(QW.QStyle.PE_IndicatorCheckBox,check,painter,widget)
    def editorEvent(self,event,model,option,index):
        if index.data(QC.Qt.CheckStateRole) is None:return super().editorEvent(event,model,option,index)
        if not index.flags()&QC.Qt.ItemIsUserCheckable:return False
        trigger=event.type()==QC.QEvent.MouseButtonRelease and event.button()==QC.Qt.LeftButton and self.check_rect(option.rect).contains(event.pos()) or event.type()==QC.QEvent.KeyPress and event.key()==QC.Qt.Key_Space
        if trigger:return model.setData(index,QC.Qt.Unchecked if index.data(QC.Qt.CheckStateRole)==QC.Qt.Checked else QC.Qt.Checked,QC.Qt.CheckStateRole)
        return False


class BatchImportDialog(QW.QDialog):
    def __init__(self,paths,parent=None):
        super().__init__(parent);self.setWindowTitle('导入数据');self.resize(1000,700);self.files=[];self.refreshing=False;self.use_x=True
        for path in paths:
            path=Path(path);sheets=[]
            if path.suffix.lower() in ('.xls','.xlsx','.xlsm'):
                with pd.ExcelFile(path) as book:sheets=list(book.sheet_names)
            frame=load_frame(path);self.files.append(dict(path=path,frame=frame,sheet=0,sheets=sheets,checks=[True]*(frame.shape[1]-1)))
        root=QW.QVBoxLayout(self);top=QW.QHBoxLayout();self.mode=QW.QComboBox();self.mode.addItems(['共用 X 列','单独 XY']);top.addWidget(self.mode);self.count=QW.QLabel();top.addWidget(self.count);top.addStretch();self.sheet_label=QW.QLabel('工作表');self.sheets=QW.QComboBox();top.addWidget(self.sheet_label);top.addWidget(self.sheets);root.addLayout(top)
        self.preview=QW.QTableWidget();self.preview.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);self.preview.setMinimumHeight(180);self.preview.setMaximumHeight(260);root.addWidget(self.preview)
        self.matrix=QW.QTableWidget();self.matrix.setHorizontalHeader(ImportHeader(self));self.matrix.setSelectionMode(QW.QAbstractItemView.ExtendedSelection);self.matrix.setSelectionBehavior(QW.QAbstractItemView.SelectRows);self.matrix.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);self.matrix.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Interactive);self.matrix.horizontalHeader().setSectionsClickable(True);self.matrix.horizontalHeader().sectionClicked.connect(self.check_column);root.addWidget(self.matrix,1)
        self.matrix.setItemDelegate(CenteredCheckDelegate(self.matrix));self.matrix.verticalHeader().setDefaultAlignment(QC.Qt.AlignCenter);self.preview.verticalHeader().setDefaultAlignment(QC.Qt.AlignCenter)
        row=QW.QHBoxLayout()
        for title,key,delta in [('上移','up',-1),('下移','down',1)]:
            b=QW.QToolButton();b.setIcon(icon(key));b.setIconSize(QC.QSize(25,25));b.setFixedSize(36,34);b.setToolTip(title);b.clicked.connect(lambda checked=False,d=delta:self.move_rows(d));row.addWidget(b)
        row.addStretch();self.note=QW.QLabel();self.note.setWordWrap(True);row.addWidget(self.note,1);root.addLayout(row)
        buttons=QW.QDialogButtonBox();self.ok=buttons.addButton('确定',QW.QDialogButtonBox.AcceptRole);buttons.addButton('取消',QW.QDialogButtonBox.RejectRole);buttons.accepted.connect(self.validate);buttons.rejected.connect(self.reject);root.addWidget(buttons)
        self.mode.currentIndexChanged.connect(self.refresh);self.matrix.currentCellChanged.connect(lambda row,*args:self.show_preview(row));self.matrix.itemChanged.connect(self.changed);self.sheets.currentIndexChanged.connect(self.change_sheet)
        self.refresh();self.matrix.setCurrentCell(0,0)

    def refresh(self,*args):
        self.refreshing=True;selected={id(self.files[i]) for i in self.selected_rows() if i<len(self.files)};self.matrix.clear();n=max(f['frame'].shape[1] for f in self.files)
        self.matrix.setColumnCount(n+1);self.matrix.setRowCount(len(self.files));self.matrix.setHorizontalHeaderLabels(['名称','X']+['Y'+str(j) for j in range(1,n)])
        self.matrix.setColumnWidth(0,180)
        for i,entry in enumerate(self.files):
            name=QW.QTableWidgetItem(entry['path'].stem);name.setToolTip(str(entry['path']));name.setIcon(icon('table'));self.matrix.setItem(i,0,name)
            for j in range(n):
                item=QW.QTableWidgetItem();item.setTextAlignment(QC.Qt.AlignCenter);item.setToolTip(str(entry['frame'].columns[j]) if j<entry['frame'].shape[1] else '此文件没有该列')
                flags=QC.Qt.ItemIsSelectable|QC.Qt.ItemIsEnabled
                if j==0:
                    item.setCheckState(QC.Qt.Checked if self.use_x and (self.mode.currentIndex()==1 or i==0) else QC.Qt.Unchecked);item.setForeground(QG.QColor('#999999'));item.setBackground(QG.QColor('#464646'))
                elif j<entry['frame'].shape[1]:
                    flags|=QC.Qt.ItemIsUserCheckable;item.setCheckState(QC.Qt.Checked if entry['checks'][j-1] else QC.Qt.Unchecked)
                else:flags=QC.Qt.NoItemFlags
                item.setFlags(flags);self.matrix.setItem(i,j+1,item)
            if id(entry) in selected:self.matrix.selectRow(i)
        self.count.setText(f'{len(self.files)} 个文件');self.note.setText('使用当前第一行文件的第一列 X。' if self.mode.currentIndex()==0 else '每个文件第一列为 X，其余列为 Y。');self.refreshing=False
        self.show_preview(max(0,self.matrix.currentRow()))

    def selected_rows(self):return sorted({i.row() for i in self.matrix.selectedIndexes()}) if hasattr(self,'matrix') else []
    def changed(self,item):
        if not self.refreshing and item.column()>1:self.files[item.row()]['checks'][item.column()-2]=item.checkState()==QC.Qt.Checked
        self.matrix.horizontalHeader().viewport().update()
    def check_column(self,column):
        if column==1:self.use_x=not self.use_x;self.refresh();return
        if column<2:return
        items=[self.matrix.item(r,column) for r in range(self.matrix.rowCount()) if self.matrix.item(r,column).flags()&QC.Qt.ItemIsUserCheckable]
        enabled=not all(i.checkState()==QC.Qt.Checked for i in items)
        for item in items:item.setCheckState(QC.Qt.Checked if enabled else QC.Qt.Unchecked)
    def move_rows(self,delta):
        chosen={id(self.files[i]) for i in self.selected_rows()}
        order=range(1,len(self.files)) if delta<0 else range(len(self.files)-2,-1,-1)
        for i in order:
            j=i+delta
            if id(self.files[i]) in chosen and id(self.files[j]) not in chosen:self.files[i],self.files[j]=self.files[j],self.files[i]
        self.refresh();self.matrix.clearSelection()
        for i,f in enumerate(self.files):
            if id(f) in chosen:
                selection=QC.QItemSelection(self.matrix.model().index(i,0),self.matrix.model().index(i,self.matrix.columnCount()-1));self.matrix.selectionModel().select(selection,QC.QItemSelectionModel.Select)
        if chosen:self.show_preview(next(i for i,f in enumerate(self.files) if id(f) in chosen))
    def show_preview(self,row):
        if self.refreshing or not 0<=row<len(self.files):return
        entry=self.files[row];frame=entry['frame'];self.preview.clear();self.preview.setColumnCount(frame.shape[1]);self.preview.setRowCount(min(12,len(frame)));self.preview.setHorizontalHeaderLabels([str(c) for c in frame.columns] if frame.attrs.get('has_header',True) else ['X']+['Y'+str(j) for j in range(1,frame.shape[1])])
        for r in range(self.preview.rowCount()):
            for c in range(frame.shape[1]):
                value=frame.iloc[r,c];item=QW.QTableWidgetItem('' if pd.isna(value) else f'{value:.9g}');item.setTextAlignment(QC.Qt.AlignCenter);self.preview.setItem(r,c,item)
        self.preview.setToolTip(entry['path'].name);self.sheets.blockSignals(True);self.sheets.clear();self.sheets.addItems(entry['sheets']);self.sheets.setCurrentIndex(entry['sheet']);self.sheets.blockSignals(False);self.sheets.setVisible(bool(entry['sheets']));self.sheet_label.setVisible(bool(entry['sheets']))
    def change_sheet(self,index):
        row=self.matrix.currentRow()
        if self.refreshing or index<0 or not 0<=row<len(self.files):return
        entry=self.files[row];entry['sheet']=index;entry['frame']=load_frame(entry['path'],index);entry['checks']=[True]*(entry['frame'].shape[1]-1);self.refresh()
    def prepare(self):
        if not self.use_x:raise ValueError('请先勾选 X 列。')
        prepared=[]
        for entry in self.files:
            pairs=[(0,j+1) for j,yes in enumerate(entry['checks']) if yes]
            if not pairs:continue
            frame=entry['frame']
            if self.mode.currentIndex()==0:
                if len(frame)!=len(self.files[0]['frame']):raise ValueError('共用 X 的文件须有相同数据行数；可改用“单独 XY”。')
                frame=frame.copy();frame.iloc[:,0]=self.files[0]['frame'].iloc[:,0].to_numpy()
            specs,table,key=import_mapped(entry['path'],frame,pairs,sheet=entry['sheet']);table['rows']=entry['frame'].astype(object).where(pd.notna(entry['frame']),None).values.tolist();table['display_name']=entry['path'].stem;prepared.append((entry['path'],specs,table,key))
        if not prepared:raise ValueError('请至少勾选一列 Y。')
        if self.mode.currentIndex()==0:
            first=self.files[0]
            anchor=next((p[2] for p in prepared if p[0]==first['path']),None)
            if anchor is None:
                _,anchor,key=import_mapped(first['path'],first['frame'],[(0,1)],sheet=first['sheet']);prepared.insert(0,(first['path'],[],anchor,key))
            class Tables:pass
            p=Tables();p.tables=[item[2] for item in prepared]
            for _,specs,table,_ in prepared:
                for sp in specs:
                    sp.metadata['x_source_table']=anchor['id'];x,y=spectrum_xy(p,sp);sp.steps[0].x=x;sp.steps[0].y=y
        return prepared
    def validate(self):
        try:self.prepared=self.prepare();self.accept()
        except Exception as error:QW.QMessageBox.warning(self,'导入数据',str(error))
