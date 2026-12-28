"""Source/frozen acceptance checks for the confirmed three-step workflow."""
import copy,io,json,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from .core import Project


def verify_guided(app,w,runtime):
    folder=Path(runtime)/'引导线三步验证';folder.mkdir(parents=True,exist_ok=True);checks=[];errors=[]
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
        w.timer.stop();w.resize(1500,1020);pump();x=np.linspace(500,1600,1101);ys=[5+80*np.exp(-.5*((x-center)/12)**2) for center in (997,1024,970)]
        file=folder/'synthetic.csv';np.savetxt(file,np.column_stack([x]+ys),delimiter=',',header='X,A,B,C',comments='')
        w.import_paths([file],[(0,1),(0,2),(0,3)],'合成追踪示例');w.open_figure(w.figures()[0]['id']);w.scope.setCurrentIndex(1);w.set_stage('track');pump()
        tr=w.create_track('轨迹 1');a,b,c=w.display_spectra()
        check(w.search_method.currentData()=='radius' and w.radius.value()==12,'default radius search is 12')
        check(not w.display_panel.isVisible(),'tracking does not show stacking controls')
        w.point_mark_button.click();click(a,997)
        check(w.mode=='mark' and len(tr['marks'])==1 and not tr['points'],'point marking records rough input without inventing a peak')
        check(w.mark_options.currentIndex()==0 and not w.guide_kind.isVisible(),'point mode shows size only')
        w.guide_find_button.click();table=next(t for t in w.project.tables if t['id']==tr['result_table'])
        check(table['rows']==[[a.name,997.],[b.name,None],[c.name,None]],'unmarked spectra retain null rows')
        check(table['name']==w.figure_record()['name'],'result document uses figure name')
        w.open_result_table(table['id']);w.result_model.item(0,1).setText('999');check(tr['points'][a.id]['x']==999 and table['rows'][0][1]==999,'result table edit updates bound peak')
        w.result_model.item(0,1).setText('');check(table['rows'][0][1] is None,'clearing a result leaves null')
        w.open_figure(w.figures()[0]['id']);w.activate_track(tr['id']);w.guide_button.click();click(a,997);click(b,1024)
        check(w.mark_options.currentIndex()==1 and not w.track_point_size.isVisible(),'guide mode replaces size with connection type')
        w.search_method.setCurrentIndex(w.search_method.findData('horizontal'));w.radius.setValue(12);w.guide_find_button.click()
        check(tr['points'][a.id]['x']==997 and tr['points'][b.id]['x']==1024 and tr['points'][c.id]['x'] is None,'horizontal guide finds endpoints and does not extend to unrelated spectrum')
        check(w.search_value_label.text()=='搜索长度','horizontal search labels its total length')
        limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());w.plot.canvas.draw();png=io.BytesIO();w.plot.figure.savefig(png,format='png',dpi=80)
        figure=w.plot.figure;savefig=type(figure).savefig;sizes=[]
        def capture(target,*args,**kwargs):
            if kwargs.get('format')=='svg':
                sizes.append(next(l for l in target.axes[0].lines if str(l.get_gid()).startswith('track-point:')).get_markersize())
            return savefig(target,*args,**kwargs)
        type(figure).savefig=capture
        try:
            for zoom in (2,4,8):w.page_view.set_zoom(zoom);check(abs(sizes[-1]*zoom-w.track_point_size.value())<1e-8,f'constant marker size at {zoom}x canvas zoom')
        finally:type(figure).savefig=savefig
        pump();event=MouseEvent('scroll_event',w.plot.canvas,*w.plot.ax.transData.transform((997,85)),button='up',step=1);w.scroll_zoom(event);w.plot.wheel(event)
        check(w.page_view.factor==8 and (w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits,'wheel leaves axes and page zoom unchanged')
        after=io.BytesIO();w.plot.figure.savefig(after,format='png',dpi=80);check(png.getvalue()==after.getvalue(),'page zoom never alters export')
        w.page_view.reset();w.set_mode('idle');pump();w.grab().save(str(folder/'引导线三步工作区.png'))
        w.collect_settings();saved=folder/'合成示例_引导线三步.spectra';w.project.save(saved);loaded=Project.load(saved);drafts=loaded.tracks[0]['editor']['drafts'];check(loaded.tracks[0]['search_mode']=='horizontal' and drafts['points']['initial'] and drafts['guide']['initial'],'project embeds independent marking drafts and search choice')
        second=w.new_track();check(tr['locked'] and not second['locked'],'new track locks previous');check(len(w.drawing_groups)==3,'compound arrow line and shape tool groups present')
        check(not errors,'no Qt callback errors');report=dict(status='passed',count=len(checks),checks=checks,synthetic_data=True)
        w.dirty=False;w.close();app.exit(0)
    except Exception:
        report=dict(status='failed',checks=checks,traceback=traceback.format_exc(),errors=errors);w.dirty=False;w.close();app.exit(1)
    finally:sys.excepthook=previous
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

