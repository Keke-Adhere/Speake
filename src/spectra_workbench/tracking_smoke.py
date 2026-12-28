"""Exercise the actual Qt workbench in source and packaged builds."""
import copy,io,json,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from .core import Project


def verify_tracking(app,w,runtime):
    folder=Path(runtime)/'追踪序列验证';folder.mkdir(parents=True,exist_ok=True);checks=[];errors=[]
    import sys
    previous=sys.excepthook;sys.excepthook=lambda *args:errors.append(''.join(traceback.format_exception(*args)))
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(3):app.processEvents()
    def click(sp,x):
        w.plot.canvas.draw();px,py=w.plot.ax.transData.transform((x,float(w.transform(sp,np.interp(x,sp.data.x,sp.data.y)))));w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1))
    try:
        w.timer.stop();w.resize(1440,960);pump();x=np.linspace(500,1600,1101);ys=[5+80*np.exp(-.5*((x-center)/12)**2) for center in (997,1024,970)];file=folder/'synthetic.csv';np.savetxt(file,np.column_stack([x]+ys),delimiter=',',header='X,A,B,C',comments='')
        w.import_paths([file],[(0,1),(0,2),(0,3)],'合成追踪示例');w.open_figure(w.figures()[0]['id']);w.scope.setCurrentIndex(1);w.set_stage('track');pump();check(w.mode=='idle','tracking stage starts inactive');w.fold_left(True);pump();check(w.splitter.sizes()[0]<=30 and w.right_stack.isVisible(),'only project panel collapses');w.fold_left(False);pump();check(w.splitter.sizes()[0]>=165,'project panel restores width')
        first=w.create_track('轨迹 1');a,b,c=w.display_spectra();check(first['connect'] and w.mode=='guide','new track defaults to connected guide editing');click(a,997);click(c,970);check(len(first['anchors'])==2 and len(first['guides'])==3 and not first['points'],'guide coordinates separate from peak results')
        QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Delete);check(len(first['anchors'])==1,'Delete removes latest guide point');w.undo();check(not first['anchors'] and not first['guides'] and not first['points'] and w.mode=='guide' and w.tracking_enabled(),'point undo reaches empty new-tracking state');click(a,997);check(len(first['anchors'])==1,'can immediately add a new first point');w.rewind_tracking_point();w.activate_track(first['id']);w.snap.setChecked(False);w.manual_track(a,997);w.manual_track(c,970)
        original=copy.deepcopy(first['points']);w.set_stage('raw');root=w.participants.topLevelItem(0);[root.child(i).setSelected(i==2) for i in range(root.childCount())];w.move_curves(-1);w.set_stage('track');check(first['points']==original,'raw curve reorder preserves peak X by identity');w.toggle_track_lock(first['id']);check(first['locked'] and w.mode=='idle','locking disables editing');table=next(t for t in w.project.tables if t['id']==first['result_table']);check(table['columns']==['谱线名称','拉曼位移'],'result table has name and peak X columns');check(table['rows']==[[a.name,997.],[c.name,970.],[b.name,None]],'result rows follow shared raw order and retain missing placeholder')
        try:w.manual_track(b,1024);blocked=False
        except ValueError:blocked=True
        check(blocked,'locked track rejects scientific edits');second=w.new_track();check(first['locked'] and not second['locked'] and w.mode=='guide','adding track protects previous track');click(a,997);click(b,1024);check(len(second['anchors'])==2,'new trajectory supports fresh guide anchors');pump();w.grab().save(str(folder/'追踪工作区.png'))
        QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Escape);check(w.mode=='idle' and not w.tracking_enabled(),'Escape puts editing tool away');w.operative_actions['browse'].trigger();w.operative_actions['browse'].trigger();check(w.mode=='idle','second click puts mouse tool away')
        w.plot.canvas.draw();png=io.BytesIO();w.plot.figure.savefig(png,format='png',dpi=80);limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim())
        figure_type=type(w.plot.figure);savefig=figure_type.savefig;svg_targets=[];svg_positions=[]
        def capture_svg(target,*args,**kwargs):
            positions=[ax.get_position().bounds for ax in w.plot.figure.axes]
            result=savefig(target,*args,**kwargs)
            if kwargs.get('format')=='svg':
                svg_targets.append(target)
                svg_positions.append(all(np.allclose(ax.get_position().bounds,bounds,atol=1e-12) for ax,bounds in zip(target.axes,positions)))
            return result
        figure_type.savefig=capture_svg
        try:w.page_view.set_zoom(4);pump()
        finally:figure_type.savefig=savefig
        check(svg_targets and all(target is not w.plot.figure for target in svg_targets),'vector export uses detached figures rather than live Qt canvas')
        check(svg_positions and all(svg_positions),'vector paths preserve the native data rectangle for each rendered frame')
        check(w.page_view.vector_item.isVisible() and w.page_view.vector_item.renderer.isValid(),'four-times zoom uses live vector paths');check((w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits,'page zoom preserves scientific axes');png_after=io.BytesIO();w.plot.figure.savefig(png_after,format='png',dpi=80);check(png.getvalue()==png_after.getvalue(),'vector display does not alter exported PNG')
        pump();pump();renders=w.page_view.vector_render_count;pump();pump();check(w.page_view.vector_render_count==renders,'idle vector view does not re-export itself')
        original_ratio=w.plot.canvas.device_pixel_ratio
        for ratio in (1.25,1.5):
            w.page_view.reset();w.plot.canvas._set_device_pixel_ratio(ratio);w.plot.canvas.draw();w.page_view.set_zoom(4);pump();pump();renders=w.page_view.vector_render_count;pump();pump()
            check(w.page_view.vector_render_count==renders,f'vector redraw stops at {ratio:g} device pixel ratio')
        w.page_view.reset();w.plot.canvas._set_device_pixel_ratio(original_ratio);w.plot.canvas.draw()
        w.track_combo.setCurrentIndex(w.track_combo.findData(first['id']));w.save_result_table('track');pump();w.grab().save(str(folder/'名称与峰位序列.png'));w.collect_settings();project=folder/'示例项目_追踪与空值.spectra';w.project.save(project);restored=Project.load(project);check(next(t for t in restored.tables if t['id']==table['id'])['rows']==table['rows'],'project roundtrip preserves ordered values and null');check(restored.tracks[0]['locked'] and len(restored.sources)==1,'project embeds raw source and lock state')
        import pandas as pd
        csv=folder/'轨迹1_名称与拉曼位移.csv';pd.DataFrame(table['rows'],columns=table['columns']).to_csv(csv,index=False,encoding='utf-8-sig',na_rep='');check(csv.read_text(encoding='utf-8-sig').splitlines()[-1]==b.name+',','CSV missing X remains blank rather than zero');check(not errors,'no Qt callback exceptions')
        report=dict(status='passed',count=len(checks),checks=checks,synthetic_data=True);w.dirty=False;w.close();app.exit(0)
    except Exception:report=dict(status='failed',checks=checks,traceback=traceback.format_exc(),errors=errors);w.dirty=False;w.close();app.exit(1)
    finally:sys.excepthook=previous
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
