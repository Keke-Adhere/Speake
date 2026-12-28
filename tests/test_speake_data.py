import numpy as np
import pandas as pd
import pytest
from spectra_workbench.core import Project,Spectrum,fit_peaks,candidates
from spectra_workbench.speake_data import append_operation,update_mask,pipeline,copy_group,ensure_workspace,segment_plan,factors,infer_pairs
from spectra_workbench.speake_import import import_mapped,load_frame

def test_null_preserves_grid_and_survives_archive(tmp_path):
    x=np.linspace(0,10,301);y=np.sin(x)+3;s=Spectrum.create('sample',x,y);p=Project(spectra=[s]);g=p.add_group('raw');s.metadata['group_id']=g['id']
    append_operation(s,dict(kind='mask',id='roi',name='region',ranges=[[40,49]],active=True),'screen')
    assert np.array_equal(s.data.x,x) and len(s.data.y)==301 and np.isnan(s.data.y[40:50]).all()
    path=tmp_path/'data.spectra';p.save(path);q=Project.load(path);t=q.spectra[0]
    np.testing.assert_array_equal(t.steps[0].y,y);np.testing.assert_equal(t.data.y,s.data.y)
    update_mask(t,'roi',active=False);np.testing.assert_allclose(t.data.y,y)

def test_mask_release_replays_later_formula_not_original_y():
    x=np.arange(20.);s=Spectrum.create('s',x,x+1)
    append_operation(s,dict(kind='mask',id='r',ranges=[[2,4]],active=True),'screen')
    append_operation(s,dict(kind='formula',expression='Y*2+X'),'formula')
    update_mask(s,'r',active=False)
    np.testing.assert_allclose(s.data.y,(x+1)*2+x)

def test_all_masked_keeps_shape_and_zero_is_real():
    x=np.arange(30.);s=Spectrum.create('s',x,x)
    append_operation(s,dict(kind='cell',row=1,value=0.),'zero');assert s.data.y[1]==0
    append_operation(s,dict(kind='mask',id='r',ranges=[[0,29]],active=True),'all')
    assert len(s.data.y)==len(x) and np.isnan(s.data.y).all() and candidates(x,s.data.y)==[]
    with pytest.raises(ValueError,match='有限'):fit_peaks(x,s.data.y,[dict(center=10,height=1,width=1)])

def test_fit_skips_null_pairs_without_mutating_input():
    x=np.linspace(-5,5,401);y=2*np.exp(-4*np.log(2)*(x-.4)**2/1.2**2)+.3;y[20:50]=np.nan;original=y.copy()
    result=fit_peaks(x,y,[dict(center=.5,height=1.8,width=1.,min=-2,max=2,wmin=.2,wmax=3)],background=0)
    assert len(result['x'])==371 and abs(result['peaks'][0]['center']-.4)<1e-6
    np.testing.assert_equal(y,original)

def test_workspace_copy_is_independent_nullable_snapshot():
    p=Project();state=ensure_workspace(p);g=p.add_group('A');g.update(stage='raw',speake_project=state['active_project']);s=Spectrum.create('s',np.arange(10.),np.arange(10.));s.metadata['group_id']=g['id'];p.spectra.append(s)
    new=copy_group(p,g['id'],'clean',state['active_project']);t=p.spectra[-1];t.add(t.data.x,np.full(10,np.nan),'screen')
    assert new['name']=='A' and t.id!=s.id and np.isfinite(s.data.y).all()

def test_stitch_centers_edges_and_null_positions():
    x=np.arange(30.);y=np.r_[np.full(10,4.),np.full(10,8.),np.full(10,6.)];y[3]=np.nan
    plan=segment_plan(x,y,[9,19]);f=factors(x,plan);out=y*f
    assert np.isnan(out[3]) and len(out)==30 and np.all((f>0)&(f<=1))
    assert out[9]==pytest.approx(out[10]) and out[19]==pytest.approx(out[20])
    for seg in plan['segments']:assert factors(np.array([seg['c']]),plan)[0]==pytest.approx(1.)

def test_column_mapping_shared_paired_and_missing(tmp_path):
    assert infer_pairs(['X','Y1','Y2'])==[(0,1),(0,2)]
    assert infer_pairs(['X1','Y1','X2','Y2'])==[(0,1),(2,3)]
    frame=pd.DataFrame({'X':[1,2,3,4],'Y':[None,0,3,4]});path=tmp_path/'s.csv';frame.to_csv(path,index=False)
    specs,table,key=import_mapped(path,frame,[(0,1)])
    assert len(specs[0].data.x)==4 and np.isnan(specs[0].data.y[0]) and specs[0].data.y[1]==0 and table['rows'][0][1] is None
    loaded=load_frame(path);assert len(loaded)==4 and loaded.iloc[0,0]==1 and np.isnan(loaded.iloc[0,1])

def test_baseline_ignores_missing_edge_samples():
    from spectra_workbench.baseline import seed_config,prepare_subtraction
    x=np.arange(100.);y=x*.05+3;y[:4]=np.nan;y[-4:]=np.nan;s=Spectrum.create('edge gaps',x,y,allow_missing=True)
    config=seed_config(s);assert np.isfinite(config['anchors']).all();s.metadata['manual_baseline']=config
    prepared=prepare_subtraction(s);assert np.isnan(prepared['y'][:4]).all() and np.isfinite(prepared['y'][4:-4]).all()

def test_overlapping_regions_stay_a_union_after_releasing_first():
    from spectra_workbench.speake_data import screen_reference_y
    x=np.arange(20.);y=np.full(20,3.);y[0]=np.nan;s=Spectrum.create('overlap',x,y,allow_missing=True)
    append_operation(s,dict(kind='mask',id='first',ranges=[[3,8]],active=True),'A')
    reference=screen_reference_y(s);assert np.isnan(reference[0]) and np.isfinite(reference[3:9]).all()
    mask=(x>=6)&(x<=11)&np.isfinite(reference)
    from spectra_workbench.speake_data import index_ranges
    append_operation(s,dict(kind='mask',id='second',ranges=index_ranges(mask),active=True),'B');update_mask(s,'first',False)
    assert np.isfinite(s.data.y[3:6]).all() and np.isnan(s.data.y[6:12]).all() and np.isnan(s.data.y[0])

def test_copy_retains_folder_and_remaps_scientific_provenance():
    p=Project();state=ensure_workspace(p);pid=state['active_project'];state['folders'].append(dict(id='f',name='region A',project=pid,stage='fit'));g=p.add_group('same names');g.update(stage='fit',speake_project=pid,folder='f')
    s=Spectrum.create('sample',np.arange(10.),np.arange(10.));s.metadata.update(group_id=g['id'],initial_step=s.data.id,initial_peaks=[dict(track_id='tr')]);p.spectra.append(s)
    p.fits.append(dict(id='fit',step_id=s.data.id,spectrum_id=s.id));p.tracks.append(dict(id='tr',name='T',order=[s.id],points={s.id:dict(x=3,step_id=s.data.id,fit_id='fit')},locked=True))
    group=copy_group(p,g['id'],'plot',pid);t=p.spectra[-1];fit=p.fits[-1];tr=p.tracks[-1]
    assert group['folder']!='f' and next(f for f in state['folders'] if f['id']==group['folder'])['name']=='region A'
    assert fit['spectrum_id']==t.id and fit['step_id']==t.data.id and tr['points'][t.id]['fit_id']==fit['id'] and tr['points'][t.id]['step_id']==t.data.id
    assert t.metadata['initial_peaks'][0]['track_id']==tr['id'] and t.metadata['initial_step']==t.data.id and tr['locked']
