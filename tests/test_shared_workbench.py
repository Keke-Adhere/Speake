"""Native regression checks for shared data versus per-figure presentation."""
import copy
import numpy as np
import pytest
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from matplotlib.backend_bases import MouseEvent
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.speake_properties import GraphProperties
from spectra_workbench.core import Project

@pytest.fixture
def workbench(tmp_path,monkeypatch):
    app=QW.QApplication.instance() or QW.QApplication([])
    errors=[];monkeypatch.setattr(QW.QMessageBox,'warning',lambda *a,**kw:errors.append(str(a[2])))
    window=SpeakeWorkbench();window.timer.stop();window.show();window.resize(1280,820);app.processEvents()
    x=np.linspace(100,500,101);y=2+np.exp(-((x-320)/35)**2)*100
    source=tmp_path/'two.csv';np.savetxt(source,np.c_[x,y,y*2],delimiter=',',header='X,Y1,Y2',comments='')
    group=window.import_paths([source],[(0,1),(0,2)],'共享数据')
    app.processEvents()
    yield app,window,group
    window.dirty=False;window.close();window.deleteLater();QW.QApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete);app.processEvents()
    assert not errors,errors

def event(window,name,x,y,**kw):
    px,py=window.plot.ax.transData.transform((x,y));return MouseEvent(name,window.plot.canvas,px,py,button=1,**kw)

def test_tool_switch_and_figure_visibility_are_separate(workbench):
    app,w,g=workbench;ids=[s.id for s in w.workspace_spectra()];figures=w.figures();first=figures[0];second=figures[1]
    first['hidden']=[ids[0]];w.open_figure(first['id']);assert [s.id for s in w.visible]==[ids[1]]
    for stage in ('clean','fit','track','plot','raw'):
        w.set_stage(stage);assert [s.id for s in w.workspace_spectra()]==ids;assert w.active_figure==first['id'];assert [s.id for s in w.visible]==[ids[1]]
    assert len(w.project.groups)==1 and len(w.project.spectra)==2
    w.open_figure(second['id']);assert set(w.checked_ids())==set(ids)
    w.open_figure(first['id']);assert first['inputs']==ids and first['hidden']==[ids[0]]
    group_item=next(item for item in w.tree_entries() if item.data(0,QC.Qt.UserRole)==('group',g['id']))
    assert group_item.data(0,QC.Qt.CheckStateRole) is None
    assert all(group_item.child(i).data(0,QC.Qt.CheckStateRole) is None for i in range(group_item.childCount()))
    w.active_group=g['id'];w.show_sheet();assert w.sheet_model.columnCount()==3

def test_free_curve_drag_keeps_scientific_arrays_and_fixed_mode_locks(workbench):
    app,w,g=workbench;sp=w.workspace_spectra()[0];before_x=sp.data.x.copy();before_y=sp.data.y.copy();step=sp.data.id
    w.plot.canvas.draw();j=50;yp=float(w.transform(sp,sp.data.y[j]));offset=w.offsets[sp.id]
    w.canvas_click(event(w,'button_press_event',sp.data.x[j],yp));w.canvas_motion(event(w,'motion_notify_event',sp.data.x[j]+10,yp+20));w.canvas_release(event(w,'button_release_event',sp.data.x[j]+10,yp+20))
    assert w.offsets[sp.id]==pytest.approx(offset+20,abs=1)
    np.testing.assert_array_equal(sp.data.x,before_x);np.testing.assert_array_equal(sp.data.y,before_y);assert sp.data.id==step
    w.undo();assert w.offsets[sp.id]==pytest.approx(offset);w.redo();assert w.offsets[sp.id]==pytest.approx(offset+20,abs=1)
    w.spacing_mode.setCurrentIndex(1);old=dict(w.offsets);w.plot.canvas.draw();yp=float(w.transform(sp,sp.data.y[j]))
    w.canvas_click(event(w,'button_press_event',sp.data.x[j],yp));w.canvas_motion(event(w,'motion_notify_event',sp.data.x[j],yp+30));w.canvas_release(event(w,'button_release_event',sp.data.x[j],yp+30));assert w.offsets==old

def test_property_dialog_is_shown_and_axis_settings_reach_artists(workbench):
    app,w,g=workbench;dialog=GraphProperties(w);dialog.show();app.processEvents()
    assert callable(dialog.width) # regression: a QDoubleSpinBox used to shadow this
    dialog.tick_controls['x']['major'].setValue(6);dialog.tick_controls['x']['minor'].setValue(2);dialog.tick_controls['x']['labels_every'].setValue(2);dialog.tick_controls['x']['direction'].setCurrentIndex(1);dialog.axis_width.setValue(2.5);dialog.axis_checks['numbers_y'].setChecked(False);dialog.apply();w.plot.canvas.draw()
    ax=w.plot.ax;assert len(ax.get_xticks())==6;assert len(ax.xaxis.get_minorticklocs())==10
    assert ax.xaxis.majorTicks[0]._tickdir=='out';assert ax.spines['left'].get_linewidth()==2.5
    assert [t.get_text() for t in ax.get_xticklabels()][1]=='';assert not any(t.get_visible() for t in ax.get_yticklabels());dialog.close()

def test_direct_text_edit_undo_and_shape_do_not_change_data(workbench):
    app,w,g=workbench;w.plot.canvas.draw();ax=w.plot.ax;box=ax.xaxis.label.get_window_extent(w.plot.canvas.get_renderer());e=MouseEvent('button_press_event',w.plot.canvas,(box.x0+box.x1)/2,(box.y0+box.y1)/2,button=1,dblclick=True)
    original=w.project.style['xlabel'];w.canvas_click(e);assert w.text_editor.isVisible();w.text_editor.setText('Angle (degree)');w.finish_text_edit();assert ax.xaxis.label.get_text()=='Angle (degree)'
    w.undo();assert w.project.style['xlabel']==original
    sp=w.workspace_spectra()[0];steps=len(sp.steps);w.set_mode('draw_square');w.canvas_click(event(w,'button_press_event',150,10));w.canvas_motion(event(w,'motion_notify_event',200,50));w.canvas_release(event(w,'button_release_event',200,50));assert len(w.current_view()['shapes'])==1;assert len(sp.steps)==steps
    w.undo();assert not w.current_view().get('shapes')

def test_shared_data_versions_and_reopen_preserve_last_document(workbench,tmp_path):
    app,w,g=workbench;w.set_stage('clean');sp=w.workspace_spectra()[0];original=sp.data.y.copy();w.apply_data_ops({sp.id:dict(kind='cell',row=10,value=None)},'屏蔽一个点')
    assert np.isnan(sp.data.y[10]) and sp.steps[0].y[10]==original[10]
    w.version_choice.setCurrentIndex(1);assert w.visible[0].data.y[10]==original[10]
    with pytest.raises(ValueError,match='原始备份'):w.apply_data_ops({sp.id:dict(kind='cell',row=11,value=1)},'不能改备份')
    w.version_choice.setCurrentIndex(0);figure=w.figures()[1];w.open_figure(figure['id']);w.figure_record()['hidden']=[w.workspace_spectra()[1].id]
    item=next(i for i in w.tree_entries() if i.data(0,QC.Qt.UserRole)==('group',g['id']));item.setExpanded(True);w.active_group=g['id'];w.show_sheet();w.path=tmp_path/'saved.spectra';assert w.save()
    loaded=Project.load(w.path);assert len(loaded.spectra)==2 and len(loaded.groups)==1
    assert np.isnan(loaded.spectrum(sp.id).data.y[10]);assert loaded.spectrum(sp.id).steps[0].y[10]==original[10]
    w.project=loaded;w.reset_workspace();assert w.document_mode=='table' and w.stage=='clean'
    item=next(i for i in w.tree_entries() if i.data(0,QC.Qt.UserRole)==('group',g['id']));assert item.isExpanded()

def test_close_choices_save_the_complete_project_or_keep_window_open(workbench,tmp_path,monkeypatch):
    app,w,g=workbench;w.set_stage('clean');sp=w.workspace_spectra()[0]
    w.apply_data_ops({sp.id:dict(kind='cell',row=12,value=None)},'屏蔽');assert w.windowTitle().endswith(' *')
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**kw:QW.QMessageBox.Cancel)
    event=QG.QCloseEvent();w.closeEvent(event);assert not event.isAccepted()
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**kw:QW.QMessageBox.Save)
    monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *a,**kw:('',''))
    event=QG.QCloseEvent();w.closeEvent(event);assert not event.isAccepted() and w.dirty
    path=tmp_path/'close_saved_project.spectra'
    monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *a,**kw:(str(path),''))
    event=QG.QCloseEvent();w.closeEvent(event);assert event.isAccepted() and path.is_file() and not w.dirty and not w.windowTitle().endswith('*')
    saved=Project.load(path);assert len(saved.groups)==1 and len(saved.spectra)==2 and len(saved.settings['speake']['figures'])==2
    assert saved.sources and len(saved.spectrum(sp.id).steps)==2 and np.isnan(saved.spectrum(sp.id).data.y[12]) and np.isfinite(saved.spectrum(sp.id).steps[0].y[12])
    w.apply_data_ops({sp.id:dict(kind='cell',row=13,value=None)},'再屏蔽')
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**kw:QW.QMessageBox.Discard)
    event=QG.QCloseEvent();w.closeEvent(event);assert event.isAccepted()
    assert np.isfinite(Project.load(path).spectrum(sp.id).data.y[13])
