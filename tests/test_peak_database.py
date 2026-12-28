import copy
import time
import pandas as pd
import pytest
from PyQt5 import QtCore as QC,QtWidgets as QW
from PyQt5.QtTest import QTest
from spectra_workbench.core import Project
from spectra_workbench.dioptas_data import scan_dioptas,master_table
from spectra_workbench.peak_database import store_active,activate,active_projects,remove_rows,undo_edit,rename,new_data_project,add_rows,database_records,create_statistics_project
from spectra_workbench.statistical_groups import identify_records,make_statistical_group
from spectra_workbench.dioptas_module import DioptasDialog
from spectra_workbench.shared_data import project_tables
from spectra_workbench.dataio import export_project


def setup_project(folder):
    for project,x in [('000207',40),('000215',71)]:
        for fit,values in [('B01',[10,20]),('B01-O',[30,40])]:
            target=folder/project/fit/'峰位峰宽汇总.csv';target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text('图片名称,Peak1,FWHM1,Intensity1\n'+''.join(f'{i}.tif,{value},2,{1 if i==0 else 3}\n' for i,value in enumerate(values)),encoding='utf-8-sig')
    state=scan_dioptas(folder);state['mapping']={'000207':40,'000215':71};p=Project();item=store_active(p,state);return p,item


def test_delete_undo_keeps_x_provenance_and_identity(tmp_path):
    project,item=setup_project(tmp_path/'母项目');original=copy.deepcopy(item['state']);before=identify_records(database_records(project));second=before[1]['record_id']
    assert remove_rows(project,[dict(dataset=item['id'],sub='000207',row=0)])==1
    assert len(item['state']['subprojects'][0]['rows'])==3 and item['state']['mapping']['000207']==40
    assert identify_records(database_records(project))[0]['record_id']==second
    undo_edit(project);assert project.dioptas==original
    project.save(tmp_path/'database.spectra');restored=Project.load(tmp_path/'database.spectra');assert restored.peak_projects==project.peak_projects


def test_names_are_aliases_and_rescan_keeps_mapping_and_folder_alias(tmp_path):
    project,item=setup_project(tmp_path/'母项目');before=identify_records(database_records(project))
    rename(project,dict(dataset=item['id']),'样品 A');rename(project,dict(dataset=item['id'],sub='000207'),'40 GPa 升压')
    rename(project,dict(dataset=item['id'],sub='000207',folder='B01'),'中心区域')
    assert item['state']['mapping']['000207']==40 and item['state']['subprojects'][0]['name']=='000207'
    after=identify_records(database_records(project));assert before[0]['record_id']==after[0]['record_id']
    assert after[0]['project_label']=='40 GPa 升压' and next(r for r in after if r['raw_folder']=='B01')['folder']=='中心区域'
    refreshed=scan_dioptas(tmp_path/'母项目',previous=item['state']);assert refreshed['subprojects'][0]['display_name']=='40 GPa 升压'
    assert refreshed['mapping']['000207']==40


def test_cross_project_copy_is_transactional_and_preserves_different_x(tmp_path):
    project,item=setup_project(tmp_path/'母项目');original=copy.deepcopy(item['state']);destination=new_data_project(project,'区域纵向比较','压力','GPa')
    refs=[dict(dataset=item['id'],sub='000207',rows=[0,1]),dict(dataset=item['id'],sub='000215',rows=[0])]
    assert add_rows(project,destination['id'],refs)==3
    assert [len(s['rows']) for s in destination['state']['subprojects']]==[2,1]
    assert destination['state']['mapping']=={'000207':40,'000215':71}
    assert item['state']==original
    assert database_records(project,[dict(dataset=destination['id'])])[0]['source_dataset_id']==item['id']
    before=copy.deepcopy(project.peak_projects)
    with pytest.raises(ValueError,match='X 与来源不同'):add_rows(project,destination['id'],[dict(dataset=item['id'],sub='000215',row=0)],'000207')
    assert project.peak_projects==before
    destination['state']['x_unit']='K'
    with pytest.raises(ValueError,match='单位'):add_rows(project,destination['id'],refs)
    empty=new_data_project(project,'空项目','压力','GPa');assert remove_rows(project,[dict(dataset=empty['id'])])==0
    assert all(item['id']!=empty['id'] for item in active_projects(project));undo_edit(project)
    assert any(item['id']==empty['id'] for item in active_projects(project))


def test_statistics_dataset_can_be_analysed_again_and_exported(tmp_path):
    project,item=setup_project(tmp_path/'原数据');records=database_records(project,[dict(dataset=item['id'],sub='000207')])
    first=make_statistical_group([r for r in records if r['folder']=='B01'],'中心',weight='height');second=make_statistical_group([r for r in records if r['folder']=='B01-O'],'边缘')
    result=create_statistics_project(project,[first,second],{},'统计均值',x_label='压力')
    assert result['state']['x_label']=='压力' and len(result['state']['subprojects'])==1
    assert result['state']['mapping']=={'000207':40}
    derived=database_records(project,[dict(dataset=result['id'])]);assert [r['center'] for r in derived]==[17.5,35]
    again=make_statistical_group(derived,'二次平均');assert again['summary_rows'][0]['峰位_均值']==26.25
    assert result['state']['statistics_sources'][0]['input_records']==first['input_records']
    assert any(entry['id']=='dioptas:master' for entry in project_tables(project))
    export_project(project,tmp_path/'export');assert len(list((tmp_path/'export').glob('peak_project_*')))==2
    project.save(tmp_path/'derived.spectra');assert Project.load(tmp_path/'derived.spectra').peak_projects[-1]['kind']=='statistics'


def test_multiple_peaks_become_one_row_per_statistical_group(tmp_path):
    project,item=setup_project(tmp_path/'多峰');data=database_records(project,[dict(dataset=item['id'],sub='000207')]);extra=copy.deepcopy(data)
    for row in extra:row['peak']='峰2';row['center']+=100
    group=make_statistical_group(data+extra,'多峰均值');result=create_statistics_project(project,[group],{},'多峰结果')
    assert len(result['state']['subprojects'][0]['rows'])==1
    records=database_records(project,[dict(dataset=result['id'])]);assert len(records)==2 and records[1]['center']-records[0]['center']==100


def test_default_hierarchy_collapsed_children_and_delete_focus_guard(tmp_path):
    app=QW.QApplication.instance() or QW.QApplication([]);project,item=setup_project(tmp_path/'母项目')
    dialog=DioptasDialog(project);dialog.show();app.processEvents();tree=dialog.peak_view.tree
    assert not dialog.flat_view.isChecked() and dialog.preview_stack.currentIndex()==0
    root=tree.topLevelItem(0);sub=root.child(0);assert root.text(0)=='母项目' and root.isExpanded() and not sub.isExpanded()
    assert sub.text(0)=='000207' and sub.text(1)=='40' and sub.text(2)=='4' and sub.text(3)=='2'
    assert all(sub.text(column)=='' for column in range(4,tree.columnCount()))
    sub.setExpanded(True);sub.child(0).setExpanded(True);leaf=sub.child(0).child(0);tree.setCurrentItem(leaf)
    original=len(project.peak_projects[0]['state']['subprojects'][0]['rows'])
    dialog.xlabel.setFocus();QTest.keyClick(dialog.xlabel,QC.Qt.Key_Delete);assert len(project.peak_projects[0]['state']['subprojects'][0]['rows'])==original
    tree.setFocus();QTest.keyClick(tree,QC.Qt.Key_Delete);app.processEvents();assert len(project.peak_projects[0]['state']['subprojects'][0]['rows'])==original-1
    dialog.peak_view.undo();assert len(project.peak_projects[0]['state']['subprojects'][0]['rows'])==original
    dialog.flat_view.setChecked(True);assert dialog.preview_stack.currentIndex()==1 and '拟合文件夹' in [dialog.preview.horizontalHeaderItem(i).text() for i in range(dialog.preview.columnCount())]
    dialog.start_scan(True);assert not dialog.peak_view.isEnabled() and not dialog.data_project_choice.isEnabled() and not dialog.flat_view.isEnabled()
    until=time.monotonic()+10
    while dialog.scanning and time.monotonic()<until:QTest.qWait(20)
    assert not dialog.scanning and dialog.peak_view.isEnabled() and dialog.data_project_choice.isEnabled()
    dialog.worker.wait(3000)
    dialog.close()
