import copy
from pathlib import Path
import pandas as pd
import pytest
from PyQt5.QtWidgets import QApplication, QTableWidgetItem
from spectra_workbench.core import Project
from spectra_workbench.mapping_editor import read_mapping_book, parse_mapping, MappingEditor, has_header
from spectra_workbench.dioptas_module import DioptasDialog
from spectra_workbench.dioptas_data import normalize_folder_filter, scan_dioptas


def test_no_header_preserves_first_row_and_padded_keys(tmp_path):
    path=tmp_path/'mapping.csv';path.write_text('207,40\n215,71\n221,95\n229,120\n244,146\n260,170\n307,227\n340,268\n',encoding='utf-8-sig')
    rows=read_mapping_book(path)['文本表']
    assert not has_header(rows)
    mapping,errors,_=parse_mapping(rows,{'000207','000215'})
    assert not errors and len(mapping)==8
    assert mapping['000207']==40 and mapping['000215']==71 and mapping['340']==268


def test_numeric_first_record_is_never_treated_as_a_header():
    assert not has_header([['X','40'],['Y','71']])
    assert not has_header([['项目','40']])


@pytest.mark.parametrize('encoding,separator',[('gb18030',';'),('utf-16','\t'),('utf-8-sig',',')])
def test_common_text_formats(tmp_path,encoding,separator):
    path=tmp_path/'map.csv';path.write_text(f'项目名称{separator}压力\n000207{separator}40\n',encoding=encoding)
    rows=read_mapping_book(path)['文本表']
    assert has_header(rows) and rows[1]==['000207','40']


def test_invalid_ambiguous_duplicate_and_blank_values():
    mapping,errors,_=parse_mapping([['207','304?'],['215',''],['221','nan']],{'000207'})
    assert len(errors)==2 and mapping=={'215':None}
    assert errors[0][:2]==(0,1) and '304?' in errors[0][2]
    assert parse_mapping([['207','40']],{'0207','000207'})[1]
    assert parse_mapping([['207','40'],['000207','41']],{'000207'})[1]
    assert not parse_mapping([['0207','40']],{'0207','000207'})[1]


def test_excel_sheets_columns_preview_fix_and_cancel(tmp_path):
    app=QApplication.instance() or QApplication([])
    path=tmp_path/'map.xlsx'
    with pd.ExcelWriter(path,engine='openpyxl') as writer:
        pd.DataFrame([['说明','编号','温度'],['示例','000207','304?'],['示例','000215','71']]).to_excel(writer,sheet_name='温度表',header=False,index=False)
        pd.DataFrame([['207',40]]).to_excel(writer,sheet_name='无表头',header=False,index=False)
    editor=MappingEditor({}, {'000207','000215'},path=path)
    editor.header.setChecked(True);editor.key_column.setCurrentIndex(1);editor.value_column.setCurrentIndex(2)
    assert not editor.ok.isEnabled() and '304?' in editor.message.text()
    editor.grid.setItem(0,1,QTableWidgetItem('304'))
    assert editor.ok.isEnabled()
    editor.accept();assert editor.result_mapping=={'000207':304,'000215':71}
    editor=MappingEditor({}, {'000207'},path=path)
    editor.sheet.setCurrentText('无表头')
    assert not editor.header.isChecked()
    editor.accept();assert editor.result_mapping=={'000207':40}
    editor=MappingEditor({'000207':40},{'000207'})
    editor.grid.setItem(0,1,QTableWidgetItem('99'));editor.reject()
    assert editor.result_mapping is None


def test_legacy_xls_numeric_ids():
    rows=read_mapping_book(Path(__file__).parent/'fixtures'/'合成对应表_无表头.xls')['合成对应表']
    mapping,errors,_=parse_mapping(rows,{'000207','000215'})
    assert not errors and mapping['000207']==40 and len(mapping)==8


def test_import_workflow_merges_only_after_confirmation(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    path=tmp_path/'map.csv';path.write_text('207,40\n215,304?\n',encoding='utf-8-sig')
    p=Project(dioptas={'project_names':['000207','000215','other'],'mapping':{'000207':1,'other':99}})
    d=DioptasDialog(p);baseline=copy.deepcopy(p.dioptas)
    from PyQt5.QtWidgets import QFileDialog,QDialog
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *a:(str(path),''))
    def cancel(editor):
        assert not editor.ok.isEnabled()
        return QDialog.Rejected
    monkeypatch.setattr(MappingEditor,'exec_',cancel)
    d.import_mapping();assert p.dioptas==baseline
    def confirm(editor):
        editor.grid.setItem(1,1,QTableWidgetItem('71'));editor.accept()
        return QDialog.Accepted
    monkeypatch.setattr(MappingEditor,'exec_',confirm)
    d.import_mapping()
    assert p.dioptas['mapping']=={'000207':40,'000215':71,'other':99}
    d.close()


def test_paste_delete_and_main_table_auto_updates_and_roundtrip(tmp_path):
    app=QApplication.instance() or QApplication([])
    p=Project(dioptas={'project_names':['000207','000215'],'mapping':{'000207':40,'000215':71}})
    d=DioptasDialog(p)
    assert not d.folder_recursive.isChecked() and not normalize_folder_filter()['recursive']
    d.mapping.setItem(0,1,QTableWidgetItem('42'))
    assert p.dioptas['mapping']['000207']==42
    assert d.changed
    editor=MappingEditor(d.collect_mapping(),d.mapping_names())
    editor.grid.setCurrentCell(0,0);editor.grid.paste_text('207\t43\n215\t72\n221\t95\n')
    editor.accept();d.commit_mapping(editor.result_mapping,'测试编辑')
    assert p.dioptas['mapping']=={'000207':43,'000215':72,'221':95}
    editor=MappingEditor(d.collect_mapping(),d.mapping_names())
    editor.grid.selectRow(2);editor.delete_rows();editor.accept();d.commit_mapping(editor.result_mapping,'测试删除')
    assert '221' not in p.dioptas['mapping']
    d.mapping.setItem(0,1,QTableWidgetItem('304?'))
    assert '304?' in d.mapping_note.text() and p.dioptas['mapping']['000207']==43
    d.mapping.setItem(0,1,QTableWidgetItem('44'))
    d.save_to_project();p.save(tmp_path/'mapped.spectra');d.close()
    reopened=DioptasDialog(Project.load(tmp_path/'mapped.spectra'))
    assert reopened.collect_mapping()=={'000207':44,'000215':72}
    reopened.close()


def test_default_scan_excludes_deep_results_explicit_setting_persists(tmp_path):
    path=tmp_path/'000207'/'B01'/'deeper'/'峰位峰宽汇总.csv';path.parent.mkdir(parents=True)
    path.write_text('图片名称,Peak1,FWHM1\nx,10,.2\n',encoding='utf-8-sig')
    assert not scan_dioptas(tmp_path)['subprojects']
    state=scan_dioptas(tmp_path,folder_filter={'recursive':True})
    app=QApplication.instance() or QApplication([])
    d=DioptasDialog(Project(dioptas=state));assert d.folder_recursive.isChecked();d.close()


def test_old_unpadded_mapping_keys_do_not_override_scanned_project_matching(tmp_path):
    app=QApplication.instance() or QApplication([])
    project=Project(dioptas={'project_names':['000207'],'mapping':{'207':1,'000207':None}})
    dialog=DioptasDialog(project)
    path=tmp_path/'map.csv';path.write_text('207,40\n',encoding='utf-8')
    editor=MappingEditor({},dialog.mapping_names(),path=path);editor.accept()
    assert editor.result_mapping=={'000207':40}
    dialog.close()
