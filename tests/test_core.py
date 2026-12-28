import copy
import json
import zipfile
import numpy as np
import pandas as pd
import pytest
from spectra_workbench.core import *
from spectra_workbench.dataio import read_table,import_spectra,export_project
from spectra_workbench.metadata import extract_conditions

def test_stitch_center_and_junction_preserved():
    x=np.arange(303.);y=np.r_[np.full(101,20.),np.full(101,10.),np.full(101,30.)]
    out,info=stitch(x,y,[100,201])
    assert out[100]==out[101]==15
    assert out[201]==out[202]==20
    assert np.array_equal(out[[50,151,252]],y[[50,151,252]])
    assert out[0]==20 and out[-1]==30
    assert info['actual']==[100,201]

@pytest.mark.parametrize('breaks',[[0],[302],[1],[100,100],[500]])
def test_stitch_invalid_boundaries(breaks):
    with pytest.raises(ValueError):stitch(np.arange(303.),np.ones(303),breaks)

def test_stitch_rejects_zero_and_opposite_signs():
    x=np.arange(30.)
    with pytest.raises(ValueError):stitch(x,np.r_[np.ones(15),np.zeros(15)],[14])
    with pytest.raises(ValueError):stitch(x,np.r_[np.ones(15),-np.ones(15)],[14])

def test_project_roundtrip_preserves_branches_and_sources(tmp_path):
    p=Project();g=p.add_group('实验 A');s=Spectrum.create('谱1',np.arange(10.),np.arange(10.)+1,dict(group_id=g['id']))
    p.spectra.append(s);p.sources['raw.txt']=b'original bytes\n'
    s.add(s.data.x,s.data.y*2,'乘2');old_id=s.data.id;s.undo();s.add(s.data.x,s.data.y*3,'乘3')
    p.tracks=[dict(id=uid(),name='峰',order=[s.id],points={s.id:dict(x=3.,step_id=s.data.id,status='已确认')},locked=True)]
    p.templates={'样式':copy.deepcopy(DEFAULT_STYLE)};p.settings['per_spectrum_test']=True;p.record('验证')
    f=tmp_path/'完整项目.spectra';p.save(f);q=Project.load(f)
    assert q.sources==p.sources and q.groups==p.groups and q.tracks==p.tracks
    assert q.spectra[0].data.id==s.data.id and len(q.spectra[0].steps)==3
    assert q.spectra[0].steps[1].id==old_id
    for a,b in zip(q.spectra[0].steps,s.steps):np.testing.assert_array_equal(a.y,b.y)
    with zipfile.ZipFile(f) as z:assert 'project.json' in z.namelist()

def test_atomic_save_old_file_survives_failure(tmp_path,monkeypatch):
    p=Project();f=tmp_path/'p.spectra';p.save(f);before=f.read_bytes()
    def fail(a,b):raise OSError('disk full')
    monkeypatch.setattr(os,'replace',fail)
    with pytest.raises(OSError):p.save(f)
    assert f.read_bytes()==before and not list(tmp_path.glob('*.tmp'))

def test_normalization_and_smoothing_guards():
    x=np.arange(20.);y=x+5
    assert normalize(x,y,'minmax')[0]==0 and normalize(x,y,'minmax')[-1]==1
    assert np.isclose(np.trapezoid(abs(normalize(x,y,'area')),x),1)
    with pytest.raises(ValueError):normalize(x,np.ones(20),'minmax')
    with pytest.raises(ValueError):smooth(x,y,8)
    with pytest.raises(ValueError):smooth(x*x,y,9)

@pytest.mark.parametrize('model',['Gaussian','Lorentzian','Pseudo-Voigt'])
def test_two_peak_parameter_recovery(model):
    x=np.linspace(0,100,1501);y=5+.02*x+profile(x,model,80,31,7,.3)+profile(x,model,55,49,10,.7)
    peaks=[dict(center=30,height=70,width=6,eta=.4,min=25,max=37),dict(center=50,height=50,width=9,eta=.6,min=42,max=56)]
    f=fit_peaks(x,y,peaks,model=model)
    assert f['rmse']<1e-6
    np.testing.assert_allclose([r['center'] for r in f['peaks']],[31,49],atol=1e-5)
    np.testing.assert_allclose([r['fwhm'] for r in f['peaks']],[7,10],atol=1e-5)

def test_all_three_locks_respected_per_spectrum():
    x=np.linspace(0,100,501)
    for c,h,w in [(30,80,9),(45,35,6)]:
        y=profile(x,'Gaussian',h,c,w)
        f=fit_peaks(x,y,[dict(center=c,height=h,width=w,lock_center=True,lock_height=True,lock_width=True)],background=-1)
        p=f['peaks'][0]
        assert (p['center'],p['height'],p['fwhm'])==(c,h,w)
        assert f['rmse']==0 and '所有参数' in f['warnings'][0]

def test_pv_recovers_bm_parameters_and_v0():
    v=np.linspace(30,23,25);p=bm_pressure(v,30,142,4.7)
    f=fit_pv(v,p,30)
    assert f['params']['V0']==30
    np.testing.assert_allclose([f['params']['B0'],f['params']['Bprime']],[142,4.7],rtol=1e-6)
    f=fit_pv(v,p,31,fit_v0=True)
    np.testing.assert_allclose([f['params']['V0'],f['params']['B0'],f['params']['Bprime']],[30,142,4.7],rtol=1e-5)

def test_tracking_local_maxima_missing_and_feature():
    x=np.linspace(0,100,1001);y=profile(x,'Gaussian',10,30,3)+profile(x,'Gaussian',30,42,8)
    r=suggest_peak(x,y,29,4)
    assert abs(r['x']-30)<.5
    r=suggest_peak(x,np.zeros_like(x),30,4)
    assert r['x'] is None and r['status']=='待审核缺失'

def test_import_shared_x_and_duplicates_and_original_header(tmp_path):
    f=tmp_path/'共享.csv';f.write_text('X,A,B\n3,4,7\n1,2,5\n2,3,6\n2,5,8\nbad,nan,9\n',encoding='utf-8')
    frame=read_table(f)
    with pytest.raises(ValueError):import_spectra(f,frame)
    spectra,report=import_spectra(f,frame,duplicate='mean')
    assert len(spectra)==2
    np.testing.assert_array_equal(spectra[0].data.x,[1,2,3]);np.testing.assert_array_equal(spectra[0].data.y,[2,4,4])
    assert spectra[0].metadata['removed_invalid']==1

def test_xlsx_import_mapping(tmp_path):
    f=tmp_path/'测试.xlsx';pd.DataFrame({'V':[1,.9,.8],'P':[0,10,25]}).to_excel(f,index=False)
    frame=read_table(f);spectra,_=import_spectra(f,frame,xcol=1,ycols=[0])
    np.testing.assert_array_equal(spectra[0].data.x,[0,10,25])

def test_group_archiving_and_wide_export_without_original_name(tmp_path):
    p=Project();g=p.add_group('A');h=p.add_group('B')
    for i in range(4):
        p.spectra.append(Spectrum.create(f'J-{i+1}GPa',np.arange(5.),np.arange(5.)+2,dict(group_id=g['id'] if i<3 else h['id'],sequence_value=i+1,sequence_unit='GPa')))
    h['archived']=True;assert len(p.active_spectra())==3
    t=dict(id=uid(),name='轨迹1',order=[s.id for s in p.spectra],points={},visible=False,locked=True)
    for i,s in enumerate(p.spectra):
        t['points'][s.id]=dict(x=10+i if i<2 else None,status='已确认' if i<2 else '确认缺失',step_id=s.data.id)
    p.tracks=[t];p.settings['sequence_label']='压力';dest=tmp_path/'out'
    export_project(p,dest,export_all=False,columns=dict(original=False,name=False,group=False,condition=True))
    data=pd.read_csv(dest/'峰位序列_按轨迹分列.csv')
    assert list(data.columns)==['压力 (GPa)','01_轨迹1']
    assert len(data)==3 and data.iloc[0,1]==10 and np.isnan(data.iloc[2,1])
    p.spectra[0].add(np.arange(5.),np.ones(5),'改变数据')
    export_project(p,tmp_path/'out2',export_all=False)
    assert pd.isna(pd.read_csv(tmp_path/'out2'/'峰位序列_按轨迹分列.csv').iloc[0,-1])

def test_regex_extraction_handles_negative_and_failed_names():
    specs=[Spectrum.create(n,np.arange(3.),np.ones(3)) for n in ['J-12.5GPa','J-140GPa','无压力']]
    rows=extract_conditions(specs,r'^J-(?P<value>\d+(?:\.\d+)?)GPa','value')
    assert [r['value'] for r in rows]==[12.5,140,None]
    assert rows[-1]['error']
    rows=extract_conditions(specs,'','',sequence=True,start=10,step=5)
    assert [r['value'] for r in rows]==[10,15,20]
