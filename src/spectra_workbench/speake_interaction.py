"""Direct text, curve and drawing-object editing on the native canvas."""
import copy
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon,FancyArrowPatch
from matplotlib.widgets import PolygonSelector,LassoSelector
from .core import uid
from .guided_peaks import sampled_path

class ObjectInteractionMixin:
    def set_mode(self,mode):
        self._drawing_nodes=[]
        return super().set_mode(mode)

    def draw(self,preserve=False):
        super().draw(preserve)
        if not getattr(self,'_speake_ready',False) or self.document_mode!='graph':return
        ax=self.plot.ax;view=self.current_view();self._shape_objects={}
        for shape in view.get('shapes',[]):
            if not shape.get('visible',True):continue
            p=np.array(shape['points']);color=shape.get('color','#8e754d');width=shape.get('linewidth',1.3)
            kind=shape['kind'];rendered=sampled_path(p) if kind in ('spline','curve_arrow','region') else p
            if kind in ('line','polyline','spline','freehand','arrow','curve_arrow'):
                artist=Line2D(rendered[:,0],rendered[:,1],color=color,lw=width,transform=ax.transAxes,picker=6);ax.add_line(artist)
                if kind in ('arrow','curve_arrow') and len(rendered)>1:
                    ax.add_patch(FancyArrowPatch(rendered[-2],rendered[-1],arrowstyle='-|>',mutation_scale=12,linewidth=width,color=color,transform=ax.transAxes))
            elif kind=='region':artist=Polygon(rendered,closed=True,fill=False,edgecolor=color,linewidth=width,transform=ax.transAxes);ax.add_patch(artist)
            else:artist=Polygon(p,closed=True,fill=False,edgecolor=color,linewidth=width,transform=ax.transAxes);ax.add_patch(artist)
            self._shape_objects[shape['id']]=artist
            if self.selected_object==('shape',shape['id']):ax.plot(p[:,0],p[:,1],'o',ms=4,mfc='white',mec=color,transform=ax.transAxes,zorder=24)
        nodes=getattr(self,'_drawing_nodes',[])
        if nodes:
            preview=sampled_path(nodes) if self.mode in ('draw_spline','draw_curve_arrow','draw_region') else np.array(nodes)
            ax.plot(preview[:,0],preview[:,1],'-o',lw=1,ms=3,color='#b49762',zorder=25)
        for axis in ('x','y'):
            position=view.get('title_positions',{}).get(axis)
            if position is not None:getattr(ax,axis+'axis').set_label_coords(*position)
        position=view.get('title_positions',{}).get('title')
        if position is not None:ax.title.set_position(position)
        if self.mode=='draw_polygon':self.selector=PolygonSelector(ax,self.add_shape_polygon,props=dict(color='#b49762',linewidth=1.3),useblit=True)
        elif self.mode=='draw_free':self.selector=LassoSelector(ax,self.add_shape_polygon,props=dict(color='#b49762',linewidth=1.3),useblit=True)
        self.update_object_outline();self.plot.canvas.draw_idle()
    def text_objects(self):
        ax=self.plot.ax
        result={('axis_title','x'):ax.xaxis.label,('axis_title','y'):ax.yaxis.label,('axis_title','title'):ax.title}
        result.update(getattr(self,'_annotation_artists',{}));return result
    def object_at(self,event):
        renderer=self.plot.canvas.get_renderer()
        for key,artist in self.text_objects().items():
            if artist.get_text() and artist.get_visible() and artist.get_window_extent(renderer).expanded(1.08,1.2).contains(event.x,event.y):return key
        for key,artist in getattr(self,'_shape_objects',{}).items():
            if artist.contains(event)[0]:return ('shape',key)
        return None
    def update_object_outline(self):
        if not hasattr(self,'object_outline'):
            self.object_outline=QW.QRubberBand(QW.QRubberBand.Rectangle,self.plot.canvas);self.object_outline.setAttribute(QC.Qt.WA_TransparentForMouseEvents)
        artist=self.text_objects().get(self.selected_object)
        if artist is None:self.object_outline.hide();return
        bbox=artist.get_window_extent(self.plot.canvas.get_renderer());ratio=self.plot.canvas.device_pixel_ratio
        rect=QC.QRect(round(bbox.x0/ratio)-4,round((self.plot.figure.bbox.height-bbox.y1)/ratio)-3,round(bbox.width/ratio)+8,round(bbox.height/ratio)+6)
        self.object_outline.setGeometry(rect);self.object_outline.show()
    def begin_text_edit(self,key):
        artist=self.text_objects().get(key)
        if artist is None:return
        if getattr(self,'text_editor',None):self.finish_text_edit(False)
        self.selected_object=key;self.update_object_outline();rect=self.object_outline.geometry();editor=QW.QLineEdit(self.plot.canvas);editor.setText(artist.get_text());editor.setGeometry(max(0,rect.x()),max(0,rect.y()),min(max(rect.width()+35,180),self.plot.canvas.width()-max(0,rect.x())),32);editor.setStyleSheet('background:white;color:#222;border:1px solid #bd9a59;padding:3px;');editor.installEventFilter(self);self.text_editor=editor;self._editing_key=key;editor.show();editor.setFocus();editor.selectAll()
    def finish_text_edit(self,accept=True):
        editor=getattr(self,'text_editor',None)
        if editor is None:return
        text=editor.text();key=self._editing_key;self.text_editor=None;editor.removeEventFilter(self);editor.hide();editor.deleteLater()
        if accept:
            before=self.capture_view()
            if key[0]=='axis_title':self.project.style[{'x':'xlabel','y':'ylabel','title':'title'}[key[1]]]=text;self.load_style_controls()
            elif key[0]=='text':next(a for a in self.current_view()['annotations'] if a['id']==key[1])['text']=text
            elif key[0]=='label':self.current_view().setdefault('labels',{}).setdefault(key[1],{})['text']=text
            self.commit_view(before,'编辑文字',redraw=True)
        self.plot.canvas.setFocus()
    def eventFilter(self,obj,event):
        if obj is getattr(self,'text_editor',None):
            if event.type()==QC.QEvent.KeyPress:
                if event.key() in (QC.Qt.Key_Return,QC.Qt.Key_Enter):self.finish_text_edit();return True
                if event.key()==QC.Qt.Key_Escape:self.finish_text_edit(False);return True
            if event.type()==QC.QEvent.FocusOut:self.finish_text_edit();return False
        return super().eventFilter(obj,event)
    def canvas_click(self,event):
        if not getattr(self,'_speake_ready',False) or self.busy:return
        if event.button!=1:return super().canvas_click(event)
        if self.plot.toolbar.mode:return super().canvas_click(event)
        obj=self.object_at(event) if event.x is not None and event.y is not None else None
        if event.dblclick and not self.mode.startswith(('screen_','draw_')):
            if obj and obj[0] in ('axis_title','text','label'):self.begin_text_edit(obj)
            else:self.open_graph_properties()
            return
        if self.mode.startswith('draw_'):
            if self.mode in ('draw_polyline','draw_spline','draw_curve_arrow','draw_region') and event.inaxes is self.plot.ax:
                points=getattr(self,'_drawing_nodes',[]);point=(event.xdata,event.ydata)
                if not points or np.linalg.norm(self.plot.ax.transData.transform(points[-1])-np.array([event.x,event.y]))>3:points.append(point)
                self._drawing_nodes=points
                if event.dblclick and len(points)>1:
                    self._drawing_nodes=[];self.add_shape_polygon(points,self.mode[5:])
                else:self.draw(preserve=True)
                return
            if self.mode=='draw_freehand' and event.inaxes is self.plot.ax:
                self.draw_gesture=dict(mode=self.mode,start=(event.x,event.y),end=(event.x,event.y),samples=[(event.x,event.y)]);return
            if self.mode not in ('draw_polygon','draw_free') and event.inaxes is self.plot.ax:self.draw_gesture=dict(mode=self.mode,start=(event.x,event.y),end=(event.x,event.y))
            return
        if self.mode=='browse' and self.selected_object and self.selected_object[0]=='shape' and event.inaxes is self.plot.ax:
            shape=next((s for s in self.current_view().get('shapes',[]) if s['id']==self.selected_object[1]),None)
            if shape:
                p=self.plot.ax.transAxes.transform(shape['points']);distance=np.linalg.norm(p-[event.x,event.y],axis=1);i=int(distance.argmin())
                if distance[i]<9*self.plot.canvas.device_pixel_ratio:
                    self.drag_state=dict(kind='shape_node',key=shape['id'],index=i,before=self.capture_view());return
        if self.mode in ('browse','curve') and obj:
            self.selected_object=obj;self.drag_state=dict(kind='object',key=obj,start=(event.x,event.y),before=self.capture_view());self.update_object_outline();return
        if self.mode in ('browse','curve') and event.inaxes is self.plot.ax:
            hit=self.nearest_hit(event)
            if hit:
                sp,j=hit;control=event.key and 'control' in event.key
                selection=getattr(self,'curve_selection',set())
                if control:
                    if sp.id in selection:selection.remove(sp.id)
                    else:selection.add(sp.id)
                else:selection={sp.id}
                self.curve_selection=selection;self.selected_object=('curve',sp.id);self.select_spectrum(sp.id)
                if self.stage in ('raw','plot') and self.current_view().get('spacing_mode','free')=='free' and self.presentation.currentData()=='stack':
                    self.drag_state=dict(kind='free_curves',start=(event.x,event.y),offsets={sid:self.offsets.get(sid,0) for sid in selection},before=self.capture_view())
                self.draw(preserve=True);return
            self.curve_selection=set();self.selected_object=None
        return super().canvas_click(event)
    def canvas_motion(self,event):
        gesture=getattr(self,'draw_gesture',None)
        if gesture and gesture['mode'].startswith('draw_'):
            if gesture['mode']=='draw_freehand' and event.x is not None:gesture['samples'].append((event.x,event.y))
            if event.x is not None:gesture['end']=(event.x,event.y);self.draw_shape_preview()
            return
        drag=self.drag_state
        if drag and drag['kind']=='shape_node' and event.x is not None:
            shape=next(s for s in self.current_view()['shapes'] if s['id']==drag['key']);shape['points'][drag['index']]=self.plot.ax.transAxes.inverted().transform((event.x,event.y)).tolist();self.draw(preserve=True);return
        if drag and drag['kind']=='free_curves':
            if event.y is None:return
            ax=self.plot.ax;delta=ax.transData.inverted().transform((event.x,event.y))[1]-ax.transData.inverted().transform(drag['start'])[1]
            for sid,value in drag['offsets'].items():self.current_view().setdefault('free_offsets',{})[sid]=value+float(delta)
            self.draw(preserve=True);return
        if drag and drag['kind']=='object':
            if event.x is None:return
            key=drag['key'];ax=self.plot.ax;delta=ax.transAxes.inverted().transform((event.x,event.y))-ax.transAxes.inverted().transform(drag['start']);view=self.current_view();original=drag['before']['view']
            if key[0]=='shape':
                shape=next(s for s in view['shapes'] if s['id']==key[1]);source=next(s for s in original['shapes'] if s['id']==key[1]);shape['points']=(np.array(source['points'])+delta).tolist()
            elif key[0]=='text':
                note=next(a for a in view['annotations'] if a['id']==key[1]);source=next(a for a in original['annotations'] if a['id']==key[1]);note['position']=(np.array(source['position'])+delta).tolist()
            elif key[0]=='axis_title':
                artist=self.text_objects()[key]
                if 'object_position' not in drag:
                    display=artist.get_transform().transform(artist.get_position());drag['object_position']=ax.transAxes.inverted().transform(display)
                view.setdefault('title_positions',{})[key[1]]=(drag['object_position']+delta).tolist()
            elif key[0]=='label':
                source=self._annotation_artists[key]
                if 'object_position' not in drag:drag['object_position']=source.get_position()
                dx,dy=event.x-drag['start'][0],event.y-drag['start'][1];view.setdefault('labels',{}).setdefault(key[1],{})['position']=[drag['object_position'][0]+dx*72/self.plot.figure.dpi,drag['object_position'][1]+dy*72/self.plot.figure.dpi]
            self.draw(preserve=True);return
        return super().canvas_motion(event)
    def canvas_release(self,event):
        gesture=getattr(self,'draw_gesture',None)
        if gesture and gesture['mode'].startswith('draw_'):
            self.draw_gesture=None
            if gesture['mode'] in ('draw_line','draw_arrow'):vertices=self.plot.ax.transData.inverted().transform([gesture['start'],gesture['end']])
            elif gesture['mode']=='draw_freehand':vertices=self.plot.ax.transData.inverted().transform(gesture['samples'])
            else:vertices=self.shape_vertices(dict(gesture,mode=gesture['mode'].replace('draw_','screen_')))
            if len(vertices)>=2:self.add_shape_polygon(vertices,gesture['mode'][5:])
            return
        if self.drag_state and self.drag_state['kind'] in ('object','free_curves','shape_node'):
            before=self.drag_state['before'];self.drag_state=None;self.commit_view(before,'移动图形对象');return
        return super().canvas_release(event)
    def add_shape_polygon(self,vertices,kind='polygon'):
        vertices=np.array(vertices,float)
        if len(vertices)<(2 if kind in ('line','arrow','curve_arrow','polyline','spline','freehand') else 3):return
        if len(vertices)>200:vertices=vertices[np.linspace(0,len(vertices)-1,200,dtype=int)]
        points=self.plot.ax.transAxes.inverted().transform(self.plot.ax.transData.transform(vertices)).tolist();before=self.capture_view();self.current_view().setdefault('shapes',[]).append(dict(id=uid(),kind=kind,points=points,color='#8e754d',linewidth=1.3,visible=True));self.mode='browse';self.commit_view(before,'添加绘图对象',redraw=True)
