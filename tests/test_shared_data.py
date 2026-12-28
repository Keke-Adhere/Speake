import copy
import numpy as np
import pandas as pd
import pytest
from PyQt5.QtWidgets import QApplication,QTableWidgetItem
from spectra_workbench.core import Project,bm_pressure
from spectra_workbench.dioptas_data import scan_dioptas
from spectra_workbench.shared_data import ColumnExpression,calculate_column,filter_rows,table_record,frame_from_table,project_tables,xy_values
from spectra_workbench.project_data_dialog import ProjectDataDialog
from spectra_workbench.widgets import AnalysisDialog
from spectra_workbench.dataio import export_project


def test_expressions_filter_missing_and_source_preservation():
    frame=pd.DataFrame({'压力':[0,10,20,30],'a':[4,3,2,0],'项目':['A','A','B','B']});original=frame.copy(deep=True)
    derived=calculate_column(frame,'V','col("a") ^ 3')
    np.testing.assert_allclose(derived['V'],[64,27,8,0])
    np.testing.assert_allclose(ColumnExpression(frame).evaluate('c1 + row'),[1,12,23,34])
    assert filter_rows(derived,'col("压力") >= 10 and text("项目") == "A"')['V'].tolist()==[27]
    assert np.isnan(ColumnExpression(frame).evaluate('1 / col("a")')[-1])
    np.testing.assert_allclose(ColumnExpression(frame).evaluate('where(isfinite(1 / c2), sqrt(c2), 0)'),[2,np.sqrt(3),np.sqrt(2),0])
    pd.testing.assert_frame_equal(frame,original)
    with pytest.raises(ValueError,match='同名'):calculate_column(frame,'a','1')
    with pytest.raises(ValueError,match='判断'):filter_rows(frame,'1')


@pytest.mark.parametrize('expression',['__import__("os").system("echo unsafe")','col("a").mean()','[v for v in c1]','c1[0]','open("a")','lambda: 1'])
def test_only_whitelisted_non_executable_column_expressions(expression):
    with pytest.raises(ValueError):ColumnExpression(pd.DataFrame({'a':[1,2]})).evaluate(expression)


def test_table_steps_roundtrip_export_and_xy_rejection(tmp_path):
    raw=pd.DataFrame({'X':[1,2,3],'Y':[2,np.nan,6]});derived=calculate_column(raw,'Y2','c2*2')
    record=table_record('计算示例',derived,{'kind':'test'},[table_record('原表',raw),table_record('计算',derived)])
    p=Project(tables=[record]);path=tmp_path/'shared.spectra';p.save(path);restored=Project.load(path)
    assert restored.tables==p.tables and restored.tables[0]['rows'][1][1] is None
    np.testing.assert_allclose(xy_values(frame_from_table(record),'X','Y2')[0],[[1,4],[3,12]])
    with pytest.raises(ValueError,match='1 行'):xy_values(raw,'X','Y',False)
    export_project(restored,tmp_path/'export');assert list((tmp_path/'export').glob('table_*.csv'))


@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])


def test_dioptas_to_calculation_to_pv_and_generic_without_csv_roundtrip(app,tmp_path):
    folder=tmp_path/'data'
    volumes=np.linspace(100,86,8);pressures=bm_pressure(volumes,100,150,4.5)
    for i,(v,pres) in enumerate(zip(volumes,pressures)):
        path=folder/f'{i:06d}'/'B01'/'峰位峰宽汇总.csv';path.parent.mkdir(parents=True)
        path.write_text(f'图片名称,Peak1,FWHM1,Intensity1\nimg,{v**(1/3)},0.2,80\n',encoding='utf-8-sig')
    state=scan_dioptas(folder);state['mapping']={f'{i:06d}':float(pres) for i,pres in enumerate(pressures)}
    project=Project(dioptas=state);before=copy.deepcopy(state)
    chooser=ProjectDataDialog(project,select_xy=True,target='PV')
    assert chooser.y_column.currentIndex()==-1
    chooser.column_name.setText('V');chooser.expression.setText('col("Peak1")**3');chooser.calculate()
    assert chooser.y_column.currentText()=='V'
    chooser.use_xy();selection=chooser.selection;assert len(project.tables)==1
    pv=AnalysisDialog(project,'PV');pv.load_values(selection['values'],selection);pv.v0.setValue(100);pv.fit()
    assert pv.result is not None and abs(pv.result['params']['B0']-150)<1e-5
    pv.commit();assert project.analyses[0]['input_table']['table_id']==project.tables[0]['id']
    generic=AnalysisDialog(project,'polynomial');generic.load_values([[x,3*x+4] for x in range(8)],selection);generic.fit();generic.commit()
    np.testing.assert_allclose(project.analyses[-1]['coefficients_ascending'],[4,3],atol=1e-10)
    catalog=project_tables(project);assert any(item['id'].endswith(':parameters') for item in catalog)
    assert any(item['id'].endswith(':curve') for item in catalog)
    project.save(tmp_path/'pipeline.spectra');restored=Project.load(tmp_path/'pipeline.spectra')
    assert restored.dioptas==before and len(restored.tables[0]['steps'])==2
    assert restored.tables[0]['steps'][-1]['parameters']['expression']=='col("Peak1")**3'
    for dialog in (chooser,pv,generic):dialog.close()


def test_external_headerless_first_row_manual_edit_and_embedded_source(app,tmp_path):
    path=tmp_path/'input.csv';path.write_text('207,40\n215,71\n',encoding='utf-8-sig')
    p=Project();d=ProjectDataDialog(p,path=path);assert not d.header.isChecked() and len(d.frame)==2
    d.grid.setItem(0,1,QTableWidgetItem('41'));d.column_name.setText('new');d.expression.setText('c2 + 1');d.calculate()
    assert d.frame['new'].tolist()==[42,72]
    d.undo_step();assert d.frame.iloc[0,1]=='41'
    record=d.save_table();assert p.sources[record['source']['embedded_source']]==path.read_bytes()
    assert [step['label'] for step in record['steps']]==['导入外部表','手动编辑表格']
    d.close()
