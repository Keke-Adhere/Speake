import copy
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from matplotlib.path import Path as MPath
from matplotlib.patches import Polygon as PolygonPatch
from matplotlib.widgets import LassoSelector,PolygonSelector
from .core import uid
from .plotting import PlottingMixin
from .speake_data import index_ranges,screen_reference_y
from .widgets import spin,button,note

class CanvasMixin:
    def latest_fit(self,sp):
        return None if self.stage=='raw' else PlottingMixin.latest_fit(self,sp)
    def display_spectra(self):
        members=self.workspace_spectra();checked=set(self.checked_ids());current=self.current(False)
        members=[s for s in members if s.id in checked]
        if self.only_current.isChecked():members=[current] if current and current in members else members[:1]
        if getattr(self,'data_version','current')=='raw':
            proxies=[]
            for s in members:proxy=copy.copy(s);proxy.current=0;proxies.append(proxy)
            return proxies
        return members
    def prepare_transforms(self):
        self.visible=self.display_spectra();fig=self.figure_record();view=fig.setdefault('view',{}) if fig else self.workspace_state.setdefault('scratch_view',{})
        extra=view.get('offsets',{});overlay=self.presentation.currentData() in ('overlay','single');order=fig['inputs'] if fig else [s.id for s in self.workspace_spectra()]
        free=view.get('spacing_mode','free')=='free';stored=view.setdefault('free_offsets',{})
        self.offsets={}
        for i,s in enumerate(self.visible):
            base=(order.index(s.id) if s.id in order else i)*self.offset.value()
            stored.setdefault(s.id,base+extra.get(s.id,0.));self.offsets[s.id]=0. if overlay else stored[s.id] if free else base
        self.scales={}
        for s in self.visible:
            v=s.data.y[np.isfinite(s.data.y)];self.scales[s.id]=(float(v.min()),max(float(np.ptp(v)),1e-15)) if self.norm_view.isChecked() and len(v) else (0.,1.)
    def draw(self,preserve=False):
        if not getattr(self,'_speake_ready',False):return
        if self.document_mode=='table':return
        selector_mode=self.mode;self.stop_selectors();ax=self.plot.ax;limits=(ax.get_xlim(),ax.get_ylim());had=bool(ax.lines)
        self.prepare_transforms();ax.clear();self._data_artists={};self._annotation_artists={}
        if not self.visible:
            ax.set_axis_off();ax.text(.5,.55,'导入数据，或在图件下勾选要显示的曲线',ha='center',va='center',transform=ax.transAxes,color='#53606c',fontsize=11);self.plot.canvas.draw_idle();return
        PlottingMixin.render_stack(self,ax,interactive=True)
        view=self.current_view();kind=view.get('plot_kind','line');styles=view.get('curves',{})
        used=set()
        for sp in self.visible:
            label=self.project.group_name(sp)+' / '+sp.name
            line=next((l for l in ax.lines if l.get_label()==label and id(l) not in used),None)
            if line is not None:
                used.add(id(line));self._data_artists[sp.id]=line;line.set_gid(sp.id);style=styles.get(sp.id,{})
                if style.get('color'):line.set_color(style['color'])
                line.set_linewidth(style.get('linewidth',self.project.style['linewidth']));line.set_marker('o' if kind in ('points','both') else '');line.set_markersize(style.get('markersize',2.7));line.set_linestyle('' if kind=='points' else style.get('linestyle','-'))
                if self.selected_object==('curve',sp.id):line.set_linewidth(line.get_linewidth()+.8)
        labels=[a for a in ax.texts if a.get_text() and getattr(a,'xycoords',None)==('axes fraction','data')]
        for sp,a in zip(self.visible,labels):
            saved=view.get('labels',{}).get(sp.id,{})
            if 'position' in saved:a.set_position(saved['position'])
            if 'text' in saved:a.set_text(saved['text'])
            self._annotation_artists[('label',sp.id)]=a
        for entry in view.get('annotations',[]):
            if not entry.get('visible',True):continue
            a=ax.text(*entry['position'],entry['text'],transform=ax.transAxes,fontsize=entry.get('fontsize',12),color=entry.get('color','#333'));self._annotation_artists[('text',entry['id'])]=a
        self._reference_artists={}
        for r in view.get('references',[]):
            if not r.get('visible',True):continue
            line=(ax.axvline if r['axis']=='x' else ax.axhline)(r['value'],color=r.get('color','#8f7958'),ls='--',lw=1.1);self._reference_artists[r['id']]=line
        for op in self.screen_regions():
            if op.get('visible',True) and op.get('vertices'):
                ax.add_patch(PolygonPatch(op['vertices'],closed=True,fill=False,edgecolor='#b29562',linewidth=1,linestyle='--',zorder=12))
        axes=view.get('axes',{})
        for edge in ('left','right','top','bottom'):ax.spines[edge].set_visible(axes.get('border_'+edge,True))
        ax.tick_params(left=axes.get('tick_left',True),right=axes.get('tick_right',True),top=axes.get('tick_top',True),bottom=axes.get('tick_bottom',True),labelleft=axes.get('numbers_y',True),labelbottom=axes.get('numbers_x',True))
        if not axes.get('title_x',True):ax.set_xlabel('')
        if not axes.get('title_y',True):ax.set_ylabel('')
        if axes.get('xscale','linear')=='log' and ax.get_xlim()[1]>0:ax.set_xscale('log')
        if axes.get('yscale','linear')=='log' and ax.get_ylim()[1]>0:ax.set_yscale('log')
        if preserve and had:ax.set_xlim(limits[0]);ax.set_ylim(limits[1])
        elif view.get('limits'):ax.set_xlim(view['limits'][0]);ax.set_ylim(view['limits'][1])
        from .speake_axes import apply_axes
        apply_axes(ax,axes)
        legend=ax.get_legend()
        if legend:
            legend.set_title(view.get('legend_title',''))
            for text in legend.get_texts():text.set_fontsize(view.get('legend_fontsize',max(6,self.project.style['fontsize']-3)))
            if view.get('legend_loc') is not None:legend.set_loc(tuple(view['legend_loc']) if isinstance(view['legend_loc'],list) else view['legend_loc'])
            legend.set_draggable(True)
        if self.preview:
            pass
        self.mode=selector_mode
        if selector_mode=='screen_lasso':self.selector=LassoSelector(ax,self.region_selected,props=dict(color='#d4ab68',linewidth=1.4),useblit=True)
        elif selector_mode=='screen_polygon':self.selector=PolygonSelector(ax,self.region_selected,props=dict(color='#d4ab68',linewidth=1.4),useblit=True)
        self.plot.toolbar._actions['back'].setEnabled(bool(self.command_past) or bool(self.current(False) and self.current(False).data.parent));self.plot.toolbar._actions['forward'].setEnabled(bool(self.command_future))
        self.plot.canvas.draw_idle()
    def stop_selectors(self):
        for name in ('selector','lasso'):
            obj=getattr(self,name,None)
            if obj:
                obj.disconnect_events();setattr(self,name,None)
    def set_mode(self,mode):
        self.stop_selectors();self.mode=mode;self.drag_state=None;self.draw_gesture=None
        if hasattr(self,'plot') and self.plot.toolbar.mode:
            if getattr(self.plot.toolbar.mode,'name','')=='ZOOM':self.plot.toolbar.zoom()
            else:self.plot.toolbar.pan()
        if getattr(self,'_speake_ready',False):self.draw(preserve=True);self.status_text.setText({'point':'点击一个数据点，将该点 Y 置空。','screen_polygon':'逐点画多边形，点首点或双击闭合；Esc 取消。','screen_lasso':'按住鼠标画封闭区域，松开后选择圈内点。','screen_rect':'拖动绘制矩形区域。','screen_square':'拖动绘制正方形区域。','screen_circle':'拖动绘制圆形区域。','screen_ellipse':'拖动绘制椭圆区域。','curve':'拖动单条曲线调整纵向显示偏移。'}.get(mode,'点击对象选择；空白处或 Esc 取消选择；双击编辑图形。'))
    def nearest_hit(self,event):
        if event.x is None or event.y is None:return None
        best=(13.,None)
        for sp in self.visible:
            valid=np.isfinite(sp.data.y)
            if not valid.any():continue
            xy=self.plot.ax.transData.transform(np.c_[sp.data.x[valid],self.transform(sp,sp.data.y[valid])]);distance=np.sum((xy-[event.x,event.y])**2,axis=1);i=int(distance.argmin());d=float(np.sqrt(distance[i]))
            if d<best[0]:best=(d,(sp,int(np.flatnonzero(valid)[i])))
        return best[1]
    def canvas_click(self,event):
        if not getattr(self,'_speake_ready',False) or self.busy:return
        if event.dblclick and event.button==1:
            if self.mode=='screen_polygon':return
            self.open_graph_properties();return
        if event.button!=1:return
        if self.plot.toolbar.mode:
            self._navigation_before=self.capture_view();return
        if event.inaxes!=self.plot.ax or event.xdata is None:
            self.selected_object=None;self.draw(preserve=True);return
        if self.mode in ('peak','track','guide'):return super().canvas_click(event)
        if self.mode in ('screen_lasso','screen_polygon'):return
        if self.mode.startswith('screen_'):
            self.draw_gesture=dict(mode=self.mode,start=(event.x,event.y),end=(event.x,event.y));return
        legend=self.plot.ax.get_legend()
        if legend and legend.contains(event)[0]:self._legend_before=self.capture_view();return
        hit=self.nearest_hit(event)
        if self.mode=='point':
            if hit:
                sp,j=hit
                if sp not in self.targets():return
                self.apply_data_ops({sp.id:dict(kind='mask',id=uid(),name='单点屏蔽',ranges=[[j,j]],active=True,visible=False)},'单点屏蔽：Y 置空')
            return
        if self.mode=='zoom_out':
            before=self.capture_view();ax=self.plot.ax
            for lim,setter,anchor in [(ax.get_xlim(),ax.set_xlim,event.xdata),(ax.get_ylim(),ax.set_ylim,event.ydata)]:setter(anchor+(np.asarray(lim)-anchor)*1.6)
            self.commit_view(before,'缩小视图');return
        for key,a in self._annotation_artists.items():
            if a.contains(event)[0]:self.selected_object=key;self.drag_state=dict(kind='speake_annotation',key=key,start=(event.x,event.y),position=a.get_position(),before=self.capture_view());return
        for key,line in self._reference_artists.items():
            if line.contains(event)[0]:self.selected_object=('reference',key);self.drag_state=dict(kind='speake_reference',key=key,before=self.capture_view());return
        if hit:
            sp,j=hit;new=('curve',sp.id);same=self.selected_object==new;self.selected_object=None if same else new;self.select_spectrum(sp.id)
            if self.mode=='curve':self.drag_state=dict(kind='speake_curve',sid=sp.id,start=(event.x,event.y),offset=self.current_view().get('offsets',{}).get(sp.id,0.),before=self.capture_view(),moved=False)
            self.draw(preserve=True)
        else:self.selected_object=None;self.draw(preserve=True)
    def canvas_motion(self,event):
        if getattr(self,'_legend_before',None):return
        if getattr(self,'draw_gesture',None):
            if event.x is None:return
            self.draw_gesture['end']=(event.x,event.y);self.draw_shape_preview();return
        d=self.drag_state
        if not d or not d['kind'].startswith('speake_'):return super().canvas_motion(event)
        if event.xdata is None or event.ydata is None:return
        view=self.current_view();ax=self.plot.ax
        if d['kind']=='speake_curve':
            start=ax.transData.inverted().transform(d['start']);delta=event.ydata-start[1];view.setdefault('offsets',{})[d['sid']]=d['offset']+float(delta);d['moved']|=abs(event.y-d['start'][1])>2
        elif d['kind']=='speake_reference':
            r=next(r for r in view['references'] if r['id']==d['key']);r['value']=float(event.xdata if r['axis']=='x' else event.ydata)
        elif d['kind']=='speake_annotation':
            key=d['key'];dx,dy=event.x-d['start'][0],event.y-d['start'][1]
            if key[0]=='label':view.setdefault('labels',{}).setdefault(key[1],{})['position']=[d['position'][0]+dx*72/self.plot.figure.dpi,d['position'][1]+dy*72/self.plot.figure.dpi]
            else:
                p=ax.transAxes.inverted().transform((event.x,event.y));next(a for a in view['annotations'] if a['id']==key[1])['position']=list(map(float,p))
        self.draw(preserve=True)
    def canvas_release(self,event):
        if getattr(self,'_legend_before',None):
            before=self._legend_before;self._legend_before=None
            def save_location():
                legend=self.plot.ax.get_legend()
                if legend:
                    location=legend._loc;self.current_view()['legend_loc']=list(map(float,location)) if isinstance(location,tuple) else location;self.commit_view(before,'移动图例')
            QC.QTimer.singleShot(0,save_location);return
        if getattr(self,'draw_gesture',None):
            g=self.draw_gesture;self.draw_gesture=None;verts=self.shape_vertices(g)
            if len(verts)>=3:self.region_selected(verts)
            return
        d=self.drag_state
        if d and d['kind'].startswith('speake_'):
            self.drag_state=None;self.commit_view(d['before'],'图形对象编辑');return
        if getattr(self,'_navigation_before',None):
            before=self._navigation_before;self._navigation_before=None;QC.QTimer.singleShot(0,lambda:self.commit_view(before,'视图变化'));return
        return super().canvas_release(event)
    def shape_vertices(self,g):
        a=np.array(g['start']);b=np.array(g['end']);delta=b-a
        if np.linalg.norm(delta)<4:return []
        if g['mode'] in ('screen_circle','screen_square'):
            size=min(abs(delta));b=a+np.sign(delta)*size
        if g['mode'] in ('screen_circle','screen_ellipse'):
            center=(a+b)/2;r=abs(b-a)/2;t=np.linspace(0,2*np.pi,65);p=center+np.c_[np.cos(t)*r[0],np.sin(t)*r[1]]
        else:p=np.array([a,[b[0],a[1]],b,[a[0],b[1]],a])
        return self.plot.ax.transData.inverted().transform(p)
    def draw_shape_preview(self):
        if getattr(self,'_shape_artist',None):
            try:self._shape_artist.remove()
            except (ValueError,NotImplementedError):pass
        vertices=self.shape_vertices(self.draw_gesture)
        if len(vertices):self._shape_artist=PolygonPatch(vertices,closed=True,edgecolor='#b08d54',facecolor='#d9bd7c',alpha=.3,zorder=20);self.plot.ax.add_patch(self._shape_artist);self.plot.canvas.draw_idle()
    def region_selected(self,vertices):
        if self.stage!='clean':return
        vertices=np.asarray(vertices,float)
        if len(vertices)<3:return
        if not np.array_equal(vertices[0],vertices[-1]):vertices=np.vstack([vertices,vertices[0]])
        path=MPath(vertices,closed=True);targets={s.id for s in self.targets()};operations={};identifier=uid()
        for sp in self.visible:
            if sp.id not in targets:continue
            reference=screen_reference_y(sp);mask=path.contains_points(np.c_[sp.data.x,self.transform(sp,reference)],radius=1e-10)&np.isfinite(reference)
            if mask.any():operations[sp.id]=dict(kind='mask',id=identifier,name='区域屏蔽',shape=self.mode,vertices=vertices.tolist(),ranges=index_ranges(mask),active=True,visible=True)
        if not operations:self.status_text.setText('所画区域内没有作用范围中的有效点。');self.draw(preserve=True);return
        self.apply_data_ops(operations,'区域屏蔽：Y 置空');self.mode='browse';self.draw(preserve=True)
    def scroll_zoom(self,event):
        if event.inaxes!=self.plot.ax:return
        before=self.capture_view();self.plot.zoom_wheel(event);self.commit_view(before,'滚轮缩放')
    def graph_context(self,position):
        menu=QW.QMenu(self);menu.addAction('适配整个画布（保持横纵比）',lambda:self.aspect_host.fit(self.project.style['width']/self.project.style['height']));menu.addAction('编辑范围、坐标轴、比例与颜色…',self.open_graph_properties);menu.addAction('添加文字注释…',self.add_annotation);menu.addAction('添加参考线…',self.add_reference);menu.addSeparator();menu.addAction('导出高清图形…',self.plot.toolbar.save_figure);menu.exec_(self.plot.canvas.mapToGlobal(position))
    def open_graph_properties(self):
        from .speake_properties import GraphProperties
        dialog=GraphProperties(self);dialog.exec_()
    def add_annotation(self):
        text,ok=QW.QInputDialog.getText(self,'文字注释','注释文字')
        if ok and text:
            before=self.capture_view();self.current_view().setdefault('annotations',[]).append(dict(id=uid(),text=text,position=[.1,.9],fontsize=12,color='#333333'));self.commit_view(before,'添加文字注释',redraw=True)
    def add_reference(self):
        value,ok=QW.QInputDialog.getDouble(self,'参考线','竖向参考线 X',float(np.mean(self.plot.ax.get_xlim())),-1e12,1e12,6)
        if ok:
            before=self.capture_view();self.current_view().setdefault('references',[]).append(dict(id=uid(),axis='x',value=value,color='#8f7958'));self.commit_view(before,'添加参考线',redraw=True)
