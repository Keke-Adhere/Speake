import copy
import time
from types import SimpleNamespace
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest
from spectra_workbench.app import Workbench
from spectra_workbench.core import Project,Spectrum,profile,uid,Project
from spectra_workbench.widgets import PeakEditor

@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])

@pytest.fixture
def window(qapp):
    w=Workbench();p=Project();x=np.linspace(0,100,1001)
    for gidx in range(2):
        g=p.add_group(f'group{gidx}')
        for i in range(3):
            c=30+2*i+gidx*10
            s=Spectrum.create(f'J-{i+1}GPa',x,5+profile(x,'Gaussian',50,c,5),dict(group_id=g['id'],sequence_value=i+1,sequence_unit='GPa'))
            p.spectra.append(s)
    w.project=p;w.reset_workspace();w.show();qapp.processEvents();w.scope.setCurrentIndex(2)
    yield w
    if w.worker:
        w.worker.requestInterruption();w.worker.wait(20000)
    w.dirty=False;w.close();qapp.processEvents()

def wait_jobs(w):
    end=time.monotonic()+30
    while w.busy and time.monotonic()<end:QTest.qWait(20)
    assert not w.busy

def add_track(w):
    order=[s.id for s in w.targets()]
    tr=dict(id=uid(),name='T',order=order,points={},visible=True,locked=False,gray=False,symbol='^',connect=False)
    w.project.tracks.append(tr);w.refresh_tracks(tr['id']);return tr

def test_group_scope_and_cross_group_selection(window):
    w=window
    assert len(w.targets())==3
    ids=[w.project.spectra[0].id,w.project.spectra[3].id]
    w.refresh_tree(checked=ids);w.scope.setCurrentIndex(1)
    assert [s.id for s in w.targets()]==ids
    assert len({s.metadata['group_id'] for s in w.display_spectra()})==2
    w.select_spectrum(w.project.spectra[4].id);w.move_spectrum(-1)
    assert w.project.active_spectra()[3].id==w.current().id

def test_mask_only_deletes_selected_points_and_undo(window):
    w=window;s=w.current();raw=s.data.y.copy();x=s.data.x.copy();w.scope.setCurrentIndex(0)
    mask=np.zeros(len(x),bool);mask[200:210]=True;w.noise_masks={s.id:mask}
    w.preview_noise();wait_jobs(w)
    assert len(s.steps)==1
    w.apply_preview();assert len(s.data.x)==len(x)-10
    np.testing.assert_array_equal(s.data.y,raw[~mask])
    w.undo();np.testing.assert_array_equal(s.data.y,raw)
    w.redo();assert len(s.data.x)==len(x)-10

def test_preview_failure_does_not_partially_apply(window):
    w=window;w.breaks.setText('200');w.preview_stitch();wait_jobs(w)
    assert w.preview=={} and all(len(s.steps)==1 for s in w.targets())

def test_guided_tracking_lock_hide_and_roundtrip(window,tmp_path):
    w=window;tr=add_track(w);w.create_guide()
    tr['guides']={sid:31+2*i for i,sid in enumerate(tr['order'])};w.radius.setValue(3);w.find_along_guide()
    assert [tr['points'][sid]['x'] for sid in tr['order']]==[30,32,34]
    assert [tr['guides'][sid] for sid in tr['order']]==[30,32,34]
    first=w.project.spectrum(tr['order'][0]);w.manual_track(first,30)
    before=copy.deepcopy(tr['points'][first.id]);tr['guides'][first.id]=80;w.find_along_guide()
    assert tr['points'][first.id]==before
    w.track_locked.setChecked(True);w.track_gray.setChecked(True);w.track_visible.setChecked(False)
    for method in (lambda:w.manual_track(first,50),w.find_along_guide,w.predict_track,w.create_guide,w.mark_missing,w.end_track):
        with pytest.raises(ValueError,match='锁定'):method()
    f=tmp_path/'locked.spectra';w.collect_settings();w.project.save(f);p=Project.load(f)
    assert p.tracks[0]['locked'] and p.tracks[0]['gray'] and not p.tracks[0]['visible']

def test_missing_peak_and_preserved_sequence(window):
    w=window;tr=add_track(w);w.manual_track(w.current(),30);w.predict_track()
    assert [tr['points'][sid]['x'] for sid in tr['order']]==[30,32,34]
    w.select_spectrum(tr['order'][1]);w.mark_missing();assert tr['points'][tr['order'][1]]['x'] is None
    assert tr['points'][tr['order'][2]]['x']==34

def test_drag_peak_handles_and_batch_locks(window):
    w=window
    for s in w.targets():
        c=float(s.data.x[np.argmax(s.data.y)])
        w.store_peaks(s,[w.make_peak(s,c,height=50,width=5)])
    sp=w.current();w.set_mode('peak');w.plot.canvas.draw()
    h=next(h for h in w.handles if h['sid']==sp.id and h['kind']=='width')
    w.drag_state=dict(h);w.canvas_motion(SimpleNamespace(inaxes=w.plot.ax,xdata=sp.metadata['initial_peaks'][0]['center']+4,ydata=h['y']))
    w.canvas_release(SimpleNamespace(inaxes=w.plot.ax,xdata=34))
    assert w.initial_peaks(sp)[0]['width']==8
    w.lock_center.setChecked(True);w.lock_width.setChecked(True);w.lock_height.setChecked(True)
    before=[copy.deepcopy(w.initial_peaks(s)[0]) for s in w.targets()]
    w.run_fit();wait_jobs(w)
    assert len(w.project.fits)==3
    for expected,fit in zip(before,w.project.fits):
        p=fit['peaks'][0]
        assert p['center']==expected['center'] and p['height']==expected['height'] and p['fwhm']==expected['width']

def test_editor_preserves_peak_identity_after_removing_row(window):
    w=window;s=w.current();peaks=[w.make_peak(s,30),w.make_peak(s,50)]
    peaks[1]['track_id']='test_track';d=PeakEditor(peaks,w);d.grid.removeRow(0)
    values=d.values()
    assert values[0]['id']==peaks[1]['id'] and values[0]['track_id']=='test_track'
    d.close()

def test_switching_complete_project_drops_old_ui_ids(window):
    w=window;old=w.current().id
    p=Project();g=p.add_group('新项目')
    s=Spectrum.create('new',np.arange(8.),np.arange(8.)+1,dict(group_id=g['id']))
    p.spectra.append(s);w.project=p;w.reset_workspace()
    assert w.current().id==s.id and w.current().id!=old
    w.project=Project();w.reset_workspace()
    assert w.current(False) is None and not w.visible

def test_lasso_outline_survives_plot_refresh(window):
    w=window;w.set_mode('lasso')
    assert w.lasso._selection_artist in w.plot.ax.lines
    w.draw(preserve=True)
    assert w.lasso._selection_artist in w.plot.ax.lines
    sp=w.current();x=sp.data.x;y=w.transform(sp,sp.data.y)
    w.on_lasso([(10,-1),(20,-1),(20,10),(10,10)])
    assert w.noise_masks[sp.id].any()
    assert w.lasso._selection_artist in w.plot.ax.lines
