from __future__ import annotations
import copy
import json
from pathlib import Path
import numpy as np
from PyQt5 import QtWidgets as QW
from matplotlib.figure import Figure
from matplotlib.path import Path as MplPath
from matplotlib.widgets import LassoSelector
from matplotlib.colors import is_color_like
from matplotlib.patches import ConnectionPatch
from .core import profile,DEFAULT_STYLE
from .dataio import numbers,safe_name
from .widgets import PlotWidget,button,note
from .ui_layout import AdaptiveDialog,plot_scroll,scrollable

class PlottingMixin:
    def display_spectra(self):
        ids=set(self.checked_ids());cur=self.current(False)
        if self.only_current.isChecked():return [cur] if cur else []
        return [s for s in self.project.active_spectra() if s.id in ids]
    def latest_fit(self,sp):
        return next((f for f in reversed(self.project.fits) if f['spectrum_id']==sp.id and f['step_id']==sp.data.id),None)
    def transform(self,sp,y,offset=True):
        return (np.asarray(y)-self.scales.get(sp.id,(0,1))[0])/self.scales.get(sp.id,(0,1))[1]+(self.offsets.get(sp.id,0) if offset else 0)
    def prepare_transforms(self):
        self.visible=self.display_spectra();self.offsets={s.id:i*self.offset.value() for i,s in enumerate(self.visible)};self.scales={}
        for s in self.visible:self.scales[s.id]=(float(s.data.y.min()),max(float(np.ptp(s.data.y)),1e-15)) if self.norm_view.isChecked() else (0.,1.)
    def draw(self,preserve=False):
        if not hasattr(self,'plot'):return
        if not preserve:self.plot.toolbar.update()
        if self.lasso:
            self.lasso.disconnect_events();self.lasso=None
        ax=self.plot.ax;limits=(ax.get_xlim(),ax.get_ylim());had=bool(ax.lines)
        self.prepare_transforms();ax.clear();self.render_stack(ax,interactive=True)
        if preserve and had and self.visible:ax.set_xlim(limits[0]);ax.set_ylim(limits[1])
        if self.mode=='lasso':
            self.lasso=LassoSelector(ax,self.on_lasso,props=dict(color='#DC4848',linewidth=1.4),useblit=True)
        self.plot.canvas.draw_idle()
    def render_stack(self,ax,interactive=False):
        if getattr(self,'_fitui_ready',False) and getattr(self,'stage',None)=='fit':
            return self.render_fit_layers(ax,interactive)
        style=self.project.style;colors=style['colors'];fs=style['fontsize'];cur=self.current(False)
        if not self.visible:
            if interactive:self.plot.message('把光谱整理成可追溯的数据项目','导入 · 清洗 · 峰位追踪 · 拟合 · 绘图','点击“帮助 → 示例项目”开始体验')
            return
        for i,sp in enumerate(self.visible):
            color=self.curve_color(sp) if hasattr(self,'curve_color') else colors[i%len(colors)];x,y=sp.data.x,sp.data.y
            ax.plot(x,self.transform(sp,y),color=color,lw=style['linewidth']*(1.25 if interactive and cur and cur.id==sp.id else 1),label=self.project.group_name(sp)+' / '+sp.name,zorder=2)
            if self.raw_view.isChecked():
                raw=sp.steps[0];ax.plot(raw.x,self.transform(sp,raw.y),color='#99A5B2',lw=.7,alpha=.55,zorder=1)
            if interactive and sp.id in self.preview:
                r=self.preview[sp.id];ax.plot(r['x'],self.transform(sp,r['y']),color='#F08B2D',lw=1.8,zorder=4)
            if interactive and sp.id in self.noise_masks and len(self.noise_masks[sp.id])==len(x):
                m=self.noise_masks[sp.id];ax.scatter(x[m],self.transform(sp,y[m]),s=16,c='#DC4848',zorder=7)
            fit=self.latest_fit(sp)
            if fit:
                xx=np.array(fit['x']);base=np.array(fit['baseline'])
                virtual_background=np.asarray(fit.get('manual_baseline',np.zeros_like(xx))) if 'peak_revision' in fit else np.zeros_like(xx)
                base=base+virtual_background
                ax.plot(xx,self.transform(sp,np.asarray(fit['fitted'])+virtual_background),color=color if 'peak_revision' in fit else '#A52F34',lw=1.5,zorder=4)
                if style.get('components',True):
                    ax.plot(xx,self.transform(sp,base),color='#223B50',lw=.8)
                    for j,c in enumerate(fit['components']):
                        if 'peak_revision' in fit:
                            from .speake_fitting import color as peak_color
                            col=peak_color(fit['options']['peaks'][j],j)
                        else:col=colors[j%len(colors)]
                        yy=base+np.array(c)
                        if 'peak_revision' not in fit:ax.fill_between(xx,self.transform(sp,base),self.transform(sp,yy),color=col,alpha=.13)
                        ax.plot(xx,self.transform(sp,yy),color=col,lw=.7,alpha=.8)
            if style.get('left_labels',True):
                val=sp.metadata.get('sequence_value');label=f'{val:g} {sp.metadata.get("sequence_unit","")}' if val is not None else sp.name
                ax.annotate(label,(.01,self.offsets[sp.id]),xycoords=('axes fraction','data'),xytext=(3,6),textcoords='offset points',fontsize=max(7,fs-1),color=color,bbox=dict(facecolor='white',alpha=.7,edgecolor='none',pad=1))
        active={s.id:s for s in self.visible}
        for i,tr in enumerate(self.project.tracks if getattr(self,'stage',None)!='raw' and not hasattr(self,'render_peak_tracks') else []):
            if not tr.get('visible',True):continue
            xs,ys=[],[];col='#A6ADB5' if tr.get('gray') else colors[i%len(colors)]
            for sid in tr['order']:
                sp=active.get(sid);p=tr['points'].get(sid,{})
                if not sp or p.get('x') is None:
                    xs.append(np.nan);ys.append(np.nan);continue
                x=p['x'];y=float(self.transform(sp,np.interp(x,sp.data.x,sp.data.y)))
                stale=p.get('step_id')!=sp.data.id;color='#D3324A' if stale else col
                ax.plot([x],[y],marker=tr.get('symbol','^'),ms=6,color=color,mfc=color if p.get('status') in ('人工确认','已确认') else 'white',mew=1.2,zorder=8,label=tr['name'] if len(xs)==0 else None)
                xs.append(x);ys.append(y)
            if tr.get('connect',False):ax.plot(xs,ys,'--',color=col,lw=.9,alpha=.8,zorder=6)
            if interactive and tr==self.current_track() and tr.get('show_guides',False):
                gx,gy=[],[]
                for sid in tr['order']:
                    if sid not in active:gx.append(np.nan);gy.append(np.nan);continue
                    x=tr.get('guides',{}).get(sid)
                    if x is None:gx.append(np.nan);gy.append(np.nan);continue
                    sp=active[sid];gx.append(x);gy.append(self.guide_y(sp))
                ax.plot(gx,gy,'--+',color='#A6ADB5' if tr.get('gray') else '#5E6672',lw=1.5,ms=10,zorder=9)
        if hasattr(self,'render_peak_tracks'):self.render_peak_tracks(ax,interactive)
        self.handles=[]
        if interactive and self.mode=='peak':
            for sp in self.visible:
                if not self.spectrum_editable(sp):continue
                finite=sp.data.y[np.isfinite(sp.data.y)]
                if not len(finite):continue
                peaks=self.initial_peaks(sp);base=float(np.percentile(finite,10))
                for j,p in enumerate(peaks):
                    col=colors[j%len(colors)];xx=np.linspace(max(sp.data.x[0],p['center']-p['width']*3),min(sp.data.x[-1],p['center']+p['width']*3),180)
                    yy=base+profile(xx,self.model.currentText(),p['height'],p['center'],p['width'],p.get('eta',.5));ax.plot(xx,self.transform(sp,yy),':',color=col,lw=1.3,zorder=5)
                    for kind,hx,hy,mark in [('center',p['center'],base+p['height'],'^'),('width',p['center']+p['width']/2,base+p['height']/2,'s')]:
                        hy=float(self.transform(sp,hy));ax.plot([hx],[hy],marker=mark,color=col,ms=7,mfc='white',zorder=10)
                        if self.peak_selected(p):self.handles.append(dict(sid=sp.id,index=j,kind=kind,x=hx,y=hy,base=base))
        if interactive:
            try:
                for x in numbers(self.breaks.text()):ax.axvline(x,color='#C58E42',ls='--',lw=.8,alpha=.7)
            except ValueError:pass
        ax.set(xlabel=style['xlabel'],ylabel=style['ylabel'],title=style['title'])
        ax.xaxis.label.set_size(fs);ax.yaxis.label.set_size(fs);ax.title.set_size(fs+1);ax.tick_params(labelsize=max(6,fs-1),direction='in',top=True,right=True)
        if style.get('grid',False):ax.grid(True,alpha=.18)
        else:ax.grid(False)
        ax.margins(x=.025,y=.1)
        if style.get('legend',True) and len(self.visible)<=18:ax.legend(fontsize=max(6,fs-3),loc='upper left',bbox_to_anchor=(1.01,1),frameon=False)
    def guide_y(self,sp):
        tr=self.current_track()
        x=tr.get('guides',{}).get(sp.id) if tr else None
        if x is not None:return float(self.transform(sp,np.interp(x,sp.data.x,sp.data.y)))
        finite=sp.data.y[np.isfinite(sp.data.y)]
        return self.offsets.get(sp.id,0)+(.45 if self.norm_view.isChecked() else float(np.median(finite)+np.ptp(finite)*.35) if len(finite) else 0.)
    def auto_offset(self):
        spectra=self.display_spectra()
        if not spectra:spectra=self.project.active_spectra()
        value=1.2 if self.norm_view.isChecked() else max([float(np.ptp(s.data.y)) for s in spectra] or [1])*1.12
        self.offset.setValue(value)
    def view_changed(self,*args):
        if not hasattr(self,'plot') or not hasattr(self,'status_text'):return
        self.project.style.update(offset=self.offset.value(),normalized=self.norm_view.isChecked());self.mark_dirty();self.draw()
    def set_mode(self,mode):
        self.mode=mode
        if self.lasso:self.lasso.disconnect_events();self.lasso=None
        if hasattr(self,'plot') and self.plot.toolbar.mode:
            if getattr(self.plot.toolbar.mode,'name','')=='ZOOM':self.plot.toolbar.zoom()
            else:self.plot.toolbar.pan()
        labels={'browse':'浏览 · 滚轮缩放；点击曲线选择谱。','seam':'接缝选择 · 左键添加接缝；可在右侧修改数值。','lasso':'圈选噪点 · 按住左键画圈；松开后标红，再预览并应用。','peak':'初值编辑 · 拖三角调整峰位/峰高，拖方块调整 FWHM；空白处点击添峰。','track':'峰位追踪 · 点击不同谱的目标峰，记录人工确认位置。','guide':'引导线 · 拖 + 节点调整单谱；拖虚线整体平移。再点“沿引导线寻峰”。'}
        if hasattr(self,'mode_label'):self.mode_label.setText(labels.get(mode,mode))
        if hasattr(self,'plot'):self.draw(preserve=True)
    def nearest_spectrum(self,event):
        if not self.visible:return None
        best=None;distance=np.inf
        for sp in self.visible:
            if not sp.data.x[0]<=event.xdata<=sp.data.x[-1]:continue
            yy=float(self.transform(sp,np.interp(event.xdata,sp.data.x,sp.data.y)));px=self.plot.ax.transData.transform((event.xdata,yy));d=abs(px[1]-event.y)
            if d<distance:distance=d;best=sp
        return best
    def canvas_click(self,event):
        if self.busy or event.inaxes!=self.plot.ax or event.button!=1 or self.plot.toolbar.mode or event.xdata is None:return
        try:
            if self.mode=='lasso':return
            if self.mode=='seam':
                values=numbers(self.breaks.text());values.append(event.xdata);self.breaks.setText(', '.join(f'{v:.8g}' for v in sorted(set(values))));self.mark_dirty();self.draw(preserve=True);return
            if self.mode=='peak':
                hit=[]
                for h in getattr(self,'handles',[]):
                    px=self.plot.ax.transData.transform((h['x'],h['y']));d=np.hypot(px[0]-event.x,px[1]-event.y)
                    if d<13:hit.append((d,h))
                if hit:
                    h=min(hit,key=lambda p:p[0])[1];self.select_spectrum(h['sid']);self.drag_state=dict(**h);return
            if self.mode=='guide':
                self.start_guide_drag(event);return
            sp=self.nearest_spectrum(event)
            if not sp:return
            self.select_spectrum(sp.id)
            if self.mode=='peak':
                peaks=copy.deepcopy(self.initial_peaks(sp))
                if len(peaks)>=20:raise ValueError('每条谱最多 20 个初始峰。')
                peaks.append(self.make_peak(sp,event.xdata));self.store_peaks(sp,peaks)
            elif self.mode=='track':
                self.manual_track(sp,event.xdata);self.drag_state=dict(kind='track',sid=sp.id)
        except Exception as e:self.error(e)
    def canvas_motion(self,event):
        if self.drag_state is None or event.inaxes!=self.plot.ax or event.xdata is None:return
        d=self.drag_state
        if d['kind'].startswith('guide'):
            tr=self.current_track()
            if not tr:return
            if tr.get('locked'):return
            if d['kind']=='guide_node':
                if self.spectrum_editable(self.project.spectrum(d['sid'])):tr['guides'][d['sid']]=float(event.xdata)
            else:
                delta=event.xdata-d['start_x'];tr['guides']={sid:x+delta if self.spectrum_editable(self.project.spectrum(sid)) else x for sid,x in d['original'].items()}
            self.draw(preserve=True);return
        if d['kind']=='track':return
        sp=self.project.spectrum(d['sid']);p=self.initial_peaks(sp)[d['index']]
        if not self.spectrum_editable(sp) or not self.peak_selected(p):return
        if d['kind']=='center':
            if not p.get('lock_center'):p['center']=float(np.clip(event.xdata,p['min'],p['max']))
            if not p.get('lock_height'):
                yy=(event.ydata-self.offsets.get(sp.id,0))*self.scales[sp.id][1]+self.scales[sp.id][0]
                p['height']=max(0.,float(yy-d['base']))
        elif d['kind']=='width' and not p.get('lock_width'):
            p['width']=float(np.clip(2*abs(event.xdata-p['center']),p['wmin'],p['wmax']))
        self.draw(preserve=True)
    def canvas_release(self,event):
        if self.drag_state is None:return
        d=self.drag_state;self.drag_state=None
        try:
            if d['kind']=='track' and event.inaxes==self.plot.ax and event.xdata is not None:self.manual_track(self.project.spectrum(d['sid']),event.xdata)
            elif d['kind'].startswith('guide'):
                tr=self.current_track();self.mark_dirty('拖动引导线',track=tr['id'],guides=tr['guides'])
            else:
                sp=self.project.spectrum(d['sid']);self.store_peaks(sp,self.initial_peaks(sp))
        except Exception as e:self.error(e)
    def start_guide_drag(self,event):
        tr=self.editable_track()
        if not tr or not tr.get('guides'):raise ValueError('请先建立引导线。')
        nodes=[]
        active={s.id:s for s in self.visible}
        for sid in tr['order']:
            if sid not in active or sid not in tr['guides'] or not self.spectrum_editable(active[sid]):continue
            xy=self.plot.ax.transData.transform((tr['guides'][sid],self.guide_y(active[sid])));nodes.append((sid,xy))
            if np.linalg.norm(xy-np.array([event.x,event.y]))<13:
                self.drag_state=dict(kind='guide_node',sid=sid);return
        for (_,a),(_,b) in zip(nodes[:-1],nodes[1:]):
            ab=b-a;t=np.clip(np.dot(np.array([event.x,event.y])-a,ab)/max(np.dot(ab,ab),1e-9),0,1)
            if np.linalg.norm(np.array([event.x,event.y])-(a+t*ab))<13:
                self.drag_state=dict(kind='guide_line',start_x=event.xdata,original=copy.deepcopy(tr['guides']));return
    def scroll_zoom(self,event):
        if event.inaxes!=self.plot.ax or event.xdata is None or self.busy:return
        self.plot.zoom_wheel(event)
    def on_lasso(self,verts):
        try:
            poly=MplPath(verts);scope={s.id for s in self.targets()};count=0
            for sp in self.visible:
                if sp.id not in scope:continue
                mask=poly.contains_points(np.c_[sp.data.x,self.transform(sp,sp.data.y)])
                if sp.id in self.noise_masks and len(self.noise_masks[sp.id])==len(mask):mask|=self.noise_masks[sp.id]
                self.noise_masks[sp.id]=mask;count+=int(mask.sum())
            self.log_message(f'已标记 {count} 个噪点，尚未删除。');self.draw(preserve=True)
        except Exception as e:self.error(e)
    def style_values(self):
        colors=[v.strip() for v in self.colors.text().replace('，',',').split(',') if v.strip()]
        if not colors or not all(is_color_like(c) for c in colors):raise ValueError('请使用有效 HEX 颜色，例如 #2864AE, #DC6257。')
        return dict(colors=colors,xlabel=self.xlabel.text(),ylabel=self.ylabel.text(),title=self.figure_title.text(),fontsize=self.fontsize.value(),linewidth=self.linewidth.value(),width=self.figwidth.value(),height=self.figheight.value(),dpi=self.dpi.value(),legend=self.legend.isChecked(),grid=self.grid.isChecked(),left_labels=self.left_labels.isChecked(),components=self.fit_components.isChecked(),offset=self.offset.value(),normalized=self.norm_view.isChecked())
    def apply_style(self):
        self.project.style.update(self.style_values());self.mark_dirty('设置绘图样式',style=self.project.style);self.draw()
    def load_style_controls(self):
        s=self.project.style
        self.xlabel.setText(s['xlabel']);self.ylabel.setText(s['ylabel']);self.figure_title.setText(s['title']);self.colors.setText(', '.join(s['colors']))
        for w,k in [(self.fontsize,'fontsize'),(self.linewidth,'linewidth'),(self.figwidth,'width'),(self.figheight,'height'),(self.dpi,'dpi'),(self.offset,'offset')]:
            w.blockSignals(True);w.setValue(s[k]);w.blockSignals(False)
        for w,key,default in [(self.legend,'legend',True),(self.grid,'grid',False),(self.norm_view,'normalized',False),(self.left_labels,'left_labels',True),(self.fit_components,'components',True)]:
            w.blockSignals(True);w.setChecked(s.get(key,default));w.blockSignals(False)
    def save_plot(self,figure,name):
        path,_=QW.QFileDialog.getSaveFileName(self,'导出图形',name+'.png','PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;TIFF (*.tiff)')
        if path:
            figure.savefig(path,dpi=self.project.style['dpi'],bbox_inches='tight',facecolor='white');self.log_message('图形已导出：'+path)
    def export_figure(self):
        if not self.visible:raise ValueError('请勾选需要显示的谱。')
        self.apply_style();s=self.project.style;fig=Figure(figsize=(s['width'],s['height']),layout='constrained');ax=fig.add_subplot(111);self.prepare_transforms();self.render_stack(ax)
        ax.set_xlim(self.plot.ax.get_xlim());ax.set_ylim(self.plot.ax.get_ylim());self.save_plot(fig,'堆叠谱')
    def facet_figure(self):
        s=self.project.style;spectra=self.display_spectra()
        if not spectra:raise ValueError('请勾选需要导出的谱。')
        fig=Figure(figsize=(s['width'],max(s['height'],1.3*len(spectra))),layout='constrained');axes=fig.subplots(len(spectra),1,sharex=True,squeeze=False).ravel()
        for ax,sp in zip(axes,reversed(spectra)):
            ax.plot(sp.data.x,sp.data.y,color='#333333',lw=.65);fit=self.latest_fit(sp)
            if fit:
                xx=np.array(fit['x']);base=np.array(fit['baseline']);ax.plot(xx,fit['fitted'],color='#9B242C',lw=1.2);ax.plot(xx,base,color='black',lw=.8)
                for j,c in enumerate(fit['components']):
                    col=s['colors'][j%len(s['colors'])];yy=base+np.array(c);ax.plot(xx,yy,color=col,lw=.6);ax.fill_between(xx,base,yy,color=col,alpha=.18)
            value=sp.metadata.get('sequence_value');label=f'{value:g} {sp.metadata.get("sequence_unit","")}' if value is not None else sp.name
            ax.text(.02,.72,label,transform=ax.transAxes,fontsize=s['fontsize'],bbox=dict(facecolor='white',alpha=.7,edgecolor='none'))
            ax.tick_params(direction='in',top=True,labelsize=max(6,s['fontsize']-1));ax.set_yticks([]);ax.set_xlim(self.plot.ax.get_xlim())
            for i,tr in enumerate(self.project.tracks):
                p=tr['points'].get(sp.id,{})
                if tr.get('visible',True) and p.get('x') is not None:ax.plot(p['x'],np.interp(p['x'],sp.data.x,sp.data.y),marker=tr.get('symbol','^'),color=s['colors'][i%len(s['colors'])],ms=5)
        mapping={sp.id:ax for sp,ax in zip(reversed(spectra),axes)}
        for i,tr in enumerate(self.project.tracks):
            if not tr.get('visible',True) or not tr.get('connect',False):continue
            for sa,sb in zip(tr['order'][:-1],tr['order'][1:]):
                pa,pb=tr['points'].get(sa,{}),tr['points'].get(sb,{})
                if sa in mapping and sb in mapping and pa.get('x') is not None and pb.get('x') is not None:
                    a,b=self.project.spectrum(sa),self.project.spectrum(sb)
                    patch=ConnectionPatch((pa['x'],np.interp(pa['x'],a.data.x,a.data.y)),(pb['x'],np.interp(pb['x'],b.data.x,b.data.y)),'data','data',axesA=mapping[sa],axesB=mapping[sb],ls='--',lw=.8,color=s['colors'][i%len(s['colors'])],clip_on=False)
                    fig.add_artist(patch)
        axes[-1].set_xlabel(s['xlabel'],fontsize=s['fontsize']);fig.suptitle(s['title']);return fig
    def export_facets(self):
        self.apply_style();self.save_plot(self.facet_figure(),'分面拟合堆叠图')
    def save_template(self):
        self.apply_style();name,ok=QW.QInputDialog.getText(self,'保存模板','模板名称')
        if not ok or not name.strip():return
        self.templates_dir.mkdir(parents=True,exist_ok=True);path=self.templates_dir/(safe_name(name)+'.json')
        if path.exists() and QW.QMessageBox.question(self,'覆盖模板','已有同名模板，是否覆盖？')!=QW.QMessageBox.Yes:return
        template=copy.deepcopy(self.project.style);path.write_text(json.dumps(template,ensure_ascii=False,indent=2),encoding='utf-8');self.project.templates[name]=template
        self.mark_dirty('保存绘图模板',name=name);self.log_message('模板已保存：'+name)
    def load_template(self):
        templates=copy.deepcopy(self.project.templates)
        if self.templates_dir.exists():
            for path in self.templates_dir.glob('*.json'):
                try:templates.setdefault(path.stem,json.loads(path.read_text(encoding='utf-8')))
                except (ValueError,OSError):continue
        if not templates:raise ValueError('尚未保存绘图模板。')
        name,ok=QW.QInputDialog.getItem(self,'加载模板','模板',list(templates),0,False)
        if ok:
            t=templates[name]
            if not isinstance(t,dict) or not all(is_color_like(c) for c in t.get('colors',[])):raise ValueError('模板格式无效。')
            self.project.style.update(t);self.load_style_controls();self.mark_dirty('加载模板',name=name);self.draw()
    def track_comparison(self):
        tracks=[t for t in self.project.tracks if t.get('visible',True)]
        if not tracks:raise ValueError('请先建立并显示峰轨迹。')
        dialog=AdaptiveDialog(self);dialog.setWindowTitle('跨组峰位变化');dialog.resize(950,720)
        root=QW.QHBoxLayout(dialog);controls=QW.QWidget();lay=QW.QVBoxLayout(controls);area=scrollable(controls);area.setMinimumWidth(240);area.setMaximumWidth(340);root.addWidget(area,1)
        plot=PlotWidget();root.addWidget(plot_scroll(plot),3)
        axis=QW.QComboBox();axis.addItems(['使用设置的压力/温度/实验条件','使用各轨迹内序号']);lay.addWidget(axis)
        include=QW.QCheckBox('包含待审核建议（空心标记）');lay.addWidget(include)
        message=note('');lay.addWidget(message)
        def render():
            ax=plot.ax;ax.clear();units=set();missing=0;active={s.id for s in self.project.active_spectra()}
            for k,tr in enumerate(tracks):
                group_points={}
                for i,sid in enumerate(tr['order']):
                    if sid not in active:continue
                    sp=self.project.spectrum(sid);p=tr['points'].get(sid,{})
                    x=i+1 if axis.currentIndex() else sp.metadata.get('sequence_value')
                    valid=p.get('step_id')==sp.data.id and (include.isChecked() or p.get('status') in ('人工确认','已确认'))
                    if x is None:missing+=1;continue
                    if axis.currentIndex()==0:units.add(sp.metadata.get('sequence_unit',''))
                    group_points.setdefault(self.project.group_name(sp),[]).append((x,p.get('x') if valid else None,p.get('status','')))
                for gi,(group,points) in enumerate(group_points.items()):
                    xx=[p[0] for p in points];yy=[p[1] if p[1] is not None else np.nan for p in points];color=self.project.style['colors'][k%len(self.project.style['colors'])]
                    ax.plot(xx,yy,marker=tr.get('symbol','^'),linestyle='--' if tr.get('connect') else 'None',label=group+' / '+tr['name'],color=color,mfc='white')
                    for x,y,status in points:
                        if y is not None and status in ('人工确认','已确认'):ax.plot(x,y,marker=tr.get('symbol','^'),color=color)
            if len(units)>1 and axis.currentIndex()==0:
                ax.clear();ax.text(.5,.5,'实验条件单位不一致，请统一单位或使用序号。',transform=ax.transAxes,ha='center')
            else:
                ax.set(xlabel='Sequence' if axis.currentIndex() else self.project.settings.get('sequence_label','实验条件')+(' ('+next(iter(units))+')' if units and next(iter(units)) else ''),ylabel=self.project.style['xlabel'])
                handles,labels=ax.get_legend_handles_labels()
                if handles:ax.legend(fontsize=8)
                ax.tick_params(direction='in',top=True,right=True)
            message.setText(f'未设置横轴条件值的 {missing} 条记录未显示。缺失峰留空，默认不跨越缺失点连接。');plot.canvas.draw_idle()
        axis.currentIndexChanged.connect(render);include.toggled.connect(render);lay.addWidget(button('导出峰位变化图…',lambda:self.save_plot(plot.figure,'峰位变化')));render();dialog.exec_()
