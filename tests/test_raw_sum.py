import copy
from pathlib import Path
import numpy as np
import pytest
from PyQt5 import QtCore as QC,QtWidgets as QW
from spectra_workbench.core import Project,Spectrum
from spectra_workbench.raw_sum import align_and_sum
from spectra_workbench.raw_sum_dialog import RawSumDialog
from spectra_workbench.shared_data import project_tables
from spectra_workbench.raw_curve_sources import discover_curves,read_curve_frame,curve_xy,CurveColumnsDialog


def test_same_x_sum_and_union_with_zeros_preserve_sources():
    x=np.array([0.,1,2]);a=np.array([1.,2,3]);b=np.array([4.,5,6]);before=(x.copy(),a.copy(),b.copy())
    same=align_and_sum([(x,a),(x,b)]);assert same['same_x'] and same['y'].tolist()==[5,7,9] and same['present'].all()
    union=align_and_sum([(x,a),(x+1,b)]);assert not union['same_x'] and union['x'].tolist()==[0,1,2,3] and union['y'].tolist()==[1,6,8,6]
    assert union['aligned'].tolist()==[[1,2,3,0],[0,4,5,6]] and int((~union['present']).sum())==2
    for original,expected in zip((x,a,b),before):assert np.array_equal(original,expected)
    separate=align_and_sum([(x,a),(x+10,b)]);assert separate['y'].tolist()==[1,2,3,4,5,6]


@pytest.mark.parametrize('curves',[[([0,1,2],[1,2,3])],[([0,1,1],[1,2,3]),([0,1,2],[4,5,6])],[([0,1,2],[1,2,float('nan')]),([0,1,2],[4,5,6])]])
def test_rejects_ambiguous_or_nonfinite_inputs(curves):
    with pytest.raises(ValueError):align_and_sum(curves)


def test_original_current_result_project_and_shared_table_roundtrip(tmp_path):
    app=QW.QApplication.instance() or QW.QApplication([]);project=Project();group=project.add_group('原始测量')
    a=Spectrum.create('A',[0,1,2],[1,2,3],dict(group_id=group['id']));b=Spectrum.create('B',[1,2,3],[4,5,6],dict(group_id=group['id']));project.spectra=[a,b]
    a.add(a.data.x,a.data.y*10,'乘10');dialog=RawSumDialog(project);assert dialog.compute()['y'].tolist()==[1,6,8,6]
    result=dialog.commit_result();assert len(project.spectra)==3 and result.data.y.tolist()==[1,6,8,6] and result.data.params['inputs'][0]['step_id']==a.steps[0].id
    assert any(item['id']=='spectrum:'+result.id for item in project_tables(project))
    project.save(tmp_path/'加和.spectra');reopened=Project.load(tmp_path/'加和.spectra');assert reopened.spectrum(result.id).data.y.tolist()==[1,6,8,6]
    assert len(reopened.spectrum(a.id).steps)==2 and reopened.spectrum(b.id).data.y.tolist()==[4,5,6]
    dialog.mode.setCurrentIndex(dialog.mode.findData('current'));assert dialog.candidate is None and not dialog.commit_button.isEnabled()
    assert dialog.compute()['y'].tolist()==[10,24,35,6];dialog.close()


def test_duplicate_output_and_changed_steps_do_not_partially_commit():
    app=QW.QApplication.instance() or QW.QApplication([]);project=Project();g=project.add_group('输入');project.spectra=[Spectrum.create(str(i),[0,1,2],[i,2,3],dict(group_id=g['id'])) for i in (1,2)]
    dialog=RawSumDialog(project);dialog.compute();dialog.commit_result();before=len(project.spectra)
    with pytest.raises(ValueError,match='同名'):dialog.commit_result()
    assert len(project.spectra)==before
    dialog.mode.setCurrentIndex(1);dialog.compute();sp=project.spectra[0];sp.add(sp.data.x,sp.data.y*2,'乘2')
    with pytest.raises(ValueError,match='变化'):dialog.commit_result()
    assert len(project.spectra)==before;dialog.close()


def test_common_points_overlap_manual_range_rounding_and_uniform_grid():
    curves=[([0,1,2,3,4],[0,1,2,3,4]),([1,2,3,4,5],[2,4,6,8,10])]
    assert align_and_sum(curves,mode='intersection')['y'].tolist()==[3,6,9,12]
    assert align_and_sum(curves,mode='overlap')['x'].tolist()==[1,2,3,4]
    assert align_and_sum(curves,mode='range',bounds=(2,4))['y'].tolist()==[6,9,12]
    near=[([0.,1.,2.,3.],[1,2,3,4]),([.000001,1.000001,2.000001,3.000001],[2,4,6,8])]
    cleaned=align_and_sum(near,mode='intersection',decimals=4);assert cleaned['y'].tolist()==[3,6,9,12]
    with pytest.raises(ValueError,match='重合点'):align_and_sum([([0,.001,.002],[1,2,3]),([0,1,2],[4,5,6])],decimals=2)
    merged=align_and_sum([([0,.001,.002,1,2],[1,2,3,5,6]),([0,1,2],[4,5,6])],decimals=2,duplicate='mean');assert merged['y'][0]==6
    grid=align_and_sum([([0,2,4],[0,2,4]),([1,2,3],[2,4,6])],grid_mode='linear',grid_step=1)
    assert grid['x'].tolist()==[0,1,2,3,4] and grid['y'].tolist()==[0,3,6,9,4]
    with pytest.raises(ValueError,match='公共'):align_and_sum([([0,1,2],[1,2,3]),([10,11,12],[1,2,3])],mode='overlap')


def test_curves_hierarchy_column_pairs_and_offline_snapshot_crop(tmp_path):
    app=QW.QApplication.instance() or QW.QApplication([])
    for sub in ('000207','000215'):
        for fit in ('B2-001','B2-007','B2-009-O'):
            path=tmp_path/sub/fit/'curves'/'0000.csv';path.parent.mkdir(parents=True)
            path.write_text('X,Y,fit_X,fit_Y,Peak1_Y\n0,1,10,2,1\n1,2,11,4,2\n2,3,12,6,3\n3,4,,,\n4,5,,,\n',encoding='utf-8-sig')
    bad=tmp_path/'000207'/'B2-001'/'other'/'bad.csv';bad.parent.mkdir();bad.write_text('X,Y\n0,1\n1,2\n2,3')
    entries=discover_curves(tmp_path,dict(mode='regex',pattern=r'B2-\d+',exclude='*-O'));assert len(entries)==4 and {e['folder'] for e in entries}=={'B2-001','B2-007'}
    frame=read_curve_frame(Path(entries[0]['path']).read_bytes());x,y,skipped=curve_xy(frame,'fit_X','fit_Y');assert x.tolist()==[10,11,12] and skipped==2
    columns=CurveColumnsDialog(frame);assert columns.selection()==dict(x='X',ys=['Y']);columns.close()
    project=Project();dialog=RawSumDialog(project);assert dialog.round_x.isChecked() and dialog.decimals.value()==4;dialog.root_path.setText(str(tmp_path));dialog.scanned(entries,'');dialog.scope_mode.setCurrentIndex(dialog.scope_mode.findData('sub'));dialog.compute();assert len(dialog.candidates)==2
    assert all(r['y'].tolist()==[2,4,6,8,10] for r in dialog.candidates)
    dialog.crop_min.setValue(1);dialog.crop_max.setValue(3);dialog.crop_results();results=dialog.commit_result();assert len(results)==2 and all(len(sp.steps)==2 and sp.data.x.tolist()==[1,2,3] for sp in results)
    assert len(project.sources)==1 and len(project.tables)==2
    project.save(tmp_path/'加和项目.spectra');saved=Project.load(tmp_path/'加和项目.spectra')
    for entry in entries:Path(entry['path']).unlink()
    reopened=RawSumDialog(saved);reopened.compute();assert len(reopened.candidates)==2 and all(r['y'].tolist()==[2,4,6,8,10] for r in reopened.candidates)
    reopened.column_rule={'x':'fit_X','ys':['fit_Y','Peak1_Y']};reopened.compute();assert len(reopened.candidates)==4
    assert {tuple(r['x']) for r in reopened.candidates}=={(10.,11.,12.)}
    reopened.selector.mode.setCurrentIndex(reopened.selector.mode.findData('suffix'));reopened.selector.pattern.setText('001');reopened.compute();reopened.project.save(tmp_path/'筛选.spectra')
    filtered=RawSumDialog(Project.load(tmp_path/'筛选.spectra'));assert filtered.selector.mode.currentData()=='suffix' and filtered.selector.pattern.text()=='001' and len(filtered.selector.selected_ids())==2
    filtered.close();reopened.close();dialog.close()
