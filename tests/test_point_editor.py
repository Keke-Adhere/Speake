import copy
import numpy as np
from PyQt5 import QtCore as QC, QtWidgets as QW, QtTest
from matplotlib.backend_bases import MouseEvent
from spectra_workbench.core import Project
from test_shared_curve_order import w


def click(w,x,y):
    w.plot.canvas.draw(); p=w.plot.ax.transData.transform((x,y)); w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,*p,button=1))


def test_free_placement_dual_drafts_and_final_confirmation(w):
    w,_=w; w.set_stage('track'); tr=w.create_track('双页草稿'); w.point_mark_button.click()
    y=float(np.mean(w.plot.ax.get_ylim())); click(w,1450,y)
    point=w.draft()['initial'][0]; x=point['x']; assert abs(x-1450)<2
    assert w.point_table.rowCount()==1 and w.draft()['final']
    w.guide_button.click(); assert tr['method']=='guide' and w.point_table.rowCount()==0
    click(w,1100,y); click(w,1250,y+20)
    assert len(w.draft()['initial'])==2 and not w.editor(tr)['drafts']['points']['final']
    w.point_mark_button.click(); assert tr['method']=='points' and w.point_table.rowCount()==1 and w.draft()['initial'][0]['x']==x
    w.final_table.setChecked(True); assert w.draft()['final']
    w.add_draft_row(); assert w.point_table.rowCount()==2 and not w.draft()['final']
    assert w.method_scope.method=='points'
    w.guide_button.click(); assert w.method_scope.method=='guide' and len(w.draft()['initial'])==2


def test_point_table_insert_delete_lock_and_midpoint(w):
    w,_=w; w.set_stage('track'); tr=w.create_track('点表'); w.point_mark_button.click(); a=w.visible[0]
    click(w,900,float(w.transform(a,20))); click(w,1100,float(w.transform(a,30)))
    rows=w.draft_rows(); w.draft()['selected']=rows[1]['id']; x0=rows[0]['x']; x1=rows[1]['x']; y0=w.anchor_y(rows[0]); y1=w.anchor_y(rows[1]); w.add_draft_row(True)
    assert len(rows)==3 and rows[1]['x']==(x0+x1)/2
    assert np.isclose(w.anchor_y(rows[1]),(y0+y1)/2)
    w.lock_draft_point(rows[0]['id']); assert w.all_point_lock.checkState()==QC.Qt.PartiallyChecked
    w.lock_all_points(True); assert w.all_point_lock.checkState()==QC.Qt.Checked
    w.lock_all_points(False); assert w.all_point_lock.checkState()==QC.Qt.Unchecked
    w.draft()['selected']=rows[1]['id']; w.delete_draft_row(); assert len(w.draft_rows())==2
    w.undo(); assert len(w.draft_rows())==3
    w.redo(); assert len(w.draft_rows())==2


def test_locked_point_survives_seek_and_coordinate_edits(w,tmp_path,monkeypatch):
    w,_=w; w.set_stage('track'); tr=w.create_track('逐点保护'); w.point_mark_button.click(); a,b,c=w.visible
    original=[(s.data.x.copy(),s.data.y.copy(),s.data.id) for s in (a,b,c)]
    click(w,994,float(w.transform(a,np.interp(994,a.data.x,a.data.y)))); click(w,1022,float(w.transform(b,np.interp(1022,b.data.x,b.data.y))))
    first=w.draft()['initial'][0]; locked_x=first['x']; w.lock_draft_point(first['id']); w.find_along_guide()
    assert tr['points'][a.id]['x']==locked_x and abs(tr['points'][b.id]['x']-1024)<1
    assert w.draft()['view']=='result' and w.point_table.rowCount()==3 and w.draft()['final']
    w.show_draft_view('initial'); assert not w.draft()['final']
    w.show_draft_view('result'); assert w.draft()['final']
    assert w.point_table.item(2,2).text()==''
    rows=w.draft_rows(); locked_before=copy.deepcopy(rows[0]); w.radius.setValue(30); w.find_along_guide(); assert w.draft_rows()[0]['x']==locked_before['x']
    w.lock_draft_point(w.draft_rows()[0]['id']); w.point_table.item(0,2).setText('999')
    assert tr['points'][a.id]['x']==999
    output=tmp_path/'active.csv'; monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *a,**kw:(str(output),'CSV'))
    w.export_current_track(); text=output.read_text(encoding='utf-8-sig'); assert '999' in text and text.splitlines()[-1].endswith(',')
    for s,(x,y,version) in zip((a,b,c),original):
        np.testing.assert_array_equal(s.data.x,x); np.testing.assert_array_equal(s.data.y,y); assert s.data.id==version


def test_drafts_save_roundtrip_and_snapshot_is_independent(w,tmp_path,monkeypatch):
    w,_=w; w.set_stage('track'); tr=w.create_track('保存'); w.point_mark_button.click(); click(w,1400,float(np.mean(w.plot.ax.get_ylim())))
    monkeypatch.setattr(QW.QInputDialog,'getText',lambda *a,**kw:('独立初始表',True))
    saved=w.save_trace_snapshot(); assert saved['metadata']['initial_coordinates'] and saved['columns']==['峰序号','X','Y']
    old=copy.deepcopy(saved['rows']); w.open_figure(w.figures()[0]['id']); w.activate_track(tr['id']); w.point_mark_button.click(); w.add_draft_row(); assert saved['rows']==old
    w.collect_settings(); file=tmp_path/'drafts.spectra'; w.project.save(file); loaded=Project.load(file)
    assert len(loaded.tracks[0]['editor']['drafts']['points']['initial'])==2
    assert loaded.tracks[0]['editor']['drafts']['guide']['initial']==[]


def test_method_result_documents_keep_their_own_data(w):
    w,_=w; w.set_stage('track'); tr=w.create_track('方法独立'); a,b,c=w.visible
    w.point_mark_button.click(); click(w,997,float(w.transform(a,85))); w.find_along_guide(); first=tr['result_table']; point_x=tr['points'][a.id]['x']
    w.guide_button.click(); click(w,1024,float(w.transform(b,85))); click(w,970,float(w.transform(c,85))); w.find_along_guide(); second=tr['result_table']
    assert first!=second and tr['points'][a.id]['x'] is None
    guide_points=copy.deepcopy(w.editor(tr)['drafts']['guide']['points'])
    w.open_result_table(first)
    assert tr['method']=='points' and tr['points'][a.id]['x']==point_x
    w.result_model.item(0,1).setText('999')
    assert tr['points'][a.id]['x']==999 and w.editor(tr)['drafts']['guide']['points']==guide_points


def test_result_table_can_add_rows_without_losing_existing_point_identity(w):
    w,_=w; w.set_stage('track'); tr=w.create_track('新增结果行'); a,b,c=w.visible
    w.manual_track(a,997); w.manual_track(b,1024)
    before=[n['id'] for n in w.draft_rows()]; w.add_draft_row()
    assert len(w.draft_rows())==4
    assert [n['id'] for n in w.draft_rows()[:3]]==before
    w.draw(); assert len(w.draft_rows())==4
