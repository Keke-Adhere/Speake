"""Editable appearance for statistical series; numerical inputs stay intact."""
import json
from PyQt5 import QtCore as QC,QtWidgets as QW
from .ui_layout import AdaptiveDialog
from .widgets import spin,button,note

MARKERS=[('圆','o'),('方','s'),('上三角','^'),('菱形','D'),('下三角','v'),('叉','x'),('加','+'),('星','*'),('无','')]
LINES=[('实线','-'),('虚线','--'),('点线',':'),('点划线','-.')]


class PlotAppearanceDialog(AdaptiveDialog):
    def __init__(self,analysis):
        super().__init__(analysis);self.analysis=analysis;self.setWindowTitle('图形编辑 · 图例 / 数据点 / 连线 / 误差棒');self.resize(470,660)
        root=QW.QVBoxLayout(self);form=QW.QFormLayout();self.kind=QW.QComboBox()
        for index in range(analysis.plot_kind.count()):self.kind.addItem(analysis.plot_kind.itemText(index))
        self.kind.setCurrentIndex(analysis.plot_kind.currentIndex());form.addRow('绘图模式',self.kind)
        self.series=QW.QComboBox()
        for key in analysis.plot_series_keys():self.series.addItem(' / '.join(key),json.dumps(key,ensure_ascii=False))
        form.addRow('曲线系列',self.series)
        self.color=QW.QLineEdit();self.color.setPlaceholderText('#2864AE 或颜色名称');form.addRow('颜色',self.color)
        self.marker=QW.QComboBox()
        for label,key in MARKERS:self.marker.addItem(label,key)
        self.line=QW.QComboBox()
        for label,key in LINES:self.line.addItem(label,key)
        self.marker_size=spin(6,1,30,1);self.line_width=spin(1.4,.1,10,1);self.error_width=spin(1,.1,10,1);self.cap=spin(3,0,20,1)
        for label,control in [('点符号',self.marker),('点大小 (pt)',self.marker_size),('连线样式',self.line),('线宽 (pt)',self.line_width),('误差棒线宽',self.error_width),('误差棒端帽',self.cap)]:form.addRow(label,control)
        root.addLayout(form)
        self.legend=QW.QCheckBox('显示图例');self.legend.setChecked(analysis.legend_options.get('visible',True));root.addWidget(self.legend)
        self.drag=QW.QCheckBox('允许在图中拖动图例');self.drag.setChecked(True);root.addWidget(self.drag)
        legend_form=QW.QFormLayout();self.legend_font=spin(analysis.legend_options.get('fontsize',8),4,30,1);legend_form.addRow('图例字号',self.legend_font);root.addLayout(legend_form)
        root.addWidget(note('选择系列后修改符号、颜色和大小，再应用。图例可以在主图中直接拖动；此处只改绘图样式，统计数值保持不变。'))
        root.addWidget(button('应用样式',self.apply,True));root.addWidget(button('关闭编辑',self.close))
        self.series.currentIndexChanged.connect(self.load);self.kind.currentIndexChanged.connect(self.update_controls);self.legend.toggled.connect(self.update_controls);self.load();self.update_controls()
        analysis.legend_options['draggable']=True;analysis.enable_legend_drag()
    def load(self,*args):
        if self.series.currentData() is None:return
        key=tuple(json.loads(self.series.currentData()));style=self.analysis.series_style(key)
        self.color.setText(style['color']);self.marker.setCurrentIndex(max(0,self.marker.findData(style['marker'])));self.line.setCurrentIndex(max(0,self.line.findData(style['linestyle'])))
        self.marker_size.setValue(style['markersize']);self.line_width.setValue(style['linewidth']);self.error_width.setValue(style['elinewidth']);self.cap.setValue(style['capsize'])
    def update_controls(self,*args):
        kind=self.kind.currentIndex()
        for control in (self.line,self.line_width):control.setEnabled(kind in (1,3,4))
        for control in (self.error_width,self.cap):control.setEnabled(kind in (2,4))
        for control in (self.marker,self.marker_size):control.setEnabled(kind!=3)
        self.legend_font.setEnabled(self.legend.isChecked());self.drag.setEnabled(self.legend.isChecked())
    def apply(self):
        from matplotlib.colors import is_color_like
        color=self.color.text().strip()
        if not is_color_like(color):raise ValueError('颜色请输入 #RRGGBB 或 Matplotlib 颜色名称。')
        if self.series.currentData() is not None:self.analysis.series_styles[self.series.currentData()]=dict(color=color,marker=self.marker.currentData(),markersize=self.marker_size.value(),linestyle=self.line.currentData(),linewidth=self.line_width.value(),elinewidth=self.error_width.value(),capsize=self.cap.value())
        self.analysis.legend_options.update(visible=self.legend.isChecked(),fontsize=self.legend_font.value(),draggable=self.drag.isChecked())
        self.analysis.plot_kind.blockSignals(True);self.analysis.plot_kind.setCurrentIndex(self.kind.currentIndex());self.analysis.plot_kind.blockSignals(False)
        self.analysis.plot_controls_changed();self.analysis.sync_workspace();self.analysis.committed.emit()
