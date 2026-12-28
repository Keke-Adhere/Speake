"""Reviewable shared-X / paired-XY import, retaining missing Y and original bytes."""
import hashlib,csv,re
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtWidgets as QW
from .core import Spectrum,uid,json_ready
from .dataio import read_table
from .speake_data import infer_pairs
from .widgets import button,note

def load_frame(path,sheet=0):
    path=Path(path)
    if path.suffix.lower() in ('.xls','.xlsx','.xlsm'):
        raw=pd.read_excel(path,header=None,sheet_name=sheet,engine='xlrd' if path.suffix.lower()=='.xls' else 'openpyxl')
    else:
        text=None
        for encoding in ('utf-8-sig','utf-16','gb18030'):
            try:text=path.read_bytes().decode(encoding);break
            except UnicodeError:pass
        if text is None:raise ValueError('无法识别编码，请转为 UTF-8。')
        lines=[line for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#',';','//'))];sample='\n'.join(lines[:30]);delimiter='\t' if '\t' in sample else ',' if ',' in sample else ';' if ';' in sample else None
        rows=list(csv.reader(lines,delimiter=delimiter)) if delimiter else [re.split(r'\s+',line.strip()) for line in lines];raw=pd.DataFrame(rows)
    num=raw.apply(pd.to_numeric,errors='coerce');rows=np.flatnonzero((num.notna().sum(axis=1)>=1).to_numpy())
    if not len(rows) or raw.shape[1]<2:raise ValueError('文件至少需要两列，且有有限 X。')
    first=int(rows[0]);labels=[str(v) if pd.notna(v) and str(v).strip() else f'列 {j+1}' for j,v in enumerate(raw.iloc[first-1])] if first else [f'列 {j+1}' for j in range(raw.shape[1])]
    out=num.iloc[first:].reset_index(drop=True);out.columns=labels;out.attrs['has_header']=first>0;return out

def import_mapped(path,frame,pairs,duplicate='error',sheet=0):
    source_key=hashlib.sha256(Path(path).read_bytes()).hexdigest()+Path(path).suffix.lower();result=[]
    for xc,yc in pairs:
        if xc==yc or not 0<=min(xc,yc) or max(xc,yc)>=frame.shape[1]:raise ValueError('X/Y 列指定无效。')
        x,y=frame.iloc[:,xc].to_numpy(float),frame.iloc[:,yc].to_numpy(float);valid=np.isfinite(x)
        x,y=x[valid],y[valid]
        if np.isinf(y).any():raise ValueError('Y 包含无穷值，请先修正；空白 Y 可以保留。')
        order=np.argsort(x,kind='stable');x,y=x[order],y[order]
        repeats=len(x)-len(np.unique(x))
        if repeats:
            if duplicate=='error':raise ValueError('X 有重复值，请选择均值合并或修正列映射。')
            grouped=pd.DataFrame({'X':x,'Y':y}).groupby('X',sort=True)['Y'].mean();x,y=grouped.index.to_numpy(),grouped.to_numpy()
        if len(x)<3:raise ValueError('每个映射至少需要三行有限 X；空白 Y 会保留。')
        name=Path(path).stem+((' · '+str(frame.columns[yc])) if len(pairs)>1 else '')
        meta=dict(source_file=Path(path).name,source_key=source_key,x_column=str(frame.columns[xc]),y_column=str(frame.columns[yc]),x_index=int(xc),y_index=int(yc),sheet=sheet,missing_y=int(np.isnan(y).sum()),invalid_x_removed=int((~valid).sum()))
        result.append(Spectrum.create(name,x,y,meta,allow_missing=True))
    if not result:raise ValueError('至少选择一个 Y 列及其对应 X。')
    table=json_ready(dict(id=uid(),name=Path(path).name+' · 导入表',columns=list(map(str,frame.columns)),rows=frame.astype(object).where(pd.notna(frame),None).values.tolist(),source=dict(kind='speake_import',source_key=source_key,sheet=sheet),steps=[]))
    for sp in result:sp.metadata['source_table']=table['id']
    return result,table,source_key

class MappingDialog(QW.QDialog):
    def __init__(self,path,parent=None,frame=None):
        super().__init__(parent);self.path=Path(path);self.frame=frame;self.setWindowTitle('导入数据 · 指定 X/Y 列');self.resize(900,650)
        root=QW.QVBoxLayout(self);root.addWidget(note('确认每个 Y 对应的 X。可共用 X，也可使用多组独立 XY；空白 Y 保留，不删除对应 X 行。'))
        top=QW.QHBoxLayout();self.sheet=QW.QComboBox();self.sheet.setMinimumWidth(130)
        if self.path.exists() and self.path.suffix.lower() in ('.xlsx','.xlsm','.xls'):
            with pd.ExcelFile(path) as workbook:self.sheet.addItems(workbook.sheet_names)
        else:self.sheet.addItem('当前表格')
        top.addWidget(QW.QLabel('工作表'));top.addWidget(self.sheet);self.shared=QW.QComboBox();self.shared.addItems(['按列名推测 / 每列独立指定','全部 Y 共用一列 X']);top.addWidget(self.shared)
        self.common_x=QW.QComboBox();top.addWidget(self.common_x);root.addLayout(top)
        self.preview=QW.QTableWidget();self.preview.setMaximumHeight(220);self.preview.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);root.addWidget(self.preview)
        self.mapping=QW.QTableWidget();self.mapping.setColumnCount(3);self.mapping.setHorizontalHeaderLabels(['使用 Y','Y 列','对应 X 列']);self.mapping.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch);root.addWidget(self.mapping,1)
        bottom=QW.QHBoxLayout();self.duplicate=QW.QComboBox();self.duplicate.addItems(['重复 X 停止','相同 X 的 Y 均值合并']);bottom.addWidget(self.duplicate);self.summary=note('');bottom.addWidget(self.summary,1);root.addLayout(bottom)
        bb=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);bb.accepted.connect(self.validate);bb.rejected.connect(self.reject);root.addWidget(bb)
        self.sheet.currentIndexChanged.connect(self.reload);self.shared.currentIndexChanged.connect(self.use_common);self.common_x.currentIndexChanged.connect(self.use_common);self.reload()
    def reload(self):
        try:
            if self.frame is None or self.sheet.count()>1:self.frame=load_frame(self.path,self.sheet.currentIndex())
            frame=self.frame;n=frame.shape[1];guesses=dict((y,x) for x,y in infer_pairs(frame.columns))
            self.common_x.blockSignals(True);self.common_x.clear();self.common_x.addItems([f'{i+1} · {c}' for i,c in enumerate(frame.columns)]);self.common_x.blockSignals(False)
            self.preview.setColumnCount(n);self.preview.setHorizontalHeaderLabels(list(map(str,frame.columns)));self.preview.setRowCount(min(12,len(frame)))
            for r in range(self.preview.rowCount()):
                for c in range(n):
                    value=frame.iloc[r,c];self.preview.setItem(r,c,QW.QTableWidgetItem('' if pd.isna(value) else f'{value:.8g}'))
            self.mapping.setRowCount(n)
            for i,name in enumerate(frame.columns):
                item=QW.QTableWidgetItem();item.setFlags(QC.Qt.ItemIsEnabled|QC.Qt.ItemIsUserCheckable);item.setCheckState(QC.Qt.Checked if i in guesses else QC.Qt.Unchecked);self.mapping.setItem(i,0,item)
                label=QW.QTableWidgetItem(f'{i+1} · {name}');label.setFlags(label.flags()&~QC.Qt.ItemIsEditable);self.mapping.setItem(i,1,label)
                combo=QW.QComboBox();combo.addItems([f'{j+1} · {c}' for j,c in enumerate(frame.columns)]);combo.setCurrentIndex(guesses.get(i,0));self.mapping.setCellWidget(i,2,combo)
            self.summary.setText(f'{len(frame)} 行 × {n} 列；请检查默认推测。')
        except Exception as e:self.summary.setText(str(e))
    def use_common(self,*args):
        if self.shared.currentIndex()==1:
            for row in range(self.mapping.rowCount()):self.mapping.cellWidget(row,2).setCurrentIndex(self.common_x.currentIndex())
    def pairs(self):return [(self.mapping.cellWidget(i,2).currentIndex(),i) for i in range(self.mapping.rowCount()) if self.mapping.item(i,0).checkState()==QC.Qt.Checked]
    def validate(self):
        pairs=self.pairs()
        if not pairs or any(x==y for x,y in pairs):QW.QMessageBox.warning(self,'列指定','至少选择一个 Y，且 X/Y 不能是同一列。');return
        self.accept()
