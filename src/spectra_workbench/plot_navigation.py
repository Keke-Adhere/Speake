"""Shared axis-specific navigation for every Matplotlib view."""
import numpy as np
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT
from matplotlib.collections import PathCollection, LineCollection


def visible_values(ax, target, restricted=True):
    other = 0 if target == 'y' else 1
    selected = 1-other
    low, high = sorted(ax.get_xlim() if target == 'y' else ax.get_ylim())
    values=[]
    def collect(points, interpolate=False):
        points=np.asarray(points,dtype=float)
        if points.ndim!=2 or points.shape[1]!=2:return
        valid=np.isfinite(points).all(axis=1)
        inside=valid & ((points[:,other]>=low)&(points[:,other]<=high) if restricted else True)
        values.extend(points[inside,selected])
        if restricted and interpolate and len(points)>1:
            a,b=points[:-1],points[1:]
            good=valid[:-1]&valid[1:]
            for edge in (low,high):
                mask=good & (np.minimum(a[:,other],b[:,other])<=edge) & (np.maximum(a[:,other],b[:,other])>=edge) & (a[:,other]!=b[:,other])
                aa,bb=a[mask],b[mask]
                values.extend(aa[:,selected]+(edge-aa[:,other])/(bb[:,other]-aa[:,other])*(bb[:,selected]-aa[:,selected]))
    for line in ax.lines:
        if line.get_visible() and line.get_transform()==ax.transData:
            collect(np.c_[line.get_xdata(orig=False),line.get_ydata(orig=False)],line.get_linestyle() not in ('None','none','',' '))
    for artist in ax.collections:
        if not artist.get_visible():continue
        if isinstance(artist,PathCollection):collect(np.ma.filled(artist.get_offsets(),np.nan))
        elif isinstance(artist,LineCollection):
            for segment in artist.get_segments():collect(segment,True)
    values=np.asarray(values,dtype=float)
    values=values[np.isfinite(values)]
    if (ax.get_yscale() if target=='y' else ax.get_xscale())=='log':values=values[values>0]
    return values


def adapt_axis(ax,target,restricted=True,values=None):
    values=visible_values(ax,target,restricted) if values is None else values
    if not len(values):return False
    low,high=float(values.min()),float(values.max())
    scale=ax.get_yscale() if target=='y' else ax.get_xscale()
    if scale=='log':
        pad=max((np.log10(high)-np.log10(low))*.06,.025)
        limits=(10**(np.log10(low)-pad),10**(np.log10(high)+pad))
    else:
        pad=(high-low)*.06 if high>low else max(abs(low)*.03,1e-6)
        limits=(low-pad,high+pad)
    if (ax.yaxis_inverted() if target=='y' else ax.xaxis_inverted()):limits=limits[::-1]
    (ax.set_ylim if target=='y' else ax.set_xlim)(limits)
    return True


def adapt_figure(figure,target,restricted=True):
    done=set()
    for ax in figure.axes:
        if ax in done:continue
        shared=ax.get_shared_y_axes() if target=='y' else ax.get_shared_x_axes()
        axes=[s for s in shared.get_siblings(ax) if s in figure.axes]
        done.update(axes)
        values=np.concatenate([visible_values(s,target,restricted) for s in axes])
        adapt_axis(ax,target,restricted,values)


class SpectraToolbar(NavigationToolbar2QT):
    toolitems=(
        ('Auto','Auto：自动显示全部数据','home','home'),
        ('横向重标','仅适配横向 X，保持当前纵向范围','home','fit_x'),
        ('纵向重标','仅适配纵向 Y，保持当前横向范围','home','fit_y'),
        (None,None,None,None),
        ('撤销视图','撤销上一次视图变化，不修改数据','back','back'),
        ('重做视图','重做视图变化，不修改数据','forward','forward'),
        (None,None,None,None),
        ('平移','拖动平移图形','move','pan'),
        ('框选缩放','框选缩放；右侧小箭头可选择 XY / 单轴模式','zoom_to_rect','zoom'),
        ('编辑图形','编辑图例、点、线与误差棒样式','subplots','edit_plot'),
        ('保存图','保存当前图形','filesave','save_figure'),
    )

    def __init__(self,canvas,plot):
        self.plot=plot
        super().__init__(canvas,plot,coordinates=False)
        self.setIconSize(QC.QSize(22,22));self.setToolButtonStyle(QC.Qt.ToolButtonIconOnly)
        self.setMovable(False)
        for key,action in self._actions.items():action.setIcon(self.symbol(key))
        self._actions['edit_plot'].setVisible(False)
        self.zoom_menu=QW.QMenu(self);group=QW.QActionGroup(self);self.mode_actions=[]
        for i,text in enumerate(('框选 / 滚轮同时调整 XY','只选 X，纵向自动适配','只选 Y，横向自动适配')):
            action=self.zoom_menu.addAction(text);action.setCheckable(True);group.addAction(action)
            action.triggered.connect(lambda checked,index=i:self.select_direction(index));self.mode_actions.append(action)
        self.mode_actions[0].setChecked(True)
        zoom_button=self.widgetForAction(self._actions['zoom']);zoom_button.setMenu(self.zoom_menu)
        zoom_button.setPopupMode(QW.QToolButton.MenuButtonPopup)
        zoom_button.setMinimumWidth(46)

    def symbol(self,kind):
        ratio=max(4.,self.devicePixelRatioF());pixmap=QG.QPixmap(round(24*ratio),round(24*ratio));pixmap.setDevicePixelRatio(ratio);pixmap.fill(QC.Qt.transparent)
        painter=QG.QPainter(pixmap);painter.setRenderHint(QG.QPainter.Antialiasing)
        pen=QG.QPen(QG.QColor('#E0E5EB'),1.7);pen.setCapStyle(QC.Qt.RoundCap);pen.setJoinStyle(QC.Qt.RoundJoin);painter.setPen(pen)
        def line(a,b,c,d):painter.drawLine(QC.QPointF(a,b),QC.QPointF(c,d))
        def arrow(a,b,c,d):
            line(a,b,c,d);v=np.array([c-a,d-b],float);v=v/np.linalg.norm(v);normal=np.array([-v[1],v[0]])
            for sign in (-1,1):
                end=np.array([c,d])-v*4+normal*sign*3;line(c,d,*end)
        if kind=='home':
            painter.drawRect(QC.QRectF(2,2,20,20));line(6,12,18,12);line(12,6,12,18)
            for a,b,c,d,e,f in ((8,10,6,12,8,14),(16,10,18,12,16,14),(10,8,12,6,14,8),(10,16,12,18,14,16)):
                line(a,b,c,d);line(c,d,e,f)
        elif kind=='fit_x':
            line(3,4,3,20);line(21,4,21,20);arrow(12,12,6,12);arrow(12,12,18,12)
        elif kind=='fit_y':
            line(4,3,20,3);line(4,21,20,21);arrow(12,12,12,6);arrow(12,12,12,18)
        elif kind in ('back','forward'):
            arrow(20,12,4,12) if kind=='back' else arrow(4,12,20,12)
        elif kind=='pan':
            for end in ((3,12),(21,12),(12,3),(12,21)):arrow(12,12,*end)
        elif kind=='zoom':
            dashed=QG.QPen(pen);dashed.setStyle(QC.Qt.DashLine);painter.setPen(dashed);painter.drawRect(QC.QRectF(2,2,13,13));painter.setPen(pen)
            painter.drawEllipse(QC.QRectF(11,11,9,9));line(19,19,23,23)
        elif kind=='save_figure':
            painter.drawRect(QC.QRectF(3,3,18,18));painter.drawRect(QC.QRectF(7,3,10,6));painter.drawRect(QC.QRectF(7,14,10,7))
        elif kind=='edit_plot':
            for y,x in ((5,8),(12,16),(19,10)):
                line(3,y,21,y);painter.drawRect(QC.QRectF(x-2,y-2,4,4))
        painter.end();return QG.QIcon(pixmap)

    def select_direction(self,index):
        self.plot.zoom_direction.setCurrentIndex(index)
        if getattr(self.mode,'name','')!='ZOOM':self.zoom()

    def sync_direction(self,index):
        self.mode_actions[index].setChecked(True)
        self._actions['zoom'].setToolTip(('框选缩放：XY 模式','框选缩放：只选 X，自动适配 Y','框选缩放：只选 Y，自动适配 X')[index]+'；点击右侧小箭头切换')

    def fit_x(self):self.plot.adapt('x')
    def fit_y(self):self.plot.adapt('y')
    def edit_plot(self):
        callback=getattr(self.plot,'editor_callback',None)
        if callback:callback()
    def save_figure(self,*args):
        from .figure_export import FigureExportDialog
        dialog=FigureExportDialog(self.plot,self.plot);dialog.exec_()

    def push_current(self):
        current=self._nav_stack()
        axes=self.canvas.figure.axes
        if current is not None and len(current)==len(axes) and all(ax in current and current[ax][0]==ax._get_view() for ax in axes):
            self.set_history_buttons();return
        super().push_current()

    def _key(self,event):
        mode=self.plot.zoom_direction.currentData() if hasattr(self.plot,'zoom_direction') else 'xy'
        if mode!='xy':event.key=mode
        return event.key if mode=='xy' and event.key in ('x','y') else mode

    def press_zoom(self,event):
        self._key(event);super().press_zoom(event)

    def drag_zoom(self,event):
        self._key(event);super().drag_zoom(event)

    def release_zoom(self,event):
        mode=self._key(event);active=self._zoom_info is not None
        super().release_zoom(event)
        if active and mode!='xy':self.plot.adapt('y' if mode=='x' else 'x')

    def home(self,*args):
        self.plot.reset_all()
