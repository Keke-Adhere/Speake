"""Synthetic end-to-end verification of the shipped mapping editor."""
import json
import sys
import traceback
from pathlib import Path
import pandas as pd
from PyQt5 import QtCore as QC, QtWidgets as QW
from .core import Project
from .mapping_editor import MappingEditor
from .dioptas_module import DioptasDialog


def verify_mapping(app,window,runtime):
    folder=runtime/'mapping_verification';folder.mkdir(parents=True,exist_ok=True)
    report={'success':False,'frozen_executable':bool(getattr(sys,'frozen',False))}
    def settle():
        loop=QC.QEventLoop();QC.QTimer.singleShot(400,loop.quit);loop.exec_()
    try:
        # All values here are UI test inputs, not experimental results.
        csv_path=folder/'合成对应表_无表头.csv'
        csv_path.write_text('207,40\n215,71\n221,95\n229,120\n244,146\n260,170\n307,227\n340,268\n',encoding='utf-8-sig')
        names=['000207','000215','000221','000229','000244','000260','000307','000340']
        editor=MappingEditor({},names,window,path=csv_path);editor.show();settle()
        assert not editor.header.isChecked() and editor.grid.rowCount()==8
        editor.grab().save(str(folder/'import_csv.png'));editor.accept()
        assert editor.result_mapping['000207']==40
        project=Project(dioptas={'project_names':names,'mapping':{},'subprojects':[
            dict(name=name,columns=['图片名称','Peak1','FWHM1','Intensity1'],rows=[['合成示例.tif',13+i*.1,.2,80]])
            for i,name in enumerate(names)]})
        dialog=DioptasDialog(project,window);dialog.show();settle()
        assert not dialog.folder_recursive.isChecked()
        dialog.commit_mapping(editor.result_mapping,'合成对应表导入测试')
        dialog.only_valid.setChecked(False)
        dialog.mapping.setItem(0,1,QW.QTableWidgetItem('41'))
        assert project.dioptas['mapping']['000207']==41
        dialog.grab().save(str(folder/'dioptas_mapping.png'))
        edit=MappingEditor(dialog.collect_mapping(),names,dialog);edit.show();settle()
        edit.grid.setCurrentCell(0,0);edit.grid.paste_text('207\t42\n215\t72')
        edit.grab().save(str(folder/'edit_mapping.png'));edit.accept()
        dialog.commit_mapping(edit.result_mapping,'合成对应表编辑测试')
        xlsx=folder/'合成对应表_待修正.xlsx'
        with pd.ExcelWriter(xlsx,engine='openpyxl') as writer:
            pd.DataFrame([['项目名称','温度'],['207','304?'],['215','71']]).to_excel(writer,sheet_name='条件表',header=False,index=False)
            pd.DataFrame([['207',40]]).to_excel(writer,sheet_name='无表头',header=False,index=False)
        imported=MappingEditor({},names,dialog,path=xlsx);imported.show();settle()
        assert imported.header.isChecked() and not imported.ok.isEnabled()
        assert '304?' in imported.message.text()
        imported.grab().save(str(folder/'invalid_cell.png'))
        imported.grid.setItem(0,1,QW.QTableWidgetItem('304'));imported.accept()
        assert imported.result_mapping['000207']==304
        fixture=runtime.parent/'tests'/'fixtures'/'合成对应表_无表头.xls'
        legacy=MappingEditor({},names,dialog,path=fixture)
        legacy.accept();assert legacy.result_mapping['000207']==40
        dialog.save_to_project();project.save(folder/'mapping_roundtrip.spectra')
        assert Project.load(folder/'mapping_roundtrip.spectra').dioptas['mapping']['000207']==42
        dialog.sync_state();dialog.persist_state();dialog.capture_saved_state();dialog.close()
        report.update(success=True,default_recursive_off=True,csv_first_row_retained=True,
                      xlsx_sheet_preview=True,xls_import=True,invalid_cell_corrected=True,
                      paste_and_edit=True,automatic_preview_update=True,project_roundtrip=True)
    except Exception:
        report['error']=traceback.format_exc()
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    window.dirty=False;window.close();app.exit(0 if report['success'] else 1)
