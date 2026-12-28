"""Exercise real imported-table editing, batch mapping and curve ownership."""
import json,hashlib,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
from .core import Project
from .batch_import import BatchImportDialog


def exercise(w,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);checks=[];app=QW.QApplication.instance()
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(4):app.processEvents()
    def capture(name):pump();w.grab().save(str(folder/(name+'.png')))
    paths=[];x=np.linspace(1,9,81)
    for i in range(5):
        path=folder/f'{i+1}_sample.csv';y=5+20*np.exp(-((x-4-i*.1)/.5)**2);np.savetxt(path,np.c_[x+i*.01,y,y*.5],delimiter=',',header='X,Y,Peak',comments='');paths.append(path)
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    d=BatchImportDialog(paths,w);d.show();pump();check(d.matrix.rowCount()==5 and d.matrix.columnCount()==4,'one batch matrix lists five files and all columns')
    check(d.matrix.item(0,1).checkState()==QC.Qt.Checked and d.matrix.item(1,1).checkState()==QC.Qt.Unchecked,'shared X fixed to current first file')
    check(not d.matrix.item(0,1).flags()&QC.Qt.ItemIsUserCheckable,'shared X cannot accidentally be changed')
    check(d.preview.item(0,0).textAlignment()==QC.Qt.AlignCenter,'import preview numbers centered');rect=d.matrix.visualRect(d.matrix.model().index(0,2));QtTest.QTest.mouseClick(d.matrix.viewport(),QC.Qt.LeftButton,pos=rect.center());check(not d.files[0]['checks'][0],'centered matrix checkbox accepts center click');QtTest.QTest.mouseClick(d.matrix.viewport(),QC.Qt.LeftButton,pos=rect.center());d.check_column(1);check(not d.use_x,'X header checkbox toggles');d.check_column(1)
    d.matrix.setCurrentCell(3,0);pump();check(d.preview.toolTip()==paths[3].name,'file selection updates preview')
    d.matrix.clearSelection();d.matrix.selectRow(3);d.move_rows(-1);check(d.files[2]['path']==paths[3],'file move preserves selected order')
    d.matrix.clearSelection();d.matrix.selectRow(2);d.move_rows(-1);d.matrix.clearSelection();d.matrix.selectRow(1);d.move_rows(-1);check(d.files[0]['path']==paths[3],'reordering changes the first X source')
    d.check_column(3);check(not any(entry['checks'][1] for entry in d.files),'Y header toggles entire column')
    prepared=d.prepare();check(len(prepared)==5 and sum(len(p[1]) for p in prepared)==5,'only checked Y columns import')
    reference=prepared[0][1][0].data.x.copy();check(all(np.array_equal(sp.data.x,reference) for _,specs,_,_ in prepared for sp in specs),'shared X comes from reordered first file')
    d.mode.setCurrentIndex(1);independent=d.prepare();check(not np.array_equal(independent[0][1][0].data.x,independent[1][1][0].data.x),'independent XY preserves each file X');d.mode.setCurrentIndex(0);capture_import=folder/'01_import_matrix.png';d.grab().save(str(capture_import));d.close()
    w.timer.stop();w.show();w.resize(1500,960);group=w.install_batch(prepared,'批量测试');figure=w.figures()[0];inputs=list(figure['inputs']);w.open_figure(figure['id']);pump()
    figure_leaf=next(i for i in w.tree_entries() if i.data(0,QC.Qt.UserRole)==('figure',figure['id']));check(figure_leaf.childCount()==0,'left figure is a leaf without duplicated checks')
    root=w.participants.topLevelItem(0);check(root.childCount()==5 and root.text(0)==figure['name'],'right figure tree owns five curve controls')
    colors={s.id:w.curve_color(s) for s in w.workspace_spectra()};offsets=dict(w.offsets);root.child(0).setCheckState(0,QC.Qt.Unchecked);pump()
    check(len(w.visible)==4 and inputs[0] not in w._data_artists,'hidden curve is not drawn or selectable');check(all(w._data_artists[s.id].get_color()==colors[s.id] and w.offsets[s.id]==offsets[s.id] for s in w.visible),'hide preserves remaining curve colors and offsets')
    root=w.participants.topLevelItem(0);root.child(0).setCheckState(0,QC.Qt.Checked);pump();check(w.offsets[inputs[0]]==offsets[inputs[0]],'show restores original slot')
    w.participants.clearSelection();root.child(1).setSelected(True);root.child(2).setSelected(True);w.move_curves(-1);check(figure['inputs'][:3]==[inputs[1],inputs[2],inputs[0]],'multi-selected curves move as an ordered block');check(all(w.curve_color(s)==colors[s.id] for s in w.workspace_spectra()),'reorder keeps curve colors by identity');w.undo();check(figure['inputs']==inputs,'curve reorder undo restores order')
    check(not w.single_controls.isVisible(),'stacked view hides single-spectrum navigation');w.presentation.setCurrentIndex(w.presentation.findData('single'));pump();check(w.single_controls.isVisible(),'single view shows spectrum navigation');w.step_spectrum(1);check(len(w.visible)==1,'single navigation retains a visible curve');w.presentation.setCurrentIndex(w.presentation.findData('stack'));pump();w.spacing_mode.setCurrentIndex(0);check(not w.offset.isEnabled(),'free stacking disables distance input');w.spacing_mode.setCurrentIndex(1);check(w.offset.isEnabled(),'fixed stacking enables distance input');check(not w.scope.isVisible() and not w.version_choice.isVisible(),'raw preview hides processing scope and version chooser');capture('02_curve_controls')
    w.sheet_source_sid=None;w.show_sheet();w.sheet.horizontalHeader().select_columns(2,2);old=[c['id'] for c in w.sheet_model.records];w.add_sheet_column();check(w.sheet_model.records[3]['id']==old[2] and w.sheet_model.records[2].get('sid') is None,'new summary column inserts left of selection');check(figure['inputs']==inputs,'summary insertion preserves figure references');w.delete_sheet_columns([2]);check([c['id'] for c in w.sheet_model.records]==old,'new column deletion restores summary');w.sheet.clearSelection();w.sheet.setCurrentIndex(QC.QModelIndex());w.add_sheet_column();check(w.sheet_model.records[-1].get('sid') is None,'without selection new column appends');w.delete_sheet_columns([len(w.sheet_model.records)-1])
    sp=w.project.spectrum(inputs[0]);w.sheet_source_sid=sp.id;w.update_sheet();m=w.sheet_model;table=m.source_table;before=sp.data.y.copy();raw=sp.steps[0].y.copy();check(m.flags(m.index(4,1))&QC.Qt.ItemIsEditable,'imported project table editable')
    check(m.setData(m.index(14,1),'123'),'edit imported Y succeeds');check(sp.data.y[10]==123 and sp.steps[0].y[10]==raw[10],'linked Y updates while original step stays intact');check(table['import_snapshot']['rows'][10][1]!=123,'import snapshot remains unchanged');w.undo();check(np.array_equal(sp.data.y,before,equal_nan=True),'source edit undo restores values');w.redo();check(sp.data.y[10]==123,'source edit redo')
    w.undo();old_ids=list(table['column_ids']);old_y_index=sp.metadata['y_index'];w.sheet.horizontalHeader().select_columns(1,1);w.add_sheet_column();check(table['column_ids'][2]==old_ids[1] and sp.metadata['y_index']==old_y_index+1,'source insertion shifts references with stable column identity');check(np.array_equal(sp.data.y,before),'source blank insertion leaves scientific values unchanged');w.delete_sheet_columns([1]);check(sp.metadata['y_index']==old_y_index,'source blank deletion restores indices')
    w.sheet.setCurrentIndex(m.index(4+len(table['rows']),0));QW.QApplication.clipboard().setText('10\t7\t3\n11\t8\t4');w.paste_sheet();check(len(table['rows'])==83 and len(sp.data.x)==83,'paste appends rows and updates linked data');check(sp.data.x[-1]==11 and sp.data.y[-1]==8,'pasted XY stays paired');w.undo();check(len(sp.data.x)==81,'paste undo restores original grid')
    check(all(hashlib.sha256(p.read_bytes()).hexdigest()==hashes[p] for p in paths),'external source files unchanged');check('QHeaderView {background:#3c3c3c;}' in w.sheet.styleSheet(),'unused worksheet area uses surrounding dark background');w.sheet.scrollToTop();capture('03_editable_source')
    w.path=folder/'workflow.spectra';check(w.save(),'save complete edited project');loaded=Project.load(w.path);check(len(loaded.sources)==5 and loaded.tables[0]['import_snapshot'],'project contains original sources and editable-table snapshots');check(loaded.settings['speake']['figures'][0]['inputs']==inputs,'project preserves curve ordering and identities')
    w.project=loaded;w.reset_workspace();w.redo();check(len(w.project.spectrum(inputs[0]).data.x)==83,'source edit redo survives project reopen');w.undo();check(len(w.project.spectrum(inputs[0]).data.x)==81,'source edit undo survives project reopen')
    return dict(status='passed',count=len(checks),checks=checks,synthetic_data=True)


def verify_workflow(app,w,runtime):
    folder=Path(runtime)/'导入与表格验证';folder.mkdir(parents=True,exist_ok=True)
    try:report=exercise(w,folder);code=0
    except Exception:report=dict(status='failed',traceback=traceback.format_exc());code=1
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');w.dirty=False;w.close();app.exit(code)
