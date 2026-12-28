"""Native, packaged workflow receipt for the confirmed interaction update."""
import io,json,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from .core import Project,fit_peaks


def verify_practical(app,w,runtime):
    folder=Path(runtime)/'交互追踪验证';folder.mkdir(parents=True,exist_ok=True);checks=[];errors=[]
    import sys
    previous=sys.excepthook
    sys.excepthook=lambda kind,value,tb:errors.append(''.join(traceback.format_exception(kind,value,tb)))
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(3):app.processEvents()
    try:
        w.timer.stop();w.display_settings.mode='auto';w.display_settings.apply();w.resize(1440,950);pump();check(w.display_settings.factor==1. and QW.QApplication.font().pointSize()==11,'readable workbench automatic UI scale');x=np.linspace(1,9,161);y=4+30*np.exp(-4*np.log(2)*((x-4.2)/.7)**2);file=folder/'synthetic.csv'
        np.savetxt(file,np.c_[x,y,y*1.6],delimiter=',',header='X,Y1,Y2',comments='');group=w.import_paths([file],[(0,1),(0,2)],'合成工作流');w.open_figure(w.figures()[0]['id']);w.scope.setCurrentIndex(1);w.set_stage('clean');w.bad_enabled.setChecked(True);w.set_mode('select_badpoint');w.plot.canvas.draw()
        sp=w.workspace_spectra()[0];imported_x=sp.data.x.copy();px,py=w.plot.ax.transData.transform((sp.data.x[40],float(w.transform(sp,sp.data.y[40]))));w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1));check(np.isfinite(sp.data.y[40]),'selection waits for confirmation')
        QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Delete);check(np.isnan(sp.data.y[40]),'Delete writes missing Y');check(np.array_equal(sp.data.x,imported_x),'bad point removal preserves imported X');w.undo();check(np.isfinite(sp.data.y[40]),'removal undo')
        w.sheet_source_sid=None;w.show_sheet();w.change_common_x(False);check(w.sheet_model.columnCount()==4,'independent XY summary');w.change_common_x(True);check(w.sheet_model.columnCount()==3,'optional common X summary')
        w.add_sheet_column();w.sheet.horizontalHeader().select_columns(3,3);QtTest.QTest.keyClick(w.sheet,QC.Qt.Key_Delete);check(w.sheet_model.columnCount()==3,'Delete removes a new blank column');w.undo();check(w.sheet_model.columnCount()==4,'blank column deletion undo');w.redo()
        w.show_graph();w.set_stage('fit');w.select_spectrum(sp.id);w.current_view()['free_offsets']={s.id:10000*(i+1) for i,s in enumerate(w.workspace_spectra())};w.draw();w.plot.ax.set_ylim(9000,21000);w.plot.canvas.draw();w.set_mode('peak');w.plot.ax.set_ylim(9000,21000);w.plot.canvas.draw();other=w.workspace_spectra()[1];px,py=w.plot.ax.transData.transform((4.2,float(w.transform(other,np.interp(4.2,other.data.x,other.data.y)))));w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1));peaks=w.initial_peaks(sp)
        check(len(peaks)==1 and not w.initial_peaks(other),'adding peaks targets selected curve');check(25<peaks[0]['height']<35,'display offset excluded from peak height')
        result=fit_peaks(sp.data.x,sp.data.y,peaks,'Gaussian',0,2.5,6);result.update(spectrum_id=sp.id,step_id=sp.data.id);w.project.fits.append(result);check(abs(result['peaks'][0]['center']-4.2)<.01,'real engine recovers synthetic center')
        w.save_result_table('fit');check(w.document_mode=='result_table','fit table is an independent project document');w.open_figure(w.figures()[0]['id']);w.current_view()['free_offsets']={s.id:45.*i for i,s in enumerate(w.workspace_spectra())};w.current_view().pop('limits',None);w.draw();w.set_stage('track');track=w.create_track('轨迹 1');track['points'][sp.id]=dict(x=4.2,step_id=sp.data.id,status='已确认');w.toggle_track_lock(track['id'])
        try:w.manual_track(sp,4.3);blocked=False
        except ValueError:blocked=True
        check(blocked,'locked trajectory rejects edits');check(not w.presentation.isVisible() and w.spacing_mode.count()==2,'tracking offers free or fixed stacking');check(w.phase_layouts['track'].itemAt(0).widget() is w.participants_box,'participating curves are above tracking')
        w.create_track('轨迹 2');check(not w.data_toolbar.isVisible() and all(a.text()!='筛选' for a in w.plot.toolbar.actions()),'worksheet funnel absent from tracking graph');pump();w.grab().save(str(folder/'追踪工作区.png'));w.save_result_table('track');check(w.result_table.model().columnCount()==2,'tracking table uses spectrum name and peak X');w.grab().save(str(folder/'独立结果表.png'))
        w.path=folder/'complete.spectra';check(w.save(),'save full native project');p=Project.load(w.path);check(len(p.settings['speake']['documents'])==3 and len(p.sources)==1,'project embeds fit result, locked-track table, current-track table and original source');w.project=p;w.reset_workspace();check(w.document_mode=='result_table','reopen restores result document')
        w.open_figure(w.figures()[0]['id']);w.set_stage('plot');w.set_mode('browse');pump();w.plot.canvas.draw();before=io.BytesIO();w.plot.figure.savefig(before,format='png',dpi=80);limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());w.zoom_page('in');QtTest.QTest.mouseClick(w.page_view.viewport(),QC.Qt.LeftButton,pos=w.page_view.viewport().rect().center());check(w.page_view.factor==2,'paper tool click zooms to one quarter of the area');after=io.BytesIO();w.plot.figure.savefig(after,format='png',dpi=80);check(before.getvalue()==after.getvalue() and (w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits,'paper zoom changes neither scientific axes nor exported PNG');w.zoom_page('reset')
        check(not errors,'no Qt callback exceptions');report=dict(status='passed',count=len(checks),checks=checks,synthetic_data=True);w.dirty=False;w.close();app.exit(0)
    except Exception:report=dict(status='failed',checks=checks,traceback=traceback.format_exc(),errors=errors);w.dirty=False;w.close();app.exit(1)
    finally:sys.excepthook=previous
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
