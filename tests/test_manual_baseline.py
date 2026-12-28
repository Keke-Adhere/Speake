import copy
from types import SimpleNamespace
import time
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication,QTableWidgetItem
from PyQt5.QtTest import QTest
from spectra_workbench.baseline import *
from spectra_workbench.core import Project,Spectrum,profile
from spectra_workbench.app import Workbench
from spectra_workbench.baseline_dialog import BaselineDialog

def spectrum(name='s',shift=0):
    x=np.linspace(0,100,1001)
    return Spectrum.create(name,x,10+shift+.2*x+profile(x,'Gaussian',60,50,6))

def test_polyline_and_natural_spline_endpoint_extension():
    x=np.linspace(0,100,101);a=[[10,12],[50,20],[90,28]]
    for kind in ('polyline','spline'):
        b=anchor_baseline(x,a,kind)
        np.testing.assert_allclose(b[10:91],10+.2*x[10:91],atol=1e-12)
        assert np.all(b[:10]==12) and np.all(b[91:]==28)
    curved=anchor_baseline(x,[[0,0],[50,10],[100,0]],'spline')
    assert curved[50]==10 and curved[0]==0 and abs(curved[-1])<1e-10

@pytest.mark.parametrize('anchors',[[[0,1]],[[0,1],[0,2]],[[-1,1],[50,2]],[[0,float('nan')],[50,2]]])
def test_baseline_rejects_invalid_anchors(anchors):
    with pytest.raises(ValueError):anchor_baseline(np.arange(101.),anchors)

def test_repeated_subtraction_recomputes_from_source_and_preserves_history(tmp_path):
    sp=spectrum();raw=sp.data.y.copy();source=sp.data.id
    sp.metadata['manual_baseline']=dict(source_step=source,method='polyline',anchors=[[0,10],[100,30]])
    p=prepare_subtraction(sp);apply_subtraction(sp,p)
    np.testing.assert_allclose(sp.data.y,profile(sp.data.x,'Gaussian',60,50,6),atol=1e-12)
    count=len(sp.steps);step=sp.data.id
    p=prepare_subtraction(sp);assert p['reuse'];apply_subtraction(sp,p)
    assert len(sp.steps)==count and sp.data.id==step
    sp.metadata['manual_baseline']['anchors']=[[0,9],[100,29]]
    p=prepare_subtraction(sp);assert not p['reuse'];apply_subtraction(sp,p)
    np.testing.assert_allclose(sp.data.y,raw-(9+.2*sp.data.x),atol=1e-12)
    assert sp.data.params['baseline_source_step']==source
    project=Project();group=project.add_group('g');sp.metadata['group_id']=group['id'];project.spectra.append(sp)
    file=tmp_path/'bg.spectra';project.save(file);loaded=Project.load(file)
    np.testing.assert_array_equal(loaded.spectra[0].steps[0].y,raw)
    assert prepare_subtraction(loaded.spectra[0])['reuse']

def test_stale_baseline_and_batch_copy_positions():
    a=spectrum();b=spectrum('b',20);config=dict(source_step=a.data.id,method='polyline',anchors=[[0,10],[100,30]])
    other=copy_anchor_positions(config,b)
    assert [r[0] for r in other['anchors']]==[0,100]
    assert other['anchors'][0][1]>29 and other['source_step']==b.data.id
    a.metadata['manual_baseline']=config;a.add(a.data.x,a.data.y*2,'归一化')
    with pytest.raises(ValueError,match='数据版本'):prepare_subtraction(a)

@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])

def wait_worker(w):
    until=time.monotonic()+30
    while w.busy and time.monotonic()<until:QTest.qWait(20)
    assert not w.busy

def test_optional_subtraction_fit_restore_and_export(app,tmp_path):
    from spectra_workbench.dataio import export_project
    import pandas as pd
    w=Workbench();g=w.project.add_group('g');sp=spectrum();sp.metadata['group_id']=g['id'];w.project.spectra.append(sp);w.reset_workspace()
    raw=sp.data.y.copy();w.store_peaks(sp,[w.make_peak(sp,49,height=55,width=7)])
    # Default stays off and fitting does not mutate data.
    assert not w.subtract_baseline.isChecked()
    w.run_fit();wait_worker(w);assert len(sp.steps)==1
    np.testing.assert_array_equal(sp.data.y,raw)
    sp.metadata['manual_baseline']=dict(source_step=sp.data.id,method='spline',anchors=[[0,10],[100,30]])
    w.subtract_baseline.setChecked(True);assert not w.background.isEnabled()
    w.run_fit();wait_worker(w)
    assert len(sp.steps)==2 and w.project.fits[-1]['step_id']==sp.data.id
    assert w.project.fits[-1]['options']['background']==-1
    assert abs(w.project.fits[-1]['peaks'][0]['center']-50)<1e-6
    np.testing.assert_allclose(w.project.fits[-1]['input_before_subtraction'],raw)
    before=sp.data.id;w.run_fit();wait_worker(w)
    assert sp.data.id==before and len(sp.steps)==2
    export_project(w.project,tmp_path/'export')
    frame=pd.read_csv(next((tmp_path/'export').glob('fit_002_*.csv')))
    assert {'manual_baseline','input_before_subtraction','total_fit_on_input'}<=set(frame.columns)
    w.restore_manual_baseline();np.testing.assert_array_equal(sp.data.y,raw)
    w.subtract_baseline.setChecked(False);assert w.background.isEnabled()
    w.collect_settings();assert not w.project.settings['subtract_baseline']
    w.dirty=False;w.close()

def test_baseline_editor_preview_cancel_does_not_change_data(app):
    p=Project();g=p.add_group('g');sp=spectrum();sp.metadata['group_id']=g['id'];p.spectra.append(sp);raw=sp.data.y.copy()
    d=BaselineDialog([sp],p)
    d.add_row();d.method.setCurrentIndex(1);d.plot.canvas.draw()
    assert len(d.configs[sp.id]['anchors'])==3
    d.drag_index=1
    d.move(SimpleNamespace(inaxes=d.raw_ax,xdata=40.,ydata=18.));d.release(None)
    assert d.configs[sp.id]['anchors'][1]==[40.,18.]
    d.grid.setItem(0,0,QTableWidgetItem('60'))
    assert float(d.grid.item(0,0).text())==d.configs[sp.id]['anchors'][0][0]==40.
    d.reject()
    assert 'manual_baseline' not in sp.metadata
    np.testing.assert_array_equal(sp.data.y,raw)
    d2=BaselineDialog([sp],p);d2.commit()
    assert sp.metadata['manual_baseline']['source_step']==sp.data.id and len(sp.steps)==1
