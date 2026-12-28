import copy
import time
from types import SimpleNamespace
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest
from spectra_workbench.app import Workbench
from spectra_workbench.core import Project,Spectrum,profile,uid
from spectra_workbench.fit_selection import FitSelectionDialog


@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    w=Workbench();p=Project();x=np.linspace(0,100,501)
    for gindex in range(2):
        group=p.add_group(f'合成组{gindex}')
        for index in range(3):
            p.spectra.append(Spectrum.create(str(index),x,5+profile(x,'Gaussian',30,25+index,5)+profile(x,'Gaussian',20,65+index,7),dict(group_id=group['id'])))
    w.project=p;w.reset_workspace();w.scope.setCurrentIndex(2)
    for number in range(2):
        track=dict(id=uid(),name=f'T{number}',order=[s.id for s in p.spectra],points={},locked=False)
        for index,sp in enumerate(p.spectra):track['points'][sp.id]=dict(x=(25 if number==0 else 65)+index%3,step_id=sp.data.id,status='人工确认',width=5 if number==0 else 7)
        p.tracks.append(track)
    w.refresh_tracks();w.peaks_from_tracks();w.background.setCurrentIndex(1)
    yield w
    if w.worker:w.worker.wait(30000)
    w.dirty=False;w.close();app.processEvents()


def wait(w):
    until=time.monotonic()+25
    while w.busy and time.monotonic()<until:QTest.qWait(20)
    assert not w.busy


def test_stacked_unchecked_spectra_and_unselected_tracks_stay_unchanged(window):
    w=window;selected=w.project.spectra[:2];excluded=w.project.spectra[2]
    w.refresh_tree(checked=[s.id for s in selected]);w.fit_track_ids=[w.project.tracks[0]['id']];w.fit_unassigned=False
    protected=copy.deepcopy(w.initial_peaks(selected[0])[1]);untouched=copy.deepcopy(excluded.metadata);track_before=copy.deepcopy(w.project.tracks[1]['points'])
    with pytest.raises(ValueError,match='锁定'):w.store_peaks(excluded,[])
    w.select_spectrum(excluded.id)
    with pytest.raises(ValueError,match='没有选中'):w.run_fit(current_only=True)
    with pytest.raises(ValueError,match='锁定'):w.auto_peaks()
    w.select_spectrum(selected[0].id);w.run_fit();wait(w)
    assert [r['spectrum_id'] for r in w.project.fits]==[s.id for s in selected]
    assert excluded.metadata==untouched and w.initial_peaks(selected[0])[1]==protected
    assert w.project.tracks[1]['points']==track_before
    assert w.project.fits[0]['peaks'][1]['locked']==dict(center=True,width=True,height=True)
    assert w.project.fits[0]['peaks'][1]['center']==protected['center']
    w.set_mode('peak');assert all(w.initial_peaks(w.project.spectrum(h['sid']))[h['index']]['track_id']==w.project.tracks[0]['id'] for h in w.handles)


def test_single_mode_fits_only_current_and_advances_after_success(window):
    w=window;w.refresh_tree(checked=[]);w.scope.setCurrentIndex(3);w.view_mode.setCurrentIndex(1)
    start=w.current();w.fit_current_next();wait(w)
    assert len(w.project.fits)==1 and w.project.fits[0]['spectrum_id']==start.id
    assert w.current().id==w.project.spectra[1].id and w.display_spectra()==[w.current()]
    w.select_spectrum(w.project.spectra[2].id);w.fit_current_next();wait(w)
    assert w.current().id==w.project.spectra[2].id


def test_batch_locks_are_temporary_and_sequential_carries_with_group_reset(window):
    w=window;w.scope.setCurrentIndex(3);w.fit_sequence.setCurrentIndex(1);w.lock_center.setChecked(True)
    w.peaks_from_tracks();w.run_fit();wait(w)
    assert len(w.project.fits)==6
    for index,result in enumerate(w.project.fits):
        assert result['selection']['previous_fit_id']==(None if index in (0,3) else w.project.fits[index-1]['id'])
        assert all(not row['lock_center'] for row in w.initial_peaks(w.project.spectra[index]))
        assert result['options']['peaks'][0]['center']==25+index%3
    w.collect_settings();assert w.project.settings['fit_sequence']==1


def test_confirmed_missing_tracks_skip_spectrum_without_inventing_peak(window):
    w=window;sp=w.project.spectra[2]
    for track in w.project.tracks:track['points'][sp.id]=dict(x=None,status='确认缺失',step_id=sp.data.id)
    w.peaks_from_tracks();assert w.initial_peaks(sp)==[]
    w.run_fit();wait(w);assert len(w.project.fits)==2
    assert all(f['spectrum_id']!=sp.id for f in w.project.fits)


def test_guide_drag_and_find_preserve_unchecked_spectrum(window):
    w=window;track=w.project.tracks[0];w.create_guide();sp=w.project.spectra[2]
    w.refresh_tree(checked=[s.id for s in w.project.spectra[:2]])
    before=copy.deepcopy(track['points'][sp.id]);guide=track['guides'][sp.id]
    w.drag_state=dict(kind='guide_line',start_x=0,original=copy.deepcopy(track['guides']))
    w.canvas_motion(SimpleNamespace(inaxes=w.plot.ax,xdata=2));w.drag_state=None
    assert track['guides'][sp.id]==guide
    w.find_along_guide();assert track['points'][sp.id]==before


def test_track_selection_dialog_and_project_roundtrip(window,tmp_path):
    w=window;w.fit_track_ids=[w.project.tracks[0]['id']];w.fit_unassigned=False
    dialog=FitSelectionDialog(w);spectra,tracks,unassigned=dialog.values()
    assert len(spectra)==6 and tracks==w.fit_track_ids and not unassigned
    w.collect_settings();w.project.save(tmp_path/'selection.spectra');w.project=Project.load(tmp_path/'selection.spectra');w.reset_workspace()
    assert w.fit_track_ids==tracks and not w.fit_unassigned
    dialog.close()
