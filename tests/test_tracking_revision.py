import copy,io
import numpy as np
import pytest
from PyQt5 import QtCore as QC,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from spectra_workbench.core import Project,Spectrum
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.tracking_data import (prepare_track,add_anchor,record_point,
                                             rewind_point,result_rows)


def test_sparse_sequence_identity_and_stale_values(tmp_path):
    p=Project();group=p.add_group('test');x=np.arange(5.);spectra=[Spectrum.create(name,x,x+i,metadata={'group_id':group['id']}) for i,name in enumerate(['a','b','c'])];p.spectra=spectra
    a,b,c=spectra;tr=prepare_track(dict(id='t',name='轨迹',order=[a.id,b.id,c.id],points={a.id:dict(x=1.2,status='已确认',step_id=a.data.id),c.id:dict(x=2.7,status='人工确认',step_id=c.data.id)}));p.tracks=[tr]
    rows,ids=result_rows(p,tr,[c.id,b.id,a.id]);assert rows==[['c',2.7],['b',None],['a',1.2]] and ids==[c.id,b.id,a.id]
    assert all('x' not in a for a in tr['anchors'])
    file=tmp_path/'sparse.spectra';p.save(file);loaded=Project.load(file);assert result_rows(loaded,loaded.tracks[0],[c.id,b.id,a.id])[0]==rows
    a.add(x,x,'changed');assert result_rows(p,tr)[0][0]==['a',None]


def test_guide_backtrack_and_point_order_are_distinct():
    tr=prepare_track(dict(order=['a','b','c'],points={}))
    add_anchor(tr,'a',10);add_anchor(tr,'c',30);assert tr['guides']=={'a':10,'b':20,'c':30} and tr['points']=={}
    assert rewind_point(tr,guide=True)=='c' and tr['guides']=={'a':10}
    assert rewind_point(tr,guide=True)=='a' and tr['guides']=={} and tr['anchors']==[]
    assert rewind_point(tr,guide=True) is None
    tr['points']={'a':{'x':12},'c':{'x':32}};record_point(tr,'a');record_point(tr,'c')
    assert rewind_point(tr)=='c' and 'a' in tr['points'];tr['locked']=True
    assert rewind_point(tr) is None and tr['points']['a']['x']==12


@pytest.fixture
def w(tmp_path):
    window=SpeakeWorkbench();window.timer.stop();window.error=lambda e:(_ for _ in ()).throw(RuntimeError(str(e)))
    x=np.linspace(500,1600,1101);ys=[5+80*np.exp(-.5*((x-center)/12)**2) for center in (997,1024,970)]
    path=tmp_path/'three.csv';np.savetxt(path,np.column_stack([x]+ys),delimiter=',',header='X,A,B,C',comments='')
    window.import_paths([path],[(0,1),(0,2),(0,3)],'synthetic');window.open_figure(window.figures()[0]['id']);window.scope.setCurrentIndex(1);window.set_stage('track');window.show();window.resize(1440,960)
    for _ in range(3):QW.QApplication.processEvents()
    window.plot.canvas.draw()
    yield window
    window.dirty=False;window.close();window.deleteLater();QW.QApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete)


def click(w,sp,x):
    w.plot.canvas.draw();px,py=w.plot.ax.transData.transform((x,float(w.transform(sp,np.interp(x,sp.data.x,sp.data.y)))))
    w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1))


def test_backtrack_to_empty_and_restart(w):
    tr=w.create_track('轨迹 1');a,b,c=w.display_spectra();assert w.mode=='guide' and w.tracking_enabled() and tr['connect']
    click(w,a,997);click(w,c,970);assert len(tr['anchors'])==2 and len(tr['guides'])==3 and not tr['points']
    QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Delete);assert len(tr['anchors'])==1 and tr['guides']=={a.id:pytest.approx(997,abs=2)}
    w.undo();assert tr['anchors']==[] and tr['guides']=={} and tr['points']=={} and w.mode=='guide' and w.tracking_enabled()
    assert not any(line.get_gid() in ('track-line:'+tr['id'],'track-guide:'+tr['id']) for line in w.plot.ax.lines)
    w.undo();assert len(w.project.tracks)==1
    click(w,b,1024);assert len(tr['anchors'])==1
    w.redo();assert len(tr['anchors'])==1  # new click invalidates old redo
    QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Escape);assert w.mode=='idle' and not w.tracking_enabled()
    before=copy.deepcopy(tr);click(w,c,970);assert tr==before
    w.operative_actions['browse'].trigger();assert w.mode=='browse';w.operative_actions['browse'].trigger();assert w.mode=='idle'
    w.activate_track(tr['id']);w.set_mode('guide');click(w,a,995);click(w,c,968);guides=copy.deepcopy(tr['guides']);w.find_along_guide();assert tr['guides']==guides and any(p.get('x') is not None for p in tr['points'].values())


def test_saved_sequence_keeps_missing_rows_and_reorder(w,tmp_path):
    tr=w.create_track('轨迹 1');a,b,c=w.display_spectra();w.activate_track(tr['id']);w.snap.setChecked(False);w.manual_track(a,997);w.manual_track(c,970)
    w.set_stage('raw');root=w.participants.topLevelItem(0);root.child(2).setSelected(True);root.child(0).setSelected(False);root.child(1).setSelected(False);old=copy.deepcopy(tr['points']);w.move_curves(-1);w.set_stage('track')
    assert tr['points']==old
    w.toggle_track_lock(tr['id']);assert tr['locked'];table=next(t for t in w.project.tables if t['id']==tr['result_table'])
    assert table['columns']==['谱线名称','拉曼位移'];assert [r[0] for r in table['rows']]==[a.name,c.name,b.name]
    assert table['rows']==[[a.name,997.],[c.name,970.],[b.name,None]]
    before=copy.deepcopy(tr);click(w,b,1024);QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Delete);assert tr==before
    w.save_result_table('track');w.collect_settings();file=tmp_path/'complete.spectra';w.project.save(file);p=Project.load(file)
    assert next(t for t in p.tables if t['id']==table['id'])['rows']==table['rows'];assert p.tracks[0]['locked']
    import pandas as pd
    output=io.StringIO();pd.DataFrame(table['rows'],columns=table['columns']).to_csv(output,index=False,na_rep='');assert output.getvalue().splitlines()[-1]==b.name+','


def test_new_track_locks_previous_and_only_current_is_editable(w):
    first=w.create_track('轨迹 1');a,b,c=w.display_spectra();w.activate_track(first['id']);w.manual_track(a,997)
    second=w.new_track();assert first['locked'] and second['name']=='轨迹 2' and not second['locked'] and w.mode=='guide'
    assert first.get('result_table') and w.current_track() is second
    w.toggle_track_lock(first['id']);assert not first['locked'];w.activate_track(second['id']);click(w,c,970)
    assert c.id in second['points'] and first['points'][a.id]['x']==997
    assert w.track_rows.columnCount()==3 and w.track_rows.itemWidget(w.track_rows.topLevelItem(0),0).iconSize()==QC.QSize(17,17)
    w.toggle_track_lock(second['id']);assert not w.tracking_enabled() and w.mode=='idle'


@pytest.mark.parametrize('pixel_ratio',[1.,1.25,1.5])
def test_vector_page_zoom_preserves_export_and_mouse_mapping(w,monkeypatch,pixel_ratio):
    w.plot.canvas._set_device_pixel_ratio(pixel_ratio)
    tr=w.create_track('轨迹 1');a,b,c=w.display_spectra();click(w,a,997);click(w,c,970)
    w.plot.canvas.draw();before=io.BytesIO();w.plot.figure.savefig(before,format='png',dpi=80);limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());size=w.plot.figure.get_size_inches().copy()
    figure=w.plot.figure;savefig=type(figure).savefig
    def detached_export(target,*args,**kwargs):
        assert target is not figure or kwargs.get('format')!='svg','SVG export must not touch the live Qt canvas'
        result=savefig(target,*args,**kwargs)
        if kwargs.get('format')=='svg':
            for native,vector in zip(figure.axes,target.axes):
                np.testing.assert_allclose(vector.get_position().bounds,native.get_position().bounds,atol=1e-12)
        return result
    monkeypatch.setattr(type(figure),'savefig',detached_export)
    w.page_view.set_zoom(4);QW.QApplication.processEvents();assert w.page_view.vector_item.isVisible() and w.page_view.vector_item.renderer.isValid()
    for _ in range(4):QW.QApplication.processEvents()
    count=w.page_view.vector_render_count
    for _ in range(12):QW.QApplication.processEvents()
    assert w.page_view.vector_render_count==count
    assert (w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits;np.testing.assert_allclose(w.plot.figure.get_size_inches(),size)
    after=io.BytesIO();w.plot.figure.savefig(after,format='png',dpi=80);assert before.getvalue()==after.getvalue()
    w.activate_track(tr['id']);w.plot.canvas.draw();px,py=w.plot.ax.transData.transform((1024.,float(w.transform(b,np.interp(1024,b.data.x,b.data.y)))))
    ratio=w.plot.canvas.device_pixel_ratio;local=QC.QPoint(round(px/ratio),round(w.plot.canvas.height()-py/ratio));origin=w.plot.canvas.mapTo(w.aspect_host,local);scene=w.page_view.proxy.mapToScene(QC.QPointF(origin));w.page_view.centerOn(scene);QW.QApplication.processEvents();point=w.page_view.mapFromScene(scene)
    QtTest.QTest.mouseClick(w.page_view.viewport(),QC.Qt.LeftButton,pos=point);assert b.id in tr['points'] and abs(tr['points'][b.id]['x']-1024)<2
    w.page_view.reset();assert not w.page_view.vector_item.isVisible()


def test_left_only_fold_and_missing_results(w):
    sizes=w.splitter.sizes();w.fold_left(True);QW.QApplication.processEvents();assert w.left_panel_stack.currentIndex()==1 and w.splitter.sizes()[0]<=30
    assert w.splitter.widget(1).isVisible() and w.right_stack.isVisible();w.set_stage('clean');assert w.left_panel_stack.currentIndex()==1
    w.fold_left(False);QW.QApplication.processEvents();assert w.splitter.sizes()[0]>=165
    w.set_stage('track');tr=w.create_track('empty');rows,_=result_rows(w.project,tr);assert len(rows)==3 and all(r[1] is None for r in rows)
    w.track_point_size.setValue(5);w.fold_left(True);w.collect_settings();saved=copy.deepcopy(w.project)
    w.track_point_size.setValue(3);w.fold_left(False);w.project=saved;w.reset_workspace()
    assert w.track_point_size.value()==5 and w.left_panel_stack.currentIndex()==1


def test_actual_trajectory_row_click_switches_edit_target(w):
    first=w.create_track('轨迹 1');second=w.new_track();w.activate_track(first['id'])
    w.page_view.set_zoom(4);QW.QApplication.processEvents()
    item=w.track_rows.topLevelItem(1)
    assert item.data(1,QC.Qt.UserRole)==second['id'] and not w.track_rows.signalsBlocked()
    spy=QtTest.QSignalSpy(w.track_rows.itemClicked)
    pos=w.track_rows.visualItemRect(item).center();pos.setX(65)
    QtTest.QTest.mouseClick(w.track_rows.viewport(),QC.Qt.LeftButton,pos=pos)
    assert len(spy)==1 and w.current_track() is second and w.mode=='track' and w.tracking_enabled()
