"""Synthetic end-to-end checks, executable unchanged from the frozen application."""
import copy,json,time,traceback
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtWidgets as QW
from matplotlib.backend_bases import MouseEvent
from .core import Project,Spectrum,profile

def exercise(w,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);checks=[];app=QW.QApplication.instance()
    def check(condition,label):
        if not condition:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(3):app.processEvents()
    w.timer.stop();p=Project();g=p.add_group('合成压力系列');x=np.linspace(900,1150,701)
    for i,condition in enumerate((40,60,80)):
        baseline=7+.015*(x-900);y=baseline+profile(x,'Gaussian',35-i*3,980+i*5,13)+profile(x,'Gaussian',22+i*2,1050+i*4,17)
        p.spectra.append(Spectrum.create(f'{condition}GPa',x,y,dict(group_id=g['id'],sequence_value=condition,sequence_unit='GPa')))
    w.project=p;w.reset_workspace();w.set_stage('fit');w.project.style.update(title='合成示例 · 非实验数据',xlabel=r'Raman shift ($cm^{-1}$)',ylabel='Intensity (a.u.)',width=9.,height=7.,fontsize=11)
    for i,sp in enumerate(w.fit_members()):
        sp.metadata['manual_baseline']=dict(source_step=sp.data.id,method='control',anchors=[[900.,7.],[1150.,10.75]],confirmed=True)
        for center in (980+i*5-.5,1050+i*4+.5):w.fit_add_peak(center,sp)
        for j,peak in enumerate(w.initial_peaks(sp)):peak.update(width=12 if j==0 else 18)
    w.current_sid=p.spectra[0].id;w._fit_selection=[w.initial_peaks(p.spectra[0])[0]['id']];w.offset.setValue(60);w.current_view().update(spacing_mode='fixed',free_offsets={});w.draw();pump()
    check(w.model.currentText()=='Gaussian','Gaussian default')
    check(w.fit_display.isChecked() and w.fit_display.text()=='包含背底','include baseline checked by default')
    for model in ('Gaussian','Lorentzian','Voigt'):
        w.model.setCurrentText(model);text=w.fit_formula.text();check(text.startswith('h') and '\n' not in text and 'H' not in text,'one-line lowercase formula '+model)
    w.model.setCurrentText('Gaussian')
    check(w.fit_grid.rowCount()==6,'six independent parameter rows')
    check(not w.fit_reference_check.isChecked() and not w.fit_reference_path.isEnabled(),'reference disabled by default')
    w.fit_lock_column(None);check(not w.fit_current_button.isEnabled() and not w.fit_all_button.isEnabled(),'all fixed disables solvers');w.fit_lock_column(None)
    w.run_fit();deadline=time.monotonic()+60
    while w.busy and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    check(not w.busy,'batch worker complete');check(len(p.fits)==3,'three real fit results')
    for i,sp in enumerate(w.fit_members()):
        fit=w.latest_fit(sp);check(fit is not None and fit['rmse']<1e-4,'real residual '+sp.name)
        check(abs(fit['peaks'][0]['center']-(980+i*5))<1e-3,'real peak center '+sp.name)
        check(np.allclose(np.asarray(fit['total_fit_on_input'])-fit['fitted'],fit['manual_baseline']),'background restored '+sp.name)
        check(np.array_equal(sp.data.y,sp.steps[0].y),'working intensities untouched '+sp.name)
    check(w.fit_edit_links.property('complete') and not w.fit_edit_links.isChecked(),'automatic correspondence confirmed by default')
    check(w.fit_edit_links.height()==w.fit_trace_button.height() and w.fit_edit_links.width()==w.fit_trace_button.width(),'correspondence and track actions share geometry')
    w.fit_edit_links.click();check(w.mode=='fit_links' and w.fit_edit_links.isChecked() and not w.fit_edit_links.property('complete'),'correspondence action enters edit without check')
    w.fit_edit_links.click();check(w.mode=='browse' and not w.fit_edit_links.isChecked() and w.fit_edit_links.property('complete'),'correspondence action confirms and locks')
    w.fit_edit_links.click();w.set_mode('browse');check(not w.fit_edit_links.isChecked() and not w.fit_edit_links.property('complete'),'cancel edit leaves result unconfirmed');w.fit_edit_links.click();w.fit_edit_links.click()
    w.fit_display.setChecked(False);w.draw();sp=w.visible[0]
    line=next(line for line in w.plot.ax.lines if line.get_label()==p.group_name(sp)+' / '+sp.name)
    check(np.allclose(line.get_ydata(),w.transform(sp,sp.data.y-w.fit_baseline(sp,sp.data.x))),'unchecked display subtracts baseline only')
    w.fit_display.setChecked(True);w.draw()
    old=copy.deepcopy([sp.metadata['initial_peaks'] for sp in w.fit_members()]);csv=folder/'参考峰位.csv'
    frame=pd.DataFrame({'压力(GPa)':[40,60,80],'Peak 1':[980.2,985.2,990.2],'Peak 2':[1050.3,1054.3,1058.3]});frame.to_csv(csv,index=False,encoding='utf-8-sig')
    bound=w.import_reference_peaks(csv,interactive=False);check(len(bound)==6,'CSV reference conditions bound');check(old==[sp.metadata['initial_peaks'] for sp in w.fit_members()],'reference import preserves fitted peaks')
    excel=folder/'参考峰位.xlsx';frame.to_excel(excel,index=False);check(len(w.import_reference_peaks(excel,interactive=False))==6,'Excel reference conditions bound')
    reference=copy.deepcopy(w.current_view()['fit_reference']);check(reference['source_key'] in p.sources,'reference source bytes embedded')
    w.fit_reference_toggled(False);check(not w.fit_reference_path.isEnabled(),'reference disabled restores gray path');w.fit_reference_toggled(True)
    sp=w.fit_members()[0];peaks=w.initial_peaks(sp);w._fit_selection=[peaks[0]['id'],peaks[1]['id']];before=copy.deepcopy(peaks);w.fit_swap();check([r['center'] for r in peaks]==[r['center'] for r in before],'swap IDs leaves numerical positions')
    w.current_view()['annotations']=[dict(id='test_annotation',text='保留',position=[.1,.9])];w.fit_undo();check(w.current_view()['annotations'][0]['text']=='保留','local fit undo preserves unrelated drawing')
    w._fit_selection=[w.initial_peaks(w.fit_members()[0])[0]['id'],w.initial_peaks(w.fit_members()[1])[0]['id']]
    try:w.fit_swap();rejected=False
    except ValueError:rejected=True
    check(rejected,'cross-spectrum swap rejected')
    # Native coordinate hit tests on the complete central axis and blank area.
    w.current_view()['annotations']=[];w._fit_selection=[w.initial_peaks(sp)[0]['id']];w.current_sid=sp.id;w.mode='browse';w.draw();w.plot.canvas.draw();row=next(r for r in w._fit_draw_positions if r['pid']==w._fit_selection[0]);px,py=w.plot.ax.transData.transform((row['x'],(row['base']+row['top'])/2));w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1));check(w._fit_drag and w._fit_drag['key']=='center','mid-axis selects center handle');w._fit_drag=None
    w._fit_selection=[];w.draw();pump();w.path=folder/'合成示例_拟合参考峰位.spectra';check(w.save(),'complete project saved')
    saved=Project.load(w.path);saved_reference=next(f['view']['fit_reference'] for f in saved.settings['speake']['figures'] if f.get('view',{}).get('fit_reference'));check(saved_reference['source_key'] in saved.sources,'reopen independent reference bytes');check(len(saved_reference['rows'])==6,'reopen six reference points')
    w.fit_view('stack');w.only_current.setChecked(False);w.current_view().pop('limits',None);w.setMinimumSize(1250,850);w.resize(1500,950);w.show();pump();w.aspect_host.fit();w.draw();w.plot.ax.relim();w.plot.ax.autoscale();w.plot.canvas.draw();pump();check(len(w.visible)==3,'stack preview includes all spectra');w.tabs.widget(1).verticalScrollBar().setValue(w.tabs.widget(1).verticalScrollBar().maximum());w.status_text.setText('已保存合成示例项目 · 拟合与参考峰位');pump();w.grab().save(str(folder/'拟合与参考峰位工作区.png'));w.plot.figure.savefig(str(folder/'峰位标签与参考图.png'),dpi=160)
    w.fit_to_tracks();check(len(p.tracks)==2 and all(len(track['points'])==3 for track in p.tracks),'fitted positions seed independent tracks');w.set_stage('fit');w.save()
    report=dict(status='passed',count=len(checks),checks=checks,synthetic_data_only=True,reference_points=6,model='Gaussian');(folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');return report

def verify_fitting(app,window,runtime):
    folder=Path(runtime)/'拟合与参考峰位验证'
    try:report=exercise(window,folder);print(json.dumps(report,ensure_ascii=False),flush=True);window.dirty=False;window.close();app.exit(0)
    except Exception:
        folder.mkdir(parents=True,exist_ok=True);(folder/'error.log').write_text(traceback.format_exc(),encoding='utf-8');window.dirty=False;app.exit(1)
