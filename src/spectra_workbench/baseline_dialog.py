import copy
import numpy as np
from .ui_layout import AdaptiveDialog, scrollable, plot_scroll
from PyQt5 import QtCore as QC,QtWidgets as QW
from .baseline import anchor_baseline,source_for_baseline,seed_config,copy_anchor_positions
from .widgets import PlotWidget,button,note,table

class BaselineDialog(AdaptiveDialog):
    def __init__(self,spectra,project,parent=None):
        super().__init__(parent);self.spectra=spectra;self.project=project;self.changed=False;self.loading=False;self.drag_index=None
        self.configs={s.id:seed_config(s) for s in spectra}
        self.setWindowTitle('手工背底 · 折线 / 自然三次样条');self.resize(1130,780);self.setMinimumSize(900,600)
        root=QW.QHBoxLayout(self);controls=QW.QWidget();left=QW.QVBoxLayout(controls)
        self.controls_scroll=scrollable(controls,'baselineControlsScroll');self.controls_scroll.setMinimumWidth(270);self.controls_scroll.setMaximumWidth(430);root.addWidget(self.controls_scroll,1)
        self.plot=PlotWidget();self.plot.canvas.setMinimumHeight(420);self.plot.setMinimumHeight(470);self.plot_view=plot_scroll(self.plot,'baselinePlotViewport');root.addWidget(self.plot_view,3)
        self.plot.figure.clear();self.raw_ax=self.plot.figure.add_subplot(211);self.corrected_ax=self.plot.figure.add_subplot(212,sharex=self.raw_ax)
        self.select=QW.QComboBox()
        for sp in spectra:self.select.addItem(project.group_name(sp)+' / '+sp.name,sp.id)
        left.addWidget(self.select);self.method=QW.QComboBox();self.method.addItems(['折线 Polyline','自然三次样条 Spline']);left.addWidget(self.method)
        left.addWidget(note('上图：原谱与背底；下图：扣除预览。\n左键空白处添加锚点，拖动圆点调整；右键锚点可删除。亦可在表中输入精确坐标。'))
        self.grid=table(['锚点 X','背底 Y']);self.grid.setMinimumHeight(150);self.grid.setMaximumHeight(300);self.grid.setSelectionBehavior(QW.QAbstractItemView.SelectItems);left.addWidget(self.grid,1)
        left.addWidget(button('添加表格锚点',self.add_row));left.addWidget(button('删除所选锚点',self.remove_rows));left.addWidget(button('以两端重新初始化',self.reset_endpoints))
        left.addWidget(button('复制锚点 X 到作用范围（各谱取 Y）',self.copy_positions))
        left.addWidget(button('复制同一条背底 XY 到作用范围',self.copy_full))
        left.addWidget(note('初始两点只是边缘中位数的建议，请调整避开真实峰。锚点之外使用端点常数延伸；扣除后负值保留，不截断。'))
        self.message=note('');left.addWidget(self.message);left.addWidget(button('保存背底设置',self.commit,True));left.addWidget(button('取消',self.reject))
        self.select.currentIndexChanged.connect(self.load_current);self.method.currentIndexChanged.connect(self.method_changed);self.grid.itemChanged.connect(self.table_changed)
        self.plot.canvas.mpl_connect('button_press_event',self.press);self.plot.canvas.mpl_connect('motion_notify_event',self.move);self.plot.canvas.mpl_connect('button_release_event',self.release)
        self.load_current()
    def current(self):return next(s for s in self.spectra if s.id==self.select.currentData())
    def load_current(self,*args):
        self.loading=True;cfg=self.configs[self.current().id];self.method.setCurrentIndex(1 if cfg['method']=='spline' else 0);self.populate();self.loading=False;self.draw()
    def populate(self):
        cfg=self.configs[self.current().id];self.grid.blockSignals(True);self.grid.setRowCount(len(cfg['anchors']))
        for i,point in enumerate(cfg['anchors']):
            for j,value in enumerate(point):self.grid.setItem(i,j,QW.QTableWidgetItem(f'{value:.10g}'))
        self.grid.blockSignals(False)
    def table_values(self):
        anchors=[]
        for i in range(self.grid.rowCount()):
            row=[]
            for j in (0,1):
                item=self.grid.item(i,j)
                if item is None or not item.text().strip():raise ValueError('请填写每个锚点的 X 和 Y。')
                row.append(float(item.text()))
            anchors.append(row)
        return anchors
    def table_changed(self,*args):
        if self.loading:return
        try:
            points=self.table_values();source=source_for_baseline(self.current())
            anchor_baseline(source.x,points,self.configs[self.current().id]['method'])
            self.configs[self.current().id]['anchors']=sorted(points,key=lambda p:p[0]);self.populate();self.draw()
        except Exception as e:self.message.setText(str(e))
    def method_changed(self,*args):
        if self.loading:return
        self.configs[self.current().id]['method']='spline' if self.method.currentIndex() else 'polyline';self.draw()
    def draw(self):
        sp=self.current();source=source_for_baseline(sp);cfg=self.configs[sp.id];a,b=self.raw_ax,self.corrected_ax;a.clear();b.clear()
        a.plot(source.x,source.y,color='#536D86',lw=1,label='输入谱');pts=np.asarray(cfg['anchors'])
        if pts.size:a.plot(pts[:,0],pts[:,1],'o',color='#148B8D',mfc='white',ms=7,picker=8)
        try:
            bg=anchor_baseline(source.x,cfg['anchors'],cfg['method']);a.plot(source.x,bg,color='#148B8D',lw=1.8,label='手工背底')
            b.plot(source.x,source.y-bg,color='#B44F55',lw=1);b.axhline(0,color='#9CA7B1',lw=.7,ls='--')
            self.message.setText(f'{len(cfg["anchors"])} 个锚点；预览尚未改变光谱数据。')
        except Exception as e:self.message.setText(str(e))
        a.set_ylabel('Intensity');b.set(xlabel=self.project.style['xlabel'],ylabel='After subtraction');a.legend(fontsize=8)
        for ax in (a,b):ax.tick_params(direction='in',top=True,right=True)
        self.plot.canvas.draw_idle()
    def press(self,event):
        if event.inaxes!=self.raw_ax or event.xdata is None or self.plot.toolbar.mode:return
        cfg=self.configs[self.current().id];pts=cfg['anchors'];near=[]
        for i,(x,y) in enumerate(pts):
            px=self.raw_ax.transData.transform((x,y));distance=np.hypot(event.x-px[0],event.y-px[1])
            if distance<14:near.append((distance,i))
        if event.button==3:
            if near:pts.pop(min(near)[1]);self.populate();self.draw()
            return
        if event.button!=1:return
        if near:self.drag_index=min(near)[1];return
        source=source_for_baseline(self.current())
        if source.x[0]<=event.xdata<=source.x[-1]:
            pts.append([float(event.xdata),float(event.ydata)]);pts.sort(key=lambda p:p[0]);self.populate();self.draw()
    def move(self,event):
        if self.drag_index is None or event.inaxes!=self.raw_ax or event.xdata is None:return
        pts=self.configs[self.current().id]['anchors'];i=self.drag_index;source=source_for_baseline(self.current());eps=np.ptp(source.x)*1e-9
        low=pts[i-1][0]+eps if i else source.x[0];high=pts[i+1][0]-eps if i+1<len(pts) else source.x[-1]
        pts[i]=[float(np.clip(event.xdata,low,high)),float(event.ydata)];self.populate();self.draw()
    def release(self,event):self.drag_index=None
    def add_row(self):
        cfg=self.configs[self.current().id];source=source_for_baseline(self.current());xs=sorted(p[0] for p in cfg['anchors'])
        if len(xs)>=2:
            i=int(np.argmax(np.diff(xs)));x=(xs[i]+xs[i+1])/2
        else:x=float(np.mean(source.x))
        cfg['anchors'].append([x,float(np.interp(x,source.x,source.y))]);cfg['anchors'].sort(key=lambda p:p[0]);self.populate();self.draw()
    def remove_rows(self):
        ids=sorted({i.row() for i in self.grid.selectedIndexes()},reverse=True);pts=self.configs[self.current().id]['anchors']
        for i in ids:pts.pop(i)
        self.populate();self.draw()
    def reset_endpoints(self):
        sp=self.current();source=source_for_baseline(sp);n=max(2,len(source.x)//50)
        self.configs[sp.id]['anchors']=[[float(source.x[0]),float(np.median(source.y[:n]))],[float(source.x[-1]),float(np.median(source.y[-n:]))]]
        self.populate();self.draw()
    def valid_current(self):
        points=self.table_values();cfg=copy.deepcopy(self.configs[self.current().id]);cfg['anchors']=sorted(points,key=lambda p:p[0])
        anchor_baseline(source_for_baseline(self.current()).x,cfg['anchors'],cfg['method']);return cfg
    def copy_positions(self):
        cfg=self.valid_current();drafts={}
        for sp in self.spectra:drafts[sp.id]=copy_anchor_positions(cfg,sp)
        drafts[self.current().id]=cfg;self.configs.update(drafts);self.load_current();self.message.setText('已将锚点 X 复制到所有目标谱，各谱 Y 取附近 5 点中位数。请逐谱检查。')
    def copy_full(self):
        cfg=self.valid_current();drafts={}
        for sp in self.spectra:
            new=copy.deepcopy(cfg);new['source_step']=source_for_baseline(sp).id
            anchor_baseline(source_for_baseline(sp).x,new['anchors'],new['method']);drafts[sp.id]=new
        self.configs.update(drafts);self.message.setText('已复制完全相同的背底 XY；尚未扣除。')
    def commit(self):
        self.configs[self.current().id]=self.valid_current()
        for sp in self.spectra:anchor_baseline(source_for_baseline(sp).x,self.configs[sp.id]['anchors'],self.configs[sp.id]['method'])
        for sp in self.spectra:sp.metadata['manual_baseline']=copy.deepcopy(self.configs[sp.id])
        self.project.record('设置手工背底',spectra=self.configs);self.changed=True;self.accept()
