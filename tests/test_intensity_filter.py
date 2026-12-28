import copy
import pytest
import pandas as pd
from PyQt5.QtWidgets import QApplication
from spectra_workbench.core import Project
from spectra_workbench.dioptas_data import filtered_subproject,master_table,write_summaries,scan_dioptas,normalize_intensity_filter
from spectra_workbench.dioptas_module import DioptasDialog

def state(root):
    return dict(root=str(root),target='峰位峰宽汇总',mapping={'P':10},project_names=['P'],report=[],subprojects=[dict(name='P',columns=['图片名称','Peak1','FWHM1','Intensity1','Area1','Peak1_SE','Peak2','FWHM2','Intensity2'],rows=[['a',12,.2,80,100,.01,14,.4,20],['b',13,.3,50,90,.02,15,.5,None],['c',14,.4,10,20,.03,16,.6,60]])])

def test_default_off_and_grouped_filter_does_not_mutate_source(tmp_path):
    s=state(tmp_path);original=copy.deepcopy(s)
    sub=s['subprojects'][0]
    assert filtered_subproject(sub)[1]==sub['rows']
    cols,rows,counts=filtered_subproject(sub,dict(enabled=True,threshold=50))
    assert cols==sub['columns']
    assert rows[0][1:6]==sub['rows'][0][1:6] and rows[0][6:]==[None]*3
    assert rows[1][1:]==[None]*8
    assert rows[2][1:6]==[None]*5 and rows[2][6:]==sub['rows'][2][6:]
    assert counts==dict(kept=2,rejected=4,missing_intensity=1)
    assert s==original
    inclusive=filtered_subproject(sub,dict(enabled=True,threshold=50,comparison='ge'))[1]
    assert inclusive[1][3]==50

def test_missing_strength_is_not_substituted_with_area_or_width():
    sub=dict(columns=['图片名称','峰位1','峰宽1','面积1','Peak2','FWHM2','Height2'],rows=[['x',10,500,10000,20,.2,100]])
    _,rows,stats=filtered_subproject(sub,dict(enabled=True,threshold=50))
    assert rows==[['x',None,None,None,20,.2,100]]
    assert stats['missing_intensity']==1

def test_unnumbered_headers_and_nan():
    sub=dict(columns=['图片名称','Center','Width','Intensity','Area'],rows=[['x',10,.2,30,300],['y',11,.2,float('nan'),300]])
    _,rows,stats=filtered_subproject(sub,dict(enabled=True,threshold=10))
    assert rows[0]==sub['rows'][0] and rows[1]==['y',None,None,None,None]
    assert stats['kept']==1 and stats['missing_intensity']==1

@pytest.mark.parametrize('threshold',[float('inf'),float('nan'),'invalid'])
def test_invalid_threshold_rejected(threshold):
    with pytest.raises(ValueError):normalize_intensity_filter(dict(enabled=True,threshold=threshold))

def test_export_preview_restore_and_roundtrip_agree(tmp_path):
    s=state(tmp_path);raw=copy.deepcopy(s['subprojects'])
    s['intensity_filter']=dict(enabled=True,threshold=50,comparison='gt')
    columns,rows=master_table(s)
    report=write_summaries(s,tmp_path/'export')
    parent=pd.read_csv(tmp_path/'export'/'项目峰位峰宽汇总.csv')
    child=pd.read_csv(tmp_path/'export'/'P'/'P_子项目峰位峰宽汇总.csv')
    assert pd.isna(parent.loc[0,'Peak2']) and pd.isna(child.loc[0,'FWHM2'])
    assert parent.loc[0,'Intensity1']==80 and len(parent)==3
    assert report['intensity_counts']['kept']==2
    p=Project(dioptas=s);p.save(tmp_path/'p.spectra');loaded=Project.load(tmp_path/'p.spectra')
    assert loaded.dioptas['subprojects']==raw
    loaded.dioptas['intensity_filter']['enabled']=False
    assert master_table(loaded.dioptas)[1][0][-1]==20

def test_scan_preserves_rule_and_raw_snapshots(tmp_path):
    folder=tmp_path/'P'/'fit';folder.mkdir(parents=True)
    (folder/'峰位峰宽汇总.csv').write_text('图片名称,Peak1,FWHM1,Intensity1\na,10,.2,20\n',encoding='utf-8-sig')
    s=scan_dioptas(tmp_path,previous=dict(intensity_filter=dict(enabled=True,threshold=50)))
    assert s['subprojects'][0]['rows'][0][1]==10
    assert master_table(s)[1][0][2:]==[None]*3
    s2=scan_dioptas(tmp_path,previous=s)
    assert s2['history'][0]['intensity_filter']['enabled']

def test_ui_pool_has_no_premature_filter_and_migrates_legacy_recipe(tmp_path):
    app=QApplication.instance() or QApplication([])
    original=state(tmp_path);original['intensity_filter']=dict(enabled=True,threshold=50)
    p=Project(dioptas=original);d=DioptasDialog(p)
    assert not hasattr(d,'intensity_enabled') and d.tabs.count()==3
    assert not d.state['intensity_filter']['enabled'] and d.state['analysis_filter_defaults']['enabled']
    assert d.state['subprojects'][0]['rows'][0][6]==14
    d.ycol.setCurrentText('Peak2');assert len(d.plot_data()[0])==3
    d.save_to_project();p.save(tmp_path/'saved.spectra');d.close()
    restored=Project.load(tmp_path/'saved.spectra');assert not restored.dioptas['intensity_filter']['enabled']
    assert restored.dioptas['analysis_filter_defaults']['threshold']==50
