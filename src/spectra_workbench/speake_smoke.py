"""Exercise the real native workbench, also callable from the packaged EXE."""
import copy,json,time,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from matplotlib.backend_bases import MouseEvent
from .core import Project,uid
from .speake_data import group_spectra

def exercise(window,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);checks=[]
    app=QW.QApplication.instance()
    def pump():
        for _ in range(4):app.processEvents()
    def check(value,name):
        if not value:raise AssertionError(name)
        checks.append(name)
    def capture(name):pump();window.grab().save(str(folder/(name+'.png')))
    def event(name,x,y,**kw):
        px,py=window.plot.ax.transData.transform((x,y));return MouseEvent(name,window.plot.canvas,px,py,button=1,**kw)
    window.timer.stop();window.display_settings.mode=100;window.display_settings.apply();window.show();window.resize(1440,900);pump()
    x=np.linspace(0,10,301);y=3+30*np.exp(-4*np.log(2)*((x-4.2)/.7)**2)
    source=folder/'shared.csv';a=np.c_[x,y,y*1.3];a[0,1]=np.nan
    np.savetxt(source,a,delimiter=',',header='X,Y1,Y2',comments='')
    g=window.import_paths([source],pairs=[(0,1),(0,2)],group_name='共享 X · 两条 Y')
    original=group_spectra(window.project,g['id']);check(len(original)==2 and np.isnan(original[0].data.y[0]),'shared X import preserves leading missing Y')
    check(not window.sheet_model.flags(window.sheet_model.index(5,1))&QC.Qt.ItemIsEditable,'raw sheet is read only')
    from .speake_import import load_frame,MappingDialog,import_mapped
    import pandas as pd
    paired=folder/'paired.csv';np.savetxt(paired,np.c_[x,y,x+1,y*2],delimiter=',',header='X1,Y1,X2,Y2',comments='');pair_dialog=MappingDialog(paired,window,load_frame(paired));check(pair_dialog.pairs()==[(0,1),(2,3)],'paired XY mapping is reviewable');pair_dialog.close()
    book=folder/'sheets.xlsx'
    with pd.ExcelWriter(book) as writer:
        pd.DataFrame({'X':x,'Y':y}).to_excel(writer,sheet_name='A',index=False);pd.DataFrame({'X':x+5,'Y':y*2}).to_excel(writer,sheet_name='B',index=False)
    sheet_dialog=MappingDialog(book,window,load_frame(book));sheet_dialog.sheet.setCurrentIndex(1);check(sheet_dialog.sheet.count()==2 and sheet_dialog.frame.iloc[0,0]==5,'Excel worksheet selection reloads data');sheet_dialog.close()
    raw_copy=original[0].data.y.copy();x_imported=original[0].data.x.copy();capture('01_raw')
    window.set_stage('clean');window.pull_data([g['id']]);window.scope.setCurrentIndex(2);pump()
    clean_group=window.current_group();specs=group_spectra(window.project,clean_group['id']);sp=specs[0]
    check(sp.id==original[0].id and len(window.project.groups)==1,'tool switching shares the same group and spectrum identity')
    window.select_spectrum(sp.id);window.bad_enabled.setChecked(True);window.set_mode('point');window.plot.canvas.draw()
    j=70;window.canvas_click(event('button_press_event',x[j],float(window.transform(sp,sp.data.y[j]))))
    check(np.isfinite(sp.data.y[j]),'point selection does not modify data before confirmation');window.confirm_bad_points()
    check(np.isnan(sp.data.y[j]) and len(sp.data.x)==301 and np.array_equal(sp.data.x,x_imported),'point screen sets only Y missing')
    window.undo();check(np.isfinite(sp.data.y[j]),'undo restores screened point');check(window.plot.toolbar._actions['forward'].isEnabled(),'redo icon enables after undo');window.redo();check(np.isnan(sp.data.y[j]),'redo reapplies screen')
    window.undo();window.set_mode('browse')
    window.presentation.setCurrentIndex(0);window.draw();window.plot.canvas.draw()
    band=[(x[80]-.001,-100),(x[90]+.001,-100),(x[90]+.001,1000),(x[80]-.001,1000)];window.region_selected(band);window.confirm_bad_points();first_region=window.screen_regions()[-1]['id']
    band=[(x[85]-.001,-100),(x[95]+.001,-100),(x[95]+.001,1000),(x[85]-.001,1000)];window.region_selected(band);window.confirm_bad_points();window.change_region(first_region,False)
    if not (np.isfinite(sp.data.y[80:85]).all() and np.isnan(sp.data.y[85:96]).all()):
        from .speake_data import pipeline
        (folder/'badpoint-overlap.json').write_text(json.dumps(dict(first_region=first_region,selected=sp.id,visible=[s.id for s in window.visible],pipelines={s.id:pipeline(s) for s in specs},missing=np.flatnonzero(~np.isfinite(sp.data.y)).tolist()),indent=2),encoding='utf-8')
    check(np.isfinite(sp.data.y[80:85]).all() and np.isnan(sp.data.y[85:96]).all(),'overlapping areas remain screened when another is released');window.undo();window.undo();window.undo()
    for presentation in ('stack','overlay','single'):
        window.presentation.setCurrentIndex(window.presentation.findData(presentation));window.draw();window.plot.canvas.draw()
        for shape in ('rect','square','circle','ellipse','polygon','lasso'):
            window.set_mode('screen_'+shape);window.plot.canvas.draw();center=float(window.transform(sp,sp.data.y[90]));xp,yp=window.plot.ax.transData.transform((x[90],center))
            gesture=dict(mode='screen_'+shape,start=(xp-25,yp-25),end=(xp+25,yp+25))
            vertices=window.shape_vertices(gesture) if shape not in ('polygon','lasso') else window.plot.ax.transData.inverted().transform([[xp-25,yp-25],[xp+25,yp-25],[xp+25,yp+25],[xp-25,yp+25],[xp-25,yp-25]])
            before=sp.data.y.copy();window.region_selected(vertices);window.confirm_bad_points()
            check(np.isnan(sp.data.y[90]) and np.array_equal(sp.data.x,x_imported),'area screen '+presentation+' / '+shape)
            window.undo();check(np.array_equal(sp.data.y,before,equal_nan=True),'area undo '+presentation+' / '+shape)
    # Full actual drag path for a rectangular selection.
    window.presentation.setCurrentIndex(0);window.draw();window.set_mode('screen_rect');window.plot.canvas.draw()
    center=float(window.transform(sp,sp.data.y[95]));window.canvas_click(event('button_press_event',x[93],center-2));window.canvas_motion(event('motion_notify_event',x[97],center+2));window.canvas_release(event('button_release_event',x[97],center+2))
    window.confirm_bad_points()
    check(np.isnan(sp.data.y[95]),'rectangle press drag release edits working Y')
    identifier=window.screen_regions()[-1]['id'];window.apply_data_ops({sp.id:dict(kind='formula',expression='Y * 2')},'验证列计算');window.change_region(identifier,False)
    check(np.isclose(sp.data.y[95],y[95]*2),'releasing a region replays subsequent formula')
    check(np.array_equal(original[0].steps[0].y,raw_copy,equal_nan=True),'cleaning leaves original snapshot unchanged')
    window.show_sheet();pump();check(window.sheet_model.setData(window.sheet_model.index(29,1),''),'editable working Y cell');check(np.isnan(sp.data.y[25]),'blank sheet edit is missing Y')
    check(window.sheet_model.setData(window.sheet_model.index(30,1),'0'),'zero sheet edit');check(sp.data.y[26]==0,'numeric zero is retained');capture('02_table')
    window.show_graph();window.clean_nav.select('screen');window.clean_pages.setCurrentIndex(0);window.draw();capture('03_clean')
    # Axis, curve and aspect settings are applied to the real Matplotlib artists.
    from .speake_properties import GraphProperties
    props=GraphProperties(window);props.show();pump();check(callable(props.width),'property dialog opens without shadowing QWidget width');props.color.setText('#874fc4');props.axis_checks['tick_top'].setChecked(False);props.figwidth.setValue(9);props.figheight.setValue(5);props.xmin.setValue(1);props.xmax.setValue(9);props.tick_controls['x']['major'].setValue(6);props.tick_controls['x']['minor'].setValue(1);props.apply();props.close();pump()
    check(np.allclose(window.plot.ax.get_xlim(),[1,9]),'double click property editor applies axis range')
    check(window._data_artists[sp.id].get_color()=='#874fc4','curve color updates real artist')
    check(len(window.plot.ax.get_xticks())==6,'manual tick count reaches native plot')
    first=window.figures()[0];other=window.figures()[1];first['hidden']=[specs[1].id];window.open_figure(first['id']);check(len(window.visible)==1 and len(first['inputs'])==2,'hiding a curve preserves figure source references');window.open_figure(other['id']);check(len(window.checked_ids())==2,'another figure has independent visibility');window.open_figure(first['id']);first['hidden']=[];window.draw()
    check(window.plot.ax.get_legend() is None and not window.project.style.get('left_labels'),'legend and spectrum annotations default off')
    window.plot.canvas.draw();window.begin_text_edit(('axis_title','x'));window.text_editor.setText('Synthetic X');window.finish_text_edit();check(window.plot.ax.get_xlabel()=='Synthetic X','inline plot title edits real text');window.undo()
    window.set_mode('browse');window.plot.canvas.draw();j=135;yp=float(window.transform(sp,sp.data.y[j]));old_offset=window.offsets[sp.id]
    window.canvas_click(event('button_press_event',x[j],yp));window.canvas_motion(event('motion_notify_event',x[j],yp+3));window.canvas_release(event('button_release_event',x[j],yp+3));check(window.offsets[sp.id]==old_offset,'cleaning never drags spectral offsets')
    window.set_stage('plot');window.set_mode('browse');before_x=sp.data.x.copy();before_y=sp.data.y.copy();window.plot.canvas.draw();j=135;yp=float(window.transform(sp,sp.data.y[j]));old_offset=window.offsets[sp.id]
    press=event('button_press_event',x[j],yp);motion=event('motion_notify_event',x[j],yp+3);release=event('button_release_event',x[j],yp+3)
    # MouseEvent stores integer display pixels. Compare with the injected
    # pixel displacement rather than assuming an exact 3-data-unit drag.
    inverse=window.plot.ax.transData.inverted();delta=inverse.transform((motion.x,motion.y))[1]-inverse.transform((press.x,press.y))[1]
    window.canvas_click(press);check(window.selected_object==('curve',sp.id),'free drag selects intended curve');window.canvas_motion(motion);window.canvas_release(release);check(abs(window.offsets[sp.id]-old_offset-delta)<1e-8,'free stacking follows exact injected pixel movement');check(np.array_equal(before_x,sp.data.x) and np.array_equal(before_y,sp.data.y,equal_nan=True),'free curve drag preserves scientific arrays');window.undo()
    template=window.template_values();window.current_view()['curves'][sp.id]['color']='#222222';window.apply_template_values(template);check(window.current_view()['curves'][sp.id]['color']=='#874fc4','template restores curve styling and axes')
    geometry=window.plot.geometry();host=window.aspect_host.contentsRect();check(geometry.width()<=host.width() and geometry.height()<=host.height() and abs(geometry.width()/geometry.height()-1.8)<.02,'canvas maximal contain fit preserves aspect')
    check(not window.splitter.childrenCollapsible(),'three columns cannot collapse');check(not hasattr(window.splitter.handle(1),'button'),'pane fold arrows removed')
    window.set_mode('browse');window.plot.canvas.draw();j=140;window.canvas_click(event('button_press_event',x[j],float(window.transform(sp,sp.data.y[j]))));check(window.selected_object==('curve',sp.id),'click selects curve');window.drag_state=None;window.selected_object=None;window.draw(preserve=True);check(window.selected_object is None,'curve selection can be cleared')
    # New fit copy and worker: missing pairs skipped and unchecked spectra untouched.
    window.set_stage('fit');window.pull_data([clean_group['id']]);members=window.workspace_spectra();fit_sp=members[0];untouched=members[1];window.select_spectrum(fit_sp.id);window.presentation.setCurrentIndex(0)
    for member in members:member.metadata['manual_baseline']=dict(source_step=member.data.id,method='constant',anchors=[[float(member.data.x[0]),3.],[float(member.data.x[-1]),3.]],confirmed=True)
    window.store_peaks(fit_sp,[window.make_peak(fit_sp,4.1,width=.8)]);window.figure_record()['hidden']=[untouched.id];window.scope.setCurrentIndex(1);window.model.setCurrentText('Gaussian');window.background.setCurrentIndex(1);window.fit_range.setText('2.5, 6');window.run_fit()
    deadline=time.monotonic()+30
    while window.busy and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    check(not window.busy,'fit worker completes');fit=window.latest_fit(fit_sp);check(fit is not None and abs(fit['peaks'][0]['center']-4.2)<.02,'masked data fit recovers synthetic peak center');check(not any(f['spectrum_id']==untouched.id for f in window.project.fits),'unchecked spectra are not fitted')
    track=dict(id=uid(),name='确认轨迹',order=[fit_sp.id],points={fit_sp.id:dict(x=4.2,status='已确认',step_id=fit_sp.data.id)},visible=True,locked=True)
    window.project.tracks.append(track);window.refresh_tracks(track['id'])
    try:window.manual_track(fit_sp,4.3);locked=False
    except ValueError:locked=True
    check(locked and track['points'][fit_sp.id]['x']==4.2,'locked trajectory rejects edits');window.toggle_track_lock(track['id']);check(not track['locked'],'per trajectory lock button releases');window.toggle_track_lock(track['id']);check(track['locked'] and track['points'][fit_sp.id]['status']=='已确认','per trajectory lock commits confirmation');capture('04_fit')
    fit_gid=window.current_group()['id'];window.set_stage('track');window.pull_data([fit_gid]);clone=window.workspace_spectra()[0]
    check(window.latest_fit(clone) is not None and clone.id==fit_sp.id,'shared data retain fit step provenance across tools');check(any(t['id']==track['id'] and clone.id in t['points'] for t in window.project.tracks),'confirmed tracks share the same data references')
    capture('05_track');window.set_stage('clean');window.open_figure(window.figures()[0]['id']);window.show_sheet()
    window.path=folder/'roundtrip.spectra';window.save();loaded=Project.load(window.path);stored=loaded.spectrum(sp.id)
    check(np.array_equal(stored.data.x,sp.data.x) and np.array_equal(stored.data.y,sp.data.y,equal_nan=True),'project roundtrip preserves missing Y and all X');check(len(stored.steps)==len(sp.steps),'project embeds every processing step');check(loaded.sources[source.name] if source.name in loaded.sources else len(loaded.sources)>0,'project embeds original source bytes')
    window.project=loaded;window.reset_workspace();pump();check(window.stage=='clean' and len(window.figures())==2,'workspace restores phase and multiple figure documents')
    # Real retained modules must construct against the same shared project.
    from .raw_sum_dialog import RawSumDialog
    from .dioptas_module import DioptasDialog
    from .widgets import AnalysisDialog
    for label,make in [('raw sum',lambda:RawSumDialog(window.project,window)),('generic curve',lambda:AnalysisDialog(window.project,'polynomial',window)),('P-V',lambda:AnalysisDialog(window.project,'PV',window)),('peak parameters',lambda:DioptasDialog(window.project,window))]:
        dialog=make();check(dialog.project is window.project,'retained '+label+' uses shared project');dialog.changed=False;dialog.close();dialog.deleteLater();pump()
    window.show_graph();window.resize(1280,720);pump();window.aspect_host.fit();capture('06_compact_1280');check(window.right_stack.geometry().right()>window.document_stack.geometry().left(),'compact layout retains three native panels')
    return dict(status='passed',checks=checks,count=len(checks),synthetic_data=True)

def verify_speake(app,window,runtime):
    folder=Path(runtime)/'Speake验证';errors=[];previous=__import__('sys').excepthook
    def hook(kind,value,tb):errors.append(''.join(traceback.format_exception(kind,value,tb)))
    __import__('sys').excepthook=hook
    try:
        report=exercise(window,folder)
        if errors:raise AssertionError('\n'.join(errors))
        result=0
    except Exception:
        report=dict(status='failed',error=traceback.format_exc(),event_errors=errors);result=1
    finally:
        __import__('sys').excepthook=previous;window.timer.stop();window.dirty=False
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');window.close();app.exit(result)
