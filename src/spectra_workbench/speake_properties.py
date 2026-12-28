"""Live Matplotlib property editor reached by double-clicking the main canvas."""
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from matplotlib.colors import is_color_like
from .widgets import spin,button
from .ui_layout import AdaptiveDialog,scrollable

class GraphProperties(AdaptiveDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWindowTitle('图形属性 · 范围 / 曲线 / 坐标轴 / 画布');self.resize(580,660)
        root=QW.QVBoxLayout(self);tabs=QW.QTabWidget();root.addWidget(tabs,1)
        page=QW.QWidget();form=QW.QFormLayout(page);ax=owner.plot.ax;style=owner.project.style;view=owner.current_view();axes=view.get('axes',{})
        self.xmin=spin(ax.get_xlim()[0],-1e15,1e15,7);self.xmax=spin(ax.get_xlim()[1],-1e15,1e15,7);self.ymin=spin(ax.get_ylim()[0],-1e15,1e15,7);self.ymax=spin(ax.get_ylim()[1],-1e15,1e15,7)
        self.xlabel=QW.QLineEdit(style['xlabel']);self.ylabel=QW.QLineEdit(style['ylabel']);self.title=QW.QLineEdit(style['title']);self.font=spin(style['fontsize'],6,50,1)
        for label,w in [('X 最小',self.xmin),('X 最大',self.xmax),('Y 最小',self.ymin),('Y 最大',self.ymax),('X 标题',self.xlabel),('Y 标题',self.ylabel),('图标题',self.title),('字号',self.font)]:form.addRow(label,w)
        self.xscale=QW.QComboBox();self.xscale.addItems(['linear','log']);self.xscale.setCurrentText(axes.get('xscale','linear'));self.yscale=QW.QComboBox();self.yscale.addItems(['linear','log']);self.yscale.setCurrentText(axes.get('yscale','linear'));form.addRow('X 刻度',self.xscale);form.addRow('Y 刻度',self.yscale)
        self.axis_checks={}
        for kind,label in [('border','边框'),('tick','刻度线')]:
            row=QW.QWidget();layout=QW.QHBoxLayout(row);layout.setContentsMargins(0,0,0,0)
            for edge,text in [('left','左'),('right','右'),('top','上'),('bottom','下')]:
                key=kind+'_'+edge;control=QW.QCheckBox(text);control.setChecked(axes.get(key,True));self.axis_checks[key]=control;layout.addWidget(control)
            form.addRow(label,row)
        for key,label in [('numbers_x','X 数字'),('numbers_y','Y 数字'),('title_x','X 标题显示'),('title_y','Y 标题显示')]:
            c=QW.QCheckBox(label);c.setChecked(axes.get(key,True));self.axis_checks[key]=c;form.addRow(c)
        self.axis_width=spin(axes.get('axis_width',1),.1,8,2);form.addRow('轴线宽度',self.axis_width)
        self.tick_controls={}
        for axis in ('x','y'):
            direction=QW.QComboBox()
            for text,key in [('向内','in'),('向外','out'),('双向','inout')]:direction.addItem(text,key)
            direction.setCurrentIndex(max(0,direction.findData(axes.get(axis+'_direction','in'))))
            major=QW.QSpinBox();major.setRange(0,20);major.setSpecialValueText('自动');major.setValue(axes.get(axis+'_major',0))
            minor=QW.QSpinBox();minor.setRange(0,9);minor.setValue(axes.get(axis+'_minor',0))
            every=QW.QSpinBox();every.setRange(1,10);every.setValue(axes.get(axis+'_labels_every',1))
            length=spin(axes.get(axis+'_length',4),0,15,1)
            fmt=QW.QComboBox()
            for text,key in [('普通数字','plain'),('科学计数法','scientific'),('指定小数位','decimal')]:fmt.addItem(text,key)
            fmt.setCurrentIndex(max(0,fmt.findData(axes.get(axis+'_format','scientific' if axis=='y' else 'plain'))))
            decimals=QW.QSpinBox();decimals.setRange(0,10);decimals.setValue(axes.get(axis+'_decimals',3));decimals.setEnabled(fmt.currentData()=='decimal');fmt.currentIndexChanged.connect(lambda i,f=fmt,d=decimals:d.setEnabled(f.currentData()=='decimal'))
            controls=dict(direction=direction,major=major,minor=minor,labels_every=every,length=length,format=fmt,decimals=decimals);self.tick_controls[axis]=controls
            box=QW.QGroupBox(axis.upper()+' 轴刻度与数字');f=QW.QFormLayout(box)
            for text,key in [('方向','direction'),('主刻度数（0 自动）','major'),('每格次刻度数','minor'),('每隔几个刻度显示数字','labels_every'),('刻度长度','length'),('数字格式','format'),('小数位数','decimals')]:f.addRow(text,controls[key])
            form.addRow(box)
        tabs.addTab(scrollable(page),'坐标轴与范围')
        page=QW.QWidget();form=QW.QFormLayout(page);self.series=QW.QComboBox()
        for sp in owner.visible:self.series.addItem(sp.name,sp.id)
        if owner.selected_object and owner.selected_object[0]=='curve':self.series.setCurrentIndex(max(0,self.series.findData(owner.selected_object[1])))
        self.color=QW.QLineEdit();colorrow=QW.QWidget();cl=QW.QHBoxLayout(colorrow);cl.setContentsMargins(0,0,0,0);cl.addWidget(self.color);cl.addWidget(button('选色…',self.pick_color));self.curve_width=spin(1.3,.1,12,2);self.size=spin(3,.5,20,1);self.offset=spin(0,-1e12,1e12,5)
        self.kind=QW.QComboBox();self.kind.addItem('线图','line');self.kind.addItem('点线图','both');self.kind.addItem('点图','points');self.kind.setCurrentIndex(max(0,self.kind.findData(view.get('plot_kind','line'))))
        for label,w in [('曲线',self.series),('颜色',colorrow),('线宽',self.curve_width),('点大小',self.size),('此条纵向显示偏移',self.offset),('整张图绘制方式',self.kind)]:form.addRow(label,w)
        self.offset.setEnabled(view.get('spacing_mode','free')=='free')
        self.legend=QW.QCheckBox('显示并允许拖动图例');self.legend.setChecked(style.get('legend',True));self.labels=QW.QCheckBox('显示谱名标签');self.labels.setChecked(style.get('left_labels',True));self.grid=QW.QCheckBox('显示网格');self.grid.setChecked(style.get('grid',False));self.legend_font=spin(view.get('legend_fontsize',max(6,style['fontsize']-3)),5,40,1);self.legend_title=QW.QLineEdit(view.get('legend_title',''));form.addRow(self.legend);form.addRow('图例字号',self.legend_font);form.addRow('图例标题',self.legend_title);form.addRow(self.labels);form.addRow(self.grid);tabs.addTab(page,'曲线与图例')
        page=QW.QWidget();form=QW.QFormLayout(page);self.figwidth=spin(style['width'],1,60,2);self.figheight=spin(style['height'],1,60,2);form.addRow('图宽（英寸）',self.figwidth);form.addRow('图高（英寸）',self.figheight);form.addRow(QW.QLabel('主视图适配保持上述横纵比；导出 DPI 与格式在保存窗口设置。'));form.addRow(button('添加文字注释…',owner.add_annotation));form.addRow(button('添加参考线…',owner.add_reference));tabs.addTab(page,'画布与注释')
        page=QW.QWidget();layout=QW.QVBoxLayout(page);layout.addWidget(QW.QLabel('注释位置可在主图拖动；取消“显示”可隐藏。'))
        self.notes=QW.QTableWidget();self.notes.setColumnCount(4);self.notes.setHorizontalHeaderLabels(['显示','注释文字','字号','颜色']);self.notes.setRowCount(len(view.get('annotations',[])))
        for row,item in enumerate(view.get('annotations',[])):
            visible=QW.QTableWidgetItem();visible.setCheckState(QC.Qt.Checked if item.get('visible',True) else QC.Qt.Unchecked);visible.setData(QC.Qt.UserRole,item['id']);self.notes.setItem(row,0,visible)
            for col,value in enumerate([item['text'],item.get('fontsize',12),item.get('color','#333333')],1):self.notes.setItem(row,col,QW.QTableWidgetItem(str(value)))
        self.notes.horizontalHeader().setSectionResizeMode(1,QW.QHeaderView.Stretch);layout.addWidget(self.notes)
        layout.addWidget(QW.QLabel('参考线：X 为竖线，Y 为横线；数值使用数据坐标。'));self.references=QW.QTableWidget();self.references.setColumnCount(4);self.references.setHorizontalHeaderLabels(['显示','X / Y','位置','颜色']);self.references.setRowCount(len(view.get('references',[])))
        for row,item in enumerate(view.get('references',[])):
            visible=QW.QTableWidgetItem();visible.setCheckState(QC.Qt.Checked if item.get('visible',True) else QC.Qt.Unchecked);visible.setData(QC.Qt.UserRole,item['id']);self.references.setItem(row,0,visible)
            for col,value in enumerate([item['axis'],item['value'],item.get('color','#8f7958')],1):self.references.setItem(row,col,QW.QTableWidgetItem(str(value)))
        self.references.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch);layout.addWidget(self.references);tabs.addTab(page,'对象编辑')
        root.addWidget(button('应用',self.apply,True));root.addWidget(button('关闭',self.accept));self.series.currentIndexChanged.connect(self.load_series);self.load_series()
    def load_series(self):
        sid=self.series.currentData();line=self.owner._data_artists.get(sid)
        style=self.owner.current_view().get('curves',{}).get(sid,{})
        self.color.setText(style.get('color',line.get_color() if line else '#487caa'));self.curve_width.setValue(style.get('linewidth',self.owner.project.style['linewidth']));self.size.setValue(style.get('markersize',2.7));self.offset.setValue(self.owner.offsets.get(sid,0))
    def pick_color(self):
        from PyQt5.QtGui import QColor
        c=QW.QColorDialog.getColor(QColor(self.color.text()),self)
        if c.isValid():self.color.setText(c.name())
    def apply(self):
        if self.xmin.value()>=self.xmax.value() or self.ymin.value()>=self.ymax.value():raise ValueError('坐标轴下限必须小于上限。')
        if self.xscale.currentText()=='log' and self.xmin.value()<=0 or self.yscale.currentText()=='log' and self.ymin.value()<=0:raise ValueError('对数轴范围必须为正。')
        if not is_color_like(self.color.text()):raise ValueError('颜色无效。')
        notes=[];references=[]
        for row in range(self.notes.rowCount()):
            text=self.notes.item(row,1).text();size=float(self.notes.item(row,2).text());color=self.notes.item(row,3).text()
            if not np.isfinite(size) or not 5<=size<=80 or not is_color_like(color):raise ValueError('注释字号或颜色无效。')
            notes.append((self.notes.item(row,0).data(QC.Qt.UserRole),dict(text=text,fontsize=size,color=color,visible=self.notes.item(row,0).checkState()==QC.Qt.Checked)))
        for row in range(self.references.rowCount()):
            axis=self.references.item(row,1).text().strip().lower();value=float(self.references.item(row,2).text());color=self.references.item(row,3).text()
            if axis not in ('x','y') or not np.isfinite(value) or not is_color_like(color):raise ValueError('参考线的方向、数值或颜色无效。')
            references.append((self.references.item(row,0).data(QC.Qt.UserRole),dict(axis=axis,value=value,color=color,visible=self.references.item(row,0).checkState()==QC.Qt.Checked)))
        owner=self.owner;before=owner.capture_view();view=owner.current_view();style=owner.project.style
        style.update(xlabel=self.xlabel.text(),ylabel=self.ylabel.text(),title=self.title.text(),fontsize=self.font.value(),width=self.figwidth.value(),height=self.figheight.value(),legend=self.legend.isChecked(),left_labels=self.labels.isChecked(),grid=self.grid.isChecked())
        sid=self.series.currentData()
        if sid:
            view.setdefault('curves',{})[sid]=dict(color=self.color.text(),linewidth=self.curve_width.value(),markersize=self.size.value())
            if view.get('spacing_mode','free')=='free':view.setdefault('free_offsets',{})[sid]=self.offset.value()
        view['plot_kind']=self.kind.currentData();view['axes']={key:c.isChecked() for key,c in self.axis_checks.items()};view['axes'].update(xscale=self.xscale.currentText(),yscale=self.yscale.currentText());view['limits']=[[self.xmin.value(),self.xmax.value()],[self.ymin.value(),self.ymax.value()]]
        view['axes']['axis_width']=self.axis_width.value()
        for axis,controls in self.tick_controls.items():
            for key,control in controls.items():view['axes'][axis+'_'+key]=control.currentData() if isinstance(control,QW.QComboBox) else control.value()
        view.update(legend_fontsize=self.legend_font.value(),legend_title=self.legend_title.text())
        for key,values in notes:next(a for a in view['annotations'] if a['id']==key).update(values)
        for key,values in references:next(a for a in view['references'] if a['id']==key).update(values)
        owner.load_style_controls();owner.commit_view(before,'编辑图形属性',redraw=True);owner.aspect_host.fit(style['width']/style['height'])
