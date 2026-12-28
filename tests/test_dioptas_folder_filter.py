import copy
import time
from pathlib import Path
import pytest
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest
from spectra_workbench.core import Project
from spectra_workbench.dioptas_data import scan_dioptas,discover_fit_folders,folder_matches,normalize_folder_filter,write_summaries
from spectra_workbench.dioptas_module import DioptasDialog

CSV='图片名称,Peak1,FWHM1\n{label},13.3,.2\n'
def source(root,project,folder,label=None,relative='峰位峰宽汇总.csv'):
    path=root/project/folder/relative;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(CSV.format(label=label or folder),encoding='utf-8-sig');return path

@pytest.mark.parametrize('rule,yes,no',[
    ({'mode':'digits'},['001','123'],['B01','001-O','A123','１２３']),
    ({'mode':'b0digit'},['B00','B09','b01'],['B01-O','B010','B10','000207']),
    ({'mode':'ends_digit'},['001','B01','B2-001'],['B01-O','run']),
    ({'mode':'prefix','pattern':'B0'},['B01','b02-O'],['001','B10']),
    ({'mode':'suffix','pattern':'-O'},['B01-O','b02-o'],['B01','O-run']),
    ({'mode':'glob','pattern':'B0[0-9]'},['B01','b09'],['B010','B01-O']),
    ({'mode':'regex','pattern':r'(?:[0-9]+|B0[0-9])'},['001','B02'],['B02-O','A001']),
    ({'mode':'all','exclude':'*-O'},['001','B01'],['B01-O','001-o']),
    ({'mode':'glob','pattern':'B*','case_sensitive':True},['B01'],['b01']),
])
def test_folder_name_rules(rule,yes,no):
    assert all(folder_matches(x,rule)[0] for x in yes)
    assert all(not folder_matches(x,rule)[0] for x in no)

def test_only_second_level_controls_inclusion(tmp_path):
    # Project names themselves must never be filtered.
    for project in ['000207','B01-O']:
        source(tmp_path,project,'B01')
        source(tmp_path,project,'B01-O',relative='B02/峰位峰宽汇总.csv')
        source(tmp_path,project,'123')
        source(tmp_path,project,'B02',relative='unmatched-name/峰位峰宽汇总.csv')
        (tmp_path/project/'峰位峰宽汇总.csv').write_text(CSV.format(label='project-level'),encoding='utf-8')
    rule={'mode':'b0digit','recursive':True}
    plan=discover_fit_folders(tmp_path,folder_filter=rule)
    assert len(plan['folders'])==8
    assert sum(f['included'] for f in plan['folders'])==4
    assert all(not f['files'] for f in plan['folders'] if not f['included'])
    state=scan_dioptas(tmp_path,folder_filter=rule)
    assert [s['name'] for s in state['subprojects']]==['000207','B01-O']
    assert all([r[0] for r in s['rows']]==['B01','B02'] for s in state['subprojects'])
    direct=scan_dioptas(tmp_path,folder_filter={'mode':'b0digit','recursive':False})
    assert all([r[0] for r in s['rows']]==['B01'] for s in direct['subprojects'])

def test_filtered_scan_cannot_reimport_excluded_data_from_old_summary(tmp_path):
    source(tmp_path,'P','B01-O')
    unfiltered=scan_dioptas(tmp_path);write_summaries(unfiltered)
    state=scan_dioptas(tmp_path,previous=unfiltered,folder_filter={'mode':'digits'})
    assert state['subprojects']==[]
    assert any(r['status']=='不复用已有子项目汇总' for r in state['report'])
    excluded=scan_dioptas(tmp_path,folder_filter={'mode':'all','exclude':'*-O'})
    assert not excluded['subprojects']
    default=scan_dioptas(tmp_path)
    assert len(default['subprojects'])==1

def test_rules_history_mapping_and_roundtrip(tmp_path):
    source(tmp_path,'000207','B01');source(tmp_path,'000207','B01-O')
    one=scan_dioptas(tmp_path,folder_filter={'mode':'b0digit'});one['mapping']['000207']=10
    two=scan_dioptas(tmp_path,previous=one,folder_filter={'mode':'suffix','pattern':'-O'})
    assert two['mapping']['000207']==10
    assert two['history'][0]['folder_filter']['mode']=='regex'
    assert two['subprojects'][0]['rows'][0][0]=='B01-O'
    p=Project(dioptas=two);p.save(tmp_path/'saved.spectra')
    assert Project.load(tmp_path/'saved.spectra').dioptas==two
    again=scan_dioptas(tmp_path,previous=two)
    assert again['folder_filter']==two['folder_filter']
    assert again['subprojects'][0]['rows'][0][0]=='B01-O'

def test_invalid_rule_and_cancel_do_not_modify_sources(tmp_path):
    path=source(tmp_path,'P','B01');original=path.read_bytes()
    for rule in [{'mode':'regex','pattern':'['},{'mode':'glob','pattern':''},{'mode':'invalid'}]:
        with pytest.raises(ValueError):scan_dioptas(tmp_path,folder_filter=rule)
    with pytest.raises(InterruptedError):discover_fit_folders(tmp_path,cancelled=lambda:True)
    assert path.read_bytes()==original
    assert list(tmp_path.rglob('*.csv'))==[path]

def wait_scan(d):
    deadline=time.monotonic()+15
    while d.scanning and time.monotonic()<deadline:QTest.qWait(20)
    assert not d.scanning
    d.worker.wait(3000)

def test_ui_preview_scan_pending_rules_and_project_reopen(tmp_path):
    app=QApplication.instance() or QApplication([])
    source(tmp_path,'000207','B01');source(tmp_path,'000207','B01-O');source(tmp_path,'000207','123')
    old=scan_dioptas(tmp_path);old['mapping']['000207']=30
    p=Project(dioptas=copy.deepcopy(old));d=DioptasDialog(p)
    d.folder_mode.setCurrentIndex(d.folder_mode.findData('regex'));d.folder_pattern.setText('B0[0-9]')
    assert d.request_differs()
    with pytest.raises(ValueError,match='重新|扫描'):d.plot_data()
    d.preview_folders();wait_scan(d)
    assert len(d.state['subprojects'][0]['rows'])==3
    assert d.folder_table.rowCount()==3
    assert sum(d.folder_table.item(i,2).text()=='纳入' for i in range(3))==1
    d.scan();wait_scan(d)
    assert not d.request_differs()
    assert len(d.state['subprojects'][0]['rows'])==1
    assert d.state['mapping']['000207']==30
    d.render_plot();assert len(d.plot_data()[0])==1
    d.folder_mode.setCurrentIndex(d.folder_mode.findData('suffix'));d.folder_pattern.setText('-O')
    with pytest.raises(ValueError):d.write_to(tmp_path/'out')
    assert not (tmp_path/'out').exists()
    d.save_to_project();p.save(tmp_path/'project.spectra');d.close()
    reopened=DioptasDialog(Project.load(tmp_path/'project.spectra'))
    assert reopened.folder_mode.currentData()=='suffix'
    assert reopened.state['folder_filter']['mode']=='regex'
    assert reopened.request_differs()
    reopened.close()
