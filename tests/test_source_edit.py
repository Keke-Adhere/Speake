import copy
import numpy as np
import pandas as pd
import pytest
from types import SimpleNamespace
from spectra_workbench.core import Project
from spectra_workbench.speake_import import import_mapped
from spectra_workbench.speake_data import append_operation
from spectra_workbench import source_edit,sheet_links as links
from spectra_workbench.batch_import import BatchImportDialog


def project_with_table(tmp_path):
    path=tmp_path/'source.csv';path.write_text('X,Y\n1,2\n2,4\n3,6\n4,8\n',encoding='utf-8');frame=pd.read_csv(path);specs,table,key=import_mapped(path,frame,[(0,1)]);p=Project(spectra=specs,tables=[table]);group=p.add_group('A');specs[0].metadata['group_id']=group['id'];links.ensure_sheet(p,group);return p,table,specs[0]


def test_source_y_replays_cleaning_and_keeps_original(tmp_path):
    p,table,sp=project_with_table(tmp_path);raw=sp.steps[0].y.copy();append_operation(sp,dict(kind='formula',expression='Y*2'),'scale')
    source_edit.edit_cells(p,table,1,1,[['10']]);assert sp.data.y[1]==20;np.testing.assert_array_equal(sp.steps[0].y,raw);assert table['import_snapshot']['rows'][1][1]==4


def test_removed_source_column_freezes_existing_curve(tmp_path):
    p,table,sp=project_with_table(tmp_path);before=sp.data.y.copy();source_edit.remove_columns(p,table,[1]);assert sp.metadata['source_detached'];np.testing.assert_array_equal(sp.data.y,before)
    assert not p.groups[0]['worksheet']['columns'][1]['source'];assert len(table['columns'])==1


def test_unlinked_summary_does_not_follow_source_edits(tmp_path):
    p,table,sp=project_with_table(tmp_path);group=p.groups[0];col=group['worksheet']['columns'][1];links.unlink(p,group,[col['id']]);before=links.values(p,col).copy();source_edit.edit_cells(p,table,1,1,[[42]])
    assert sp.data.y[1]==42;np.testing.assert_array_equal(links.values(p,col),before)


def test_grid_change_rejected_after_index_based_cleaning(tmp_path):
    p,table,sp=project_with_table(tmp_path);append_operation(sp,dict(kind='mask',id='m',ranges=[[1,1]],active=True),'mask')
    with pytest.raises(ValueError,match='X 网格'):source_edit.edit_cells(p,table,2,0,[[3.5]])
    assert np.isnan(sp.data.y[1]) and sp.data.x[2]==3


def test_shared_x_ignores_other_file_x_and_pads_new_rows(tmp_path):
    paths=[]
    for i,x in enumerate(([1,2,3,4],[99,99,99,99])):
        path=tmp_path/f'{i}.csv';pd.DataFrame({'X':x,'Y':[10+i,20+i,30+i,40+i]}).to_csv(path,index=False);paths.append(path)
    d=BatchImportDialog(paths);prepared=d.prepare();d.close();p=Project(spectra=[s for row in prepared for s in row[1]],tables=[row[2] for row in prepared]);table=p.tables[0]
    source_edit.insert_row(p,table,2);source_edit.edit_cells(p,table,2,0,[[2.5,7]])
    first,second=p.spectra;np.testing.assert_array_equal(second.data.x,[1,2,2.5,3,4]);assert np.isnan(second.data.y[2]) and second.data.y[3]==31;assert first.data.y[2]==7
    source_edit.edit_cells(p,table,5,0,[[5,8]]);assert len(second.data.x)==6 and np.isnan(second.data.y[-1]);assert p.tables[1]['import_snapshot']['rows'][0][0]==99


def test_shared_x_rejects_unpaired_file_lengths(tmp_path):
    paths=[]
    for i,n in enumerate((4,5)):
        path=tmp_path/f'{i}.csv';pd.DataFrame({'X':np.arange(n),'Y':np.ones(n)}).to_csv(path,index=False);paths.append(path)
    d=BatchImportDialog(paths)
    try:
        with pytest.raises(ValueError,match='行数'):d.prepare()
        d.mode.setCurrentIndex(1);assert len(d.prepare())==2
    finally:d.close()


def test_import_cells_centered_and_center_checkbox_is_operable(tmp_path):
    from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
    path=tmp_path/'plain.csv';path.write_text('1,2,3\n2,4,6\n3,6,9\n',encoding='utf-8');d=BatchImportDialog([path]);d.show();QW.QApplication.processEvents()
    try:
        assert [d.preview.horizontalHeaderItem(i).text() for i in range(3)]==['X','Y1','Y2']
        assert d.preview.item(0,0).textAlignment()==QC.Qt.AlignCenter
        assert d.matrix.verticalHeader().defaultAlignment()==QC.Qt.AlignCenter
        index=d.matrix.model().index(0,2);rect=d.matrix.visualRect(index)
        assert d.matrix.itemDelegate().check_rect(rect).center()==rect.center()
        QtTest.QTest.mouseClick(d.matrix.viewport(),QC.Qt.LeftButton,pos=rect.center());assert not d.files[0]['checks'][0]
        QtTest.QTest.mouseClick(d.matrix.viewport(),QC.Qt.LeftButton,pos=rect.center());assert d.files[0]['checks'][0]
    finally:d.close()


def test_import_x_header_checkbox_is_a_validated_choice(tmp_path):
    path=tmp_path/'simple.csv';path.write_text('1,2\n2,4\n3,6\n',encoding='utf-8');d=BatchImportDialog([path])
    try:
        d.check_column(1);assert not d.use_x
        with pytest.raises(ValueError,match='X 列'):d.prepare()
        d.check_column(1);assert d.use_x and len(d.prepare())==1
    finally:d.close()


def test_import_preview_preserves_actual_titles(tmp_path):
    path=tmp_path/'named.csv';path.write_text('角度,强度,拟合\n1,2,3\n2,4,6\n3,6,9\n',encoding='utf-8');d=BatchImportDialog([path])
    try:assert [d.preview.horizontalHeaderItem(i).text() for i in range(3)]==['角度','强度','拟合']
    finally:d.close()


def test_source_range_expansion_retains_cross_file_shared_x(tmp_path):
    paths=[]
    for i in range(2):
        path=tmp_path/f'{i}.csv';pd.DataFrame({'X':np.arange(4.)+i*10,'Y':np.arange(4.)+1,'Y2':np.arange(4.)+3}).to_csv(path,index=False);paths.append(path)
    d=BatchImportDialog(paths);d.check_column(3);prepared=d.prepare();d.close();p=Project(spectra=[s for row in prepared for s in row[1]],tables=[row[2] for row in prepared]);group=p.add_group('G')
    for sp in p.spectra:sp.metadata['group_id']=group['id']
    sheet=links.ensure_sheet(p,group);table=p.tables[1];block=next(b for b in sheet['blocks'] if b['table']==table['id']);source_edit.insert_column(p,table,0)
    created=links.expand(p,group,block['id'],2,3);assert len(created)==1;np.testing.assert_array_equal(p.spectrum(created[0]).data.x,np.arange(4.))
