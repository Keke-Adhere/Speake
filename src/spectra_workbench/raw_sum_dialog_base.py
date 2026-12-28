import copy
from pathlib import Path
import pandas as pd
from PyQt5 import QtCore as QC,QtWidgets as QW
from .core import Spectrum,now
from .raw_sum import align_and_sum
from .ui_layout import AdaptiveDialog,scrollable,plot_scroll
from .widgets import button,note,table,fill_table,PlotWidget,help_button


class RawSumDialog(AdaptiveDialog):
    committed=QC.pyqtSignal(object)
    def __init__(self,project,parent=None):
        super().__init__(parent);self.project=project;self.candidate=None;self.inputs=[];self.changed=False
        self.setWindowTitle('原始数据加和 · X 对齐 / 缺失补零');self.resize(1200,820)
        root=QW.QVBoxLayout(self);header=QW.QHBoxLayout();header.addWidget(note('选原始曲线 → 计算预览 → 作为新曲线写入项目；原输入和全部步骤保留。'),1)
        header.addWidget(help_button(self,'原始数据加和规则','<h2>原始曲线加和</h2><p>数据结构：母项目 / 子项目 / 拟合文件夹 / curves / CSV。扫描与名称筛选独立于峰参数处理；也可使用项目内曲线。选择示例 CSV 后在列头勾选一列 X 和一列或多列 Y，多个 Y 分别计算。原始曲线配 X/Y；拟合曲线配 fit_X/fit_Y 或 Peak1_Y，各列空白对独立排除。</p><p>可按子项目、母项目、拟合文件夹分别加和，或合并全部选择。X 可选最大并集补零、公共 X 点、公共区间、自定范围。默认先将 X 舍入到小数点后4位，可直接改3、5或其他0～15位，也可关闭；舍入重合点须明确选择停止、均值或相加。</p><p>默认精确匹配后缺位补0。不同采样步长可明确选择统一网格：线性插值，只在各输入范围内插值，范围外填0；不自动外推。先设置步长并检查贡献表再保存。</p><p>计算后可继续裁切结果；保存时保留完整加和与裁切步骤、每条来源的列/精度/范围、原始文件字节及对齐贡献表，内嵌 .spectra。通用曲线可直接选择结果或贡献表。磁盘源文件不会修改。</p>'));root.addLayout(header)
        split=QW.QSplitter();root.addWidget(split,1);controls=QW.QWidget();left=QW.QVBoxLayout(controls)
        left.addWidget(button('从文件录入原始数据…',self.import_files))
        self.mode=QW.QComboBox();self.mode.addItem('导入时的原始数据','original');self.mode.addItem('当前处理步骤的数据','current');left.addWidget(self.mode)
        self.tree=QW.QTreeWidget();self.tree.setHeaderLabels(['组 / 曲线','点数']);self.tree.setMinimumHeight(230);left.addWidget(self.tree,1)
        left.addWidget(note('默认精确匹配补零；范围、X 精度和可选的插值方法在下方设置。'))
        self.result_name=QW.QLineEdit('原始数据加和');self.group_name=QW.QLineEdit('加和结果');form=QW.QFormLayout();form.addRow('新曲线名称',self.result_name);form.addRow('结果数据组',self.group_name);left.addLayout(form)
        left.addWidget(button('计算 / 预览加和',self.compute,True));self.commit_button=button('将结果添加为项目新曲线',self.commit_result,True);self.commit_button.setEnabled(False);left.addWidget(self.commit_button)
        left.addWidget(button('导出对齐数据与加和 CSV…',self.export_table));left.addStretch()
        area=scrollable(controls,'rawSumControls');area.setMinimumWidth(250);area.setMaximumWidth(410);split.addWidget(area)
        right=QW.QWidget();rl=QW.QVBoxLayout(right);self.plot=PlotWidget();self.plot_view=plot_scroll(self.plot,'rawSumPlot');rl.addWidget(self.plot_view,1)
        self.preview=table([]);self.preview.setMinimumHeight(150);self.preview.setMaximumHeight(270);rl.addWidget(self.preview);self.report=note('请选择至少两条数据，然后计算。');rl.addWidget(self.report);split.addWidget(right);split.setStretchFactor(1,1)
        settings=project.settings.get('raw_sum_options',{});self.mode.setCurrentIndex(max(0,self.mode.findData(settings.get('mode','original'))));self.result_name.setText(settings.get('name','原始数据加和'));self.group_name.setText(settings.get('group','加和结果'))
        self.populate(settings.get('selected'));self.tree.itemChanged.connect(self.invalidate);self.mode.currentIndexChanged.connect(self.invalidate)
        self.plot.message('原始数据加和','同 X 相加；不同 X 并集对齐，空位补零','先计算预览，再保存为项目中的新曲线')
    def populate(self,selected=None):
        self.tree.blockSignals(True);self.tree.clear();self.nodes={}
        for group in self.project.groups:
            if group.get('archived'):continue
            spectra=[sp for sp in self.project.active_spectra() if sp.metadata.get('group_id')==group['id']]
            if not spectra:continue
            parent=QW.QTreeWidgetItem([group['name'],'']);parent.setFlags(parent.flags()|QC.Qt.ItemIsUserCheckable|QC.Qt.ItemIsTristate);self.tree.addTopLevelItem(parent);parent.setExpanded(True)
            for sp in spectra:
                item=QW.QTreeWidgetItem([sp.name,str(len(sp.steps[0].x))]);parent.addChild(item);item.setCheckState(0,QC.Qt.Checked if (sp.id in selected if selected is not None else 'raw_sum' not in sp.metadata) else QC.Qt.Unchecked);self.nodes[sp.id]=item
        self.tree.blockSignals(False)
    def check_all(self,checked):
        self.tree.blockSignals(True)
        for node in self.nodes.values():node.setCheckState(0,QC.Qt.Checked if checked else QC.Qt.Unchecked)
        self.tree.blockSignals(False);self.invalidate()
    def selected_inputs(self):
        return [(sp,sp.steps[0] if self.mode.currentData()=='original' else sp.data) for sp in self.project.active_spectra() if sp.id in self.nodes and self.nodes[sp.id].checkState(0)==QC.Qt.Checked]
    def invalidate(self,*args):
        self.candidate=None;self.commit_button.setEnabled(False);self.report.setText('选择或数据步骤已改变；点击计算后再添加结果。')
    def compute(self):
        inputs=self.selected_inputs();self.candidate=align_and_sum([(step.x,step.y) for _,step in inputs]);self.inputs=[dict(spectrum_id=sp.id,step_id=step.id,name=sp.name,group=self.project.group_name(sp),step_label=step.label) for sp,step in inputs]
        self.frame=pd.DataFrame({'X':self.candidate['x'],**{str(i+1)+'_'+item['name']:self.candidate['aligned'][i] for i,item in enumerate(self.inputs)},'加和Y':self.candidate['y']})
        self.preview.setColumnCount(len(self.frame.columns));self.preview.setHorizontalHeaderLabels(self.frame.columns.tolist());fill_table(self.preview,self.frame.head(500).values.tolist())
        self.plot.toolbar.update();ax=self.plot.ax;ax.clear();ax.set_axis_on()
        for i,item in enumerate(self.inputs):ax.plot(self.candidate['x'],self.candidate['aligned'][i],color=self.project.style['colors'][i%len(self.project.style['colors'])],alpha=.6,lw=.8,label=item['name'])
        ax.plot(self.candidate['x'],self.candidate['y'],color='#20252B',lw=1.6,label='加和结果');ax.set(xlabel='X',ylabel='Y / 加和 Y');ax.legend(fontsize=8);ax.tick_params(direction='in',top=True,right=True);self.plot.canvas.draw_idle();self.commit_button.setEnabled(True)
        zeros=int((~self.candidate['present']).sum());self.report.setText(f'{len(inputs)} 条曲线，合并后 {len(self.frame)} 个 X；缺位补 0 共 {zeros} 格。表格预览前 500 行，保存与导出包含全部行。')
        self.project.settings['raw_sum_options']=dict(selected=[item['spectrum_id'] for item in self.inputs],mode=self.mode.currentData(),name=self.result_name.text(),group=self.group_name.text())
        return self.candidate
    def commit_result(self):
        if self.candidate is None:raise ValueError('请先计算并检查加和结果。')
        current=[(sp.id,step.id) for sp,step in self.selected_inputs()]
        if current!=[(item['spectrum_id'],item['step_id']) for item in self.inputs]:self.invalidate();raise ValueError('输入步骤已变化，请重新计算。')
        name=self.result_name.text().strip();group_name=self.group_name.text().strip()
        if not name or not group_name:raise ValueError('请填写曲线名称和结果数据组。')
        if any(sp.name==name and self.project.group_name(sp)==group_name for sp in self.project.active_spectra()):raise ValueError('结果组中已有同名曲线，请修改名称。')
        params=dict(alignment='exact_union_zero_fill',fill_value=0,source_mode=self.mode.currentData(),inputs=copy.deepcopy(self.inputs),created=now())
        result=Spectrum.create(name,self.candidate['x'],self.candidate['y'],dict(raw_sum=params));group=next((g for g in self.project.groups if not g.get('archived') and g['name']==group_name),None) or self.project.add_group(group_name)
        result.metadata['group_id']=group['id'];result.data.label='原始数据加和（X 并集 / 缺位补零）';result.data.params=copy.deepcopy(params);self.project.spectra.append(result)
        self.project.record('原始数据加和',result_spectrum_id=result.id,**params);self.changed=True;self.commit_button.setEnabled(False);self.committed.emit(result)
        self.report.setText('已添加“'+group_name+' / '+name+'”。通用曲线中可从项目数据选择此结果；主窗口 Ctrl+S 保存全部输入与结果。');return result
    def import_files(self):
        if self.parent() and hasattr(self.parent(),'import_files'):
            self.parent().import_files();self.populate();self.invalidate()
        else:raise ValueError('请先在主窗口录入数据。')
    def export_table(self):
        if self.candidate is None:raise ValueError('请先计算。')
        path,_=QW.QFileDialog.getSaveFileName(self,'导出对齐与加和数据','原始数据加和.csv','CSV (*.csv)')
        if path:self.frame.to_csv(Path(path),index=False,encoding='utf-8-sig')
