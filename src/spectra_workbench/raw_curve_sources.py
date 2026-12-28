"""Fixed-level Dioptas curve discovery and independent XY column mapping."""
import io
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtWidgets as QW
from .dioptas_data import folder_matches,normalize_folder_filter
from .dataio import natural_key
from .ui_layout import AdaptiveDialog
from .widgets import table,fill_table,note


def discover_curves(root,rule=None,curves_name='curves',progress=None,cancel=None):
    root=Path(root);rule=normalize_folder_filter(rule)
    if not root.is_dir():raise ValueError('请选择存在的母文件夹。')
    subs=sorted([p for p in root.iterdir() if p.is_dir()],key=lambda p:natural_key(p.name));entries=[]
    for index,sub in enumerate(subs):
        if cancel and cancel():raise ValueError('已取消曲线清单扫描。')
        if progress:progress(index+1,len(subs),sub.name)
        for fit in sorted([p for p in sub.iterdir() if p.is_dir()],key=lambda p:natural_key(p.name)):
            matched,_=folder_matches(fit.name,rule)
            if not matched:continue
            curve=next((p for p in fit.iterdir() if p.is_dir() and p.name.casefold()==curves_name.casefold()),None)
            if not curve:continue
            for path in sorted(curve.glob('*.csv'),key=lambda p:natural_key(p.name)):
                entries.append(dict(id='csv:'+hashlib.sha256(str(path.absolute()).casefold().encode()).hexdigest(),path=str(path),root=str(root),group=root.name,project=sub.name,folder=fit.name,source=curve.name+'/'+path.name))
    return entries


class CurveScanWorker(QC.QThread):
    progress=QC.pyqtSignal(int,int,str);done=QC.pyqtSignal(object,str)
    def __init__(self,root,rule,name):super().__init__();self.root=root;self.rule=rule;self.name=name
    def run(self):
        try:self.done.emit(discover_curves(self.root,self.rule,self.name,self.progress.emit,self.isInterruptionRequested),'')
        except Exception as error:self.done.emit(None,str(error))


def read_curve_frame(data):
    for encoding in ('utf-8-sig','utf-16','gb18030'):
        try:
            text=data.decode(encoding);frame=pd.read_csv(io.StringIO(text),sep=None,engine='python');frame.columns=[str(c).strip() for c in frame.columns]
            if len(frame.columns)<2:raise ValueError('至少需要两列数据。')
            return frame
        except (UnicodeError,UnicodeDecodeError):continue
    raise ValueError('无法识别曲线 CSV 的字符编码。')


def curve_xy(frame,x_column,y_column):
    if x_column not in frame or y_column not in frame:raise ValueError(f'缺少所选列：{x_column} / {y_column}。')
    pair=frame[[x_column,y_column]];values=pair.apply(pd.to_numeric,errors='coerce')
    invalid=(values.isna() & pair.notna() & pair.astype(str).apply(lambda col:col.str.strip().ne('')))
    if invalid.to_numpy().any():raise ValueError(f'{x_column} / {y_column} 含非数值内容，请检查 CSV。')
    array=values.to_numpy(dtype=float);valid=np.isfinite(array).all(axis=1);array=array[valid]
    if len(array)<3:raise ValueError(f'{x_column} / {y_column} 有效成对数据不足三行。')
    array=array[np.argsort(array[:,0],kind='stable')]
    if np.any(np.diff(array[:,0])<=0):raise ValueError('源数据包含重复 X，请先清理或改选正确的 X 列。')
    return array[:,0],array[:,1],int((~valid).sum())


class CurveColumnsDialog(AdaptiveDialog):
    def __init__(self,frame,rule=None,parent=None):
        super().__init__(parent);self.setWindowTitle('示例 CSV · 选择 X / Y 列');self.resize(900,550);self.frame=frame
        root=QW.QVBoxLayout(self);root.addWidget(note('每列顶部选择角色：X 只能一列，Y 可多列；多个 Y 分别加和。拟合曲线通常使用 fit_X 对应 fit_Y / Peak1_Y，原始曲线使用 X 对应 Y。各列独立排除空白的 X/Y 对。'))
        self.grid=table(frame.columns.tolist());self.grid.setRowCount(min(25,len(frame))+2);self.x_group=QW.QButtonGroup(self);self.xs=[];self.ys=[];rule=rule or {}
        default_x=rule.get('x') if rule.get('x') in frame else 'X' if 'X' in frame else frame.columns[0]
        default_y=rule.get('ys') or ['Y' if 'Y' in frame else frame.columns[1]]
        for index,column in enumerate(frame.columns):
            x=QW.QRadioButton('X');self.x_group.addButton(x);x.setChecked(column==default_x);self.grid.setCellWidget(0,index,x);self.xs.append(x)
            y=QW.QCheckBox('Y');y.setChecked(column in default_y);self.grid.setCellWidget(1,index,y);self.ys.append(y)
            for row,value in enumerate(frame[column].head(25),2):
                item=QW.QTableWidgetItem('' if pd.isna(value) else str(value));item.setFlags(item.flags() & ~QC.Qt.ItemIsEditable);self.grid.setItem(row,index,item)
        root.addWidget(self.grid,1);buttons=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);buttons.accepted.connect(self.validate);buttons.rejected.connect(self.reject);root.addWidget(buttons)
    def selection(self):return dict(x=next((str(self.frame.columns[i]) for i,w in enumerate(self.xs) if w.isChecked()),None),ys=[str(self.frame.columns[i]) for i,w in enumerate(self.ys) if w.isChecked()])
    def validate(self):
        rule=self.selection()
        if not rule['x'] or not rule['ys'] or rule['x'] in rule['ys']:QW.QMessageBox.warning(self,'列选择','请选择一列 X 和至少一列不同的 Y。');return
        self.accept()
