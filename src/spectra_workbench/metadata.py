from __future__ import annotations
import re
from pathlib import Path
import numpy as np
from .ui_layout import AdaptiveDialog
from PyQt5 import QtWidgets as QW
from .widgets import button,note,table,fill_table

def extract_conditions(spectra,pattern,group,source='name',start=1,step=1,sequence=False):
    compiled=re.compile(pattern) if not sequence else None
    results=[]
    for i,sp in enumerate(spectra):
        text=sp.name if source=='name' else Path(sp.metadata.get('source_file',sp.name)).stem if source=='file' else sp.metadata.get('y_column',sp.name)
        try:
            if sequence:value=float(start+i*step)
            else:
                match=compiled.search(text)
                if not match:raise ValueError('未匹配')
                key=int(group) if str(group).isdigit() else group
                value=float(match.group(key))
            if not np.isfinite(value):raise ValueError('不是有限数')
            results.append(dict(spectrum_id=sp.id,source=text,value=value,error=''))
        except (ValueError,IndexError,KeyError,TypeError) as e:
            results.append(dict(spectrum_id=sp.id,source=text,value=None,error=str(e)))
    return results

class MetadataDialog(AdaptiveDialog):
    def __init__(self,spectra,project,parent=None):
        super().__init__(parent);self.spectra=spectra;self.project=project;self.preview_rows=[]
        self.setWindowTitle('批量标签与横轴条件');self.resize(850,650)
        lay=QW.QVBoxLayout(self);lay.addWidget(note('原始文件名始终保留。规则提取结果作为独立数值列，可用于图中标签、峰位变化横轴与导出。'))
        form=QW.QFormLayout();self.mode=QW.QComboBox();self.mode.addItems(['正则表达式提取','递增序号'])
        self.source=QW.QComboBox();self.source.addItems(['谱名','原文件名（去扩展名）','导入的 Y 列名'])
        self.pattern=QW.QLineEdit(r'(?P<value>\d+(?:\.\d+)?)');self.group=QW.QLineEdit('value')
        self.presets=QW.QComboBox();self.presets.addItems(['自定义','J-数字GPa','纯数字名称','数字K / 数字GPa'])
        self.presets.currentIndexChanged.connect(self.preset)
        self.label=QW.QLineEdit(project.settings.get('sequence_label','压力'));self.unit=QW.QLineEdit('GPa')
        self.start=QW.QDoubleSpinBox();self.start.setRange(-1e9,1e9);self.start.setValue(1)
        self.step=QW.QDoubleSpinBox();self.step.setRange(-1e9,1e9);self.step.setValue(1)
        for label,w in [('方式',self.mode),('匹配来源',self.source),('规则示例',self.presets),('正则表达式',self.pattern),('提取分组名 / 编号',self.group),('横轴列名',self.label),('单位',self.unit),('序号起点',self.start),('序号步长',self.step)]:form.addRow(label,w)
        lay.addLayout(form);self.rename=QW.QCheckBox('将谱的显示名称也改为“数值 单位”（原文件名仍保留）');lay.addWidget(self.rename)
        lay.addWidget(button('预览所有选中数据',self.preview,True));self.grid=table(['当前谱名','规则来源','横轴数值','状态']);lay.addWidget(self.grid)
        self.message=note('');lay.addWidget(self.message);lay.addWidget(button('应用已匹配的结果',self.commit,True))
        for w in (self.pattern,self.group,self.label,self.unit):w.textChanged.connect(self.invalidate)
        for w in (self.mode,self.source):w.currentIndexChanged.connect(self.invalidate)
        for w in (self.start,self.step):w.valueChanged.connect(self.invalidate)
    def invalidate(self,*args):
        self.preview_rows=[];self.message.setText('设置已改变，请重新预览。')
    def preset(self,index):
        examples={1:r'^J-(?P<value>\d+(?:\.\d+)?)\s*GPa',2:r'^(?P<value>-?\d+(?:\.\d+)?)$',3:r'(?P<value>-?\d+(?:\.\d+)?)\s*(?:K|GPa)'}
        if index in examples:self.pattern.setText(examples[index])
    def preview(self):
        self.preview_rows=extract_conditions(self.spectra,self.pattern.text(),self.group.text().strip(),['name','file','column'][self.source.currentIndex()],self.start.value(),self.step.value(),self.mode.currentIndex()==1)
        fill_table(self.grid,[[s.name,r['source'],r['value'],r['error'] or '可应用'] for s,r in zip(self.spectra,self.preview_rows)])
        n=sum(not r['error'] for r in self.preview_rows);self.message.setText(f'匹配成功 {n}/{len(self.preview_rows)} 条；未匹配项保留原设置。')
    def commit(self):
        if not self.preview_rows:raise ValueError('请先预览规则。')
        valid=[r for r in self.preview_rows if not r['error']]
        if not valid:raise ValueError('没有成功匹配的数据。')
        if not self.label.text().strip():raise ValueError('横轴列名不能为空。')
        for r in valid:
            sp=self.project.spectrum(r['spectrum_id']);sp.metadata.update(sequence_value=r['value'],sequence_unit=self.unit.text().strip(),sequence_label=self.label.text().strip())
            if self.rename.isChecked():sp.name=f'{r["value"]:g} {self.unit.text().strip()}'.strip()
        self.project.settings['sequence_label']=self.label.text().strip()
        self.project.record('批量提取实验条件',pattern=self.pattern.text(),group=self.group.text(),source=self.source.currentText(),sequence=self.mode.currentIndex()==1,start=self.start.value(),step=self.step.value(),column=self.label.text(),unit=self.unit.text(),results=self.preview_rows)
        self.accept()

class ExportDialog(AdaptiveDialog):
    def __init__(self,project,parent=None):
        super().__init__(parent);self.project=project;self.setWindowTitle('选择导出内容与列');self.resize(510,560)
        lay=QW.QVBoxLayout(self);lay.addWidget(note('轨迹表按一条峰轨迹一列排列。隐藏/灰显/锁定不影响导出；粗略引导线坐标不会导出为峰位。'))
        self.original=QW.QCheckBox('第 0 列：原始文件名');self.original.setChecked(True)
        self.condition=QW.QCheckBox('横轴列：'+project.settings.get('sequence_label','实验条件'));self.condition.setChecked(True)
        self.group=QW.QCheckBox('数据组名');self.group.setChecked(True);self.name=QW.QCheckBox('谱名');self.name.setChecked(True)
        for w in (self.original,self.condition,self.group,self.name):lay.addWidget(w)
        lay.addWidget(QW.QLabel('峰轨迹列（按建立顺序）：'));self.track_checks=[]
        scroll=QW.QScrollArea();scroll.setWidgetResizable(True);content=QW.QWidget();cl=QW.QVBoxLayout(content)
        for tr in project.tracks:
            cb=QW.QCheckBox(tr['name']);cb.setChecked(True);cl.addWidget(cb);self.track_checks.append((tr['id'],cb))
        cl.addStretch();scroll.setWidget(content);lay.addWidget(scroll,1)
        self.reviewed=QW.QCheckBox('仅导出已确认峰位（其余留空）');self.reviewed.setChecked(True);lay.addWidget(self.reviewed)
        self.all_data=QW.QCheckBox('同时导出光谱、拟合曲线、P–V 和处理记录');self.all_data.setChecked(True);lay.addWidget(self.all_data)
        self.history=QW.QCheckBox('同时导出所有历史步骤 CSV');self.history.setChecked(True);lay.addWidget(self.history)
        bb=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);bb.accepted.connect(self.accept);bb.rejected.connect(self.reject);lay.addWidget(bb)
    def options(self):
        return dict(include_history=self.history.isChecked(),export_all=self.all_data.isChecked(),
                    columns=dict(original=self.original.isChecked(),condition=self.condition.isChecked(),group=self.group.isChecked(),name=self.name.isChecked()),
                    track_ids=[tid for tid,cb in self.track_checks if cb.isChecked()],reviewed_only=self.reviewed.isChecked())
