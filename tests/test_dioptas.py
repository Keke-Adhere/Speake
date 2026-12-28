import copy
from pathlib import Path
import pandas as pd
import pytest
from spectra_workbench.dioptas_data import *
from spectra_workbench.core import Project

def csv_file(path,text):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8-sig')

def test_scan_aggregate_valid_rows_order_and_missing_columns(tmp_path):
    csv_file(tmp_path/'000207'/'B2-002'/'峰位峰宽汇总.csv','图片名称,Peak1,FWHM1,Intensity1,Peak2,FWHM2\n0003.tif,13,.2,80,17,.3\n0004.tif,14,.3,60,,\n')
    csv_file(tmp_path/'000207'/'B2-001'/'峰位峰宽汇总.csv','图片名称,Peak1,FWHM1,Intensity1\n0000.tif,12,.1,20\nbad.tif,nan,.2,30\n')
    csv_file(tmp_path/'000208'/'B1'/'峰位峰宽汇总.csv','图片名称,Peak1,FWHM1,Intensity1\n0000.tif,15,.3,50\n')
    csv_file(tmp_path/'000209'/'B1'/'峰位峰宽汇总.csv','图片名称,Peak1,FWHM1\nfail.tif,,\n')
    state=scan_dioptas(tmp_path)
    assert [s['name'] for s in state['subprojects']]==['000207','000208']
    sub=state['subprojects'][0]
    assert sub['columns']==['图片名称','Peak1','FWHM1','Intensity1','Peak2','FWHM2']
    assert [r[0] for r in sub['rows']]==['0000.tif','0003.tif','0004.tif']
    assert sub['rows'][0][-1] is None
    assert state['report'][0]['rejected'][0]['line']==3
    state['mapping']={'000207':20.5,'000208':30}
    cols,rows=master_table(state)
    assert cols[:2]==['项目名称','压力 (GPa)']
    assert rows[0][:2]==['000207',20.5] and rows[-1][:2]==['000208',30]
    report=write_summaries(state)
    assert len(report['paths'])==3 and report['rows']==4
    frame=pd.read_csv(tmp_path/'项目峰位峰宽汇总.csv',dtype={'项目名称':str})
    assert frame['项目名称'].tolist()==['000207']*3+['000208']
    # Generated summaries are not recursively aggregated again.
    again=scan_dioptas(tmp_path,previous=state)
    assert sum(len(s['rows']) for s in again['subprojects'])==4
    assert again['mapping']['000207']==20.5 and len(again['history'])==1

def test_reuse_mapping_new_root_and_existing_summary_fallback(tmp_path):
    other=tmp_path/'new'
    csv_file(other/'000207'/'000207_子项目峰位峰宽汇总.csv','图片名称,Peak1,FWHM1\nimg.tif,13,.2\n')
    state=scan_dioptas(other,previous=dict(mapping={'000207':8,'removed':15},x_label='温度',x_unit='K'),folder_filter={'recursive':True})
    assert state['mapping']['000207']==8 and state['mapping']['removed']==15
    assert state['report'][0]['status']=='使用已有子项目汇总'
    cols,rows=master_table(state);assert cols[1]=='温度 (K)' and rows[0][1]==8
    p=Project(dioptas=state);p.save(tmp_path/'project.spectra')
    assert Project.load(tmp_path/'project.spectra').dioptas==state

def test_invalid_summaries_and_negative_width(tmp_path):
    for name,text in [('bad','图片名称,Peak1,FWHM1\nx,13,-1\n'),('empty','图片名称,Peak1\n'),('columns','图片名称,Peak1,Peak1\nx,1,2\n')]:
        f=tmp_path/(name+'.csv');csv_file(f,text)
        with pytest.raises(ValueError):load_summary(f)

def test_write_backup_and_rollback(tmp_path,monkeypatch):
    csv_file(tmp_path/'A'/'fit'/'峰位峰宽汇总.csv','图片名称,Peak1,FWHM1\nx,10,.1\n')
    state=scan_dioptas(tmp_path);write_summaries(state)
    old_master=(tmp_path/'项目峰位峰宽汇总.csv').read_bytes()
    old_sub=(tmp_path/'A'/'A_子项目峰位峰宽汇总.csv').read_bytes()
    state['mapping']['A']=100
    real=os.replace;calls=[]
    def fail_second(src,dst):
        calls.append(dst)
        if len(calls)==2:raise OSError('locked output')
        return real(src,dst)
    monkeypatch.setattr(os,'replace',fail_second)
    with pytest.raises(OSError):write_summaries(state)
    assert (tmp_path/'项目峰位峰宽汇总.csv').read_bytes()==old_master
    assert (tmp_path/'A'/'A_子项目峰位峰宽汇总.csv').read_bytes()==old_sub
    assert not list(tmp_path.rglob('*.tmp'))

def test_cancel_is_read_only(tmp_path):
    (tmp_path/'A').mkdir()
    with pytest.raises(InterruptedError):scan_dioptas(tmp_path,cancelled=lambda:True)
    assert not list(tmp_path.rglob('*.csv'))
