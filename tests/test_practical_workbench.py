import copy,io
import numpy as np
import pytest
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.core import Project,fit_peaks
from spectra_workbench.speake_data import ensure_workspace


@pytest.fixture
def w(tmp_path):
    window=SpeakeWorkbench();window.timer.stop();window.error=lambda e:(_ for _ in ()).throw(RuntimeError(str(e)))
    path=tmp_path/'shared.csv';x=np.linspace(1,9,161);y=4+30*np.exp(-4*np.log(2)*((x-4.2)/.7)**2)
    np.savetxt(path,np.c_[x,y,y*1.6],delimiter=',',header='X,Y1,Y2',comments='')
    window.import_paths([path],[(0,1),(0,2)],'共享组');window.open_figure(window.figures()[0]['id']);window.scope.setCurrentIndex(1)
    window.show();window.resize(1280,900);QW.QApplication.processEvents();window.plot.canvas.draw()
    yield window
    window.dirty=False;window.close();window.deleteLater();QW.QApplication.sendPostedEvents(None,QC.QEvent.DeferredDelete)


def click(w,sp,index):
    px,py=w.plot.ax.transData.transform((sp.data.x[index],float(w.transform(sp,sp.data.y[index]))))
    event=MouseEvent('button_press_event',w.plot.canvas,px,py,button=1);w.canvas_click(event)


def test_participants_tracking_header_and_modes(w):
    w.display_settings.mode='auto';w.display_settings.apply()
    assert w.display_settings.factor==1. and QW.QApplication.font().pointSize()==11
    w.show_sheet();assert w.data_toolbar.isVisible()
    assert any(a.text()=='筛选' for a in w.data_toolbar.actions())
    w.open_figure(w.figures()[0]['id']);assert not w.data_toolbar.isVisible()
    assert all(a.text()!='筛选' for a in w.plot.toolbar.actions())
    w.set_stage('fit');assert w.phase_layouts['fit'].itemAt(0).widget() is w.participants_box
    root=w.participants.topLevelItem(0);assert root.childCount()==2
    root.child(1).setCheckState(0,QC.Qt.Unchecked)
    assert len(w.checked_ids())==1 and len(w.fit_targets())==1
    assert all(i.data(0,QC.Qt.UserRole)[0]!='figure_input' for i in w.tree_entries())
    root.child(1).setCheckState(0,QC.Qt.Checked)
    w.set_stage('track');assert not w.data_toolbar.isVisible();assert not w.presentation.isVisible();assert w.spacing_mode.count()==2
    assert w.phase_layouts['track'].itemAt(0).widget() is w.participants_box
    assert w.connect_tracks.parentWidget() is w.track_header and w.add_track_button.isVisible()
    QW.QApplication.processEvents()
    assert w.add_track_button.mapTo(w.right_stack,QC.QPoint()).x()+w.add_track_button.width()<w.right_stack.width()
    track=w.create_track('轨迹 1');assert not track['locked'] and len(track['order'])==2
    w.toggle_track_lock(track['id']);assert track['locked'];w.toggle_track_lock(track['id']);assert not track['locked']
    from spectra_workbench.speake_widgets import icon
    assert icon('lock').pixmap(32,32).toImage()!=icon('unlock').pixmap(32,32).toImage()
    w.set_stage('plot');assert w.presentation.isVisible()


def test_fitting_uses_selected_curve_and_real_intensity(w):
    w.set_stage('fit');first,second=w.workspace_spectra();w.select_spectrum(first.id);w.refresh_participants()
    w.current_view()['free_offsets']={first.id:10000,second.id:20000};w.draw();w.plot.canvas.draw()
    w.set_mode('peak');w.plot.ax.set_ylim(9000,21000);w.plot.canvas.draw();x=4.2;px,py=w.plot.ax.transData.transform((x,float(w.transform(second,np.interp(x,second.data.x,second.data.y)))))
    w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,px,py,button=1))
    peaks=w.initial_peaks(first);assert len(peaks)==1;assert not w.initial_peaks(second)
    assert abs(peaks[0]['center']-x)<.05 and 25<peaks[0]['height']<35
    w.norm_view.setChecked(True);w.draw();expected=w.make_peak(first,x)['height'];assert expected==peaks[0]['height']
    result=fit_peaks(first.data.x,first.data.y,peaks,'Gaussian',0,2.5,6)
    assert abs(result['peaks'][0]['center']-4.2)<.01 and abs(result['peaks'][0]['height']-30)<.1


def test_pending_removal_and_independent_drawing(w):
    w.set_stage('clean');w.bad_enabled.setChecked(True);sp=w.workspace_spectra()[0];original=sp.data.y.copy();xx=sp.data.x.copy()
    w.set_mode('select_badpoint');click(w,sp,45);np.testing.assert_array_equal(sp.data.y,original)
    assert w.bad_pending[sp.id]['indices']=={45}
    QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Delete);assert np.isnan(sp.data.y[45]);np.testing.assert_array_equal(sp.data.x,xx)
    w.undo();np.testing.assert_array_equal(sp.data.y,original);w.redo();assert np.isnan(sp.data.y[45]);w.undo()
    if w.mode=='select_badpoint':w.set_mode('browse')
    w.set_mode('select_badpoint');click(w,sp,55);QtTest.QTest.keyClick(w.plot.canvas,QC.Qt.Key_Space);assert np.isnan(sp.data.y[55]);w.undo()
    w.set_mode('screen_rect');w.region_selected([(3,-1e6),(5,-1e6),(5,1e6),(3,1e6)])
    np.testing.assert_array_equal(sp.data.y,original);assert w.bad_confirm.isEnabled();w.confirm_bad_points();assert np.isnan(sp.data.y[(xx>3)&(xx<5)]).all()
    w.undo();np.testing.assert_array_equal(sp.data.y,original)
    before=sp.current;w.set_mode('draw_rect');w.add_shape_polygon([(2,4),(3,4),(3,8),(2,8)],'rect');assert sp.current==before and w.current_view()['shapes']
    np.testing.assert_array_equal(sp.steps[0].y,original)


def test_page_click_and_box_zoom_do_not_modify_scientific_plot(w):
    before=io.BytesIO();w.plot.figure.savefig(before,format='png',dpi=90);limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());size=w.plot.figure.get_size_inches().copy()
    w.zoom_page('in');assert w.page_view.factor==1
    center=w.page_view.viewport().rect().center();QtTest.QTest.mouseClick(w.page_view.viewport(),QC.Qt.LeftButton,pos=center);assert w.page_view.factor==2
    QtTest.QTest.mouseClick(w.page_view.viewport(),QC.Qt.LeftButton,pos=center);assert w.page_view.factor==4
    assert (w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits
    after=io.BytesIO();w.plot.figure.savefig(after,format='png',dpi=90);assert before.getvalue()==after.getvalue();np.testing.assert_array_equal(w.plot.figure.get_size_inches(),size)
    w.zoom_page('reset');assert w.page_view.factor==1
    w.zoom_page('in');a=QC.QPoint(30,30);b=QC.QPoint(w.page_view.viewport().width()//2,w.page_view.viewport().height()//2)
    QtTest.QTest.mousePress(w.page_view.viewport(),QC.Qt.LeftButton,pos=a);QtTest.QTest.mouseMove(w.page_view.viewport(),b);QtTest.QTest.mouseRelease(w.page_view.viewport(),QC.Qt.LeftButton,pos=b);assert w.page_view.factor>1.5
    w.set_mode('page_in');assert w.page_view.tool is None


def test_source_fallback_column_delete_and_common_x(w):
    g=w.current_group();w.sheet_source_sid=None;w.show_sheet();assert w.sheet_model.columnCount()==3
    w.change_common_x(False);assert w.sheet_model.columnCount()==4
    w.change_common_x(True);assert w.sheet_model.columnCount()==3
    w.add_sheet_column();assert w.sheet_model.columnCount()==4;w.sheet.horizontalHeader().select_columns(3,3);QtTest.QTest.keyClick(w.sheet,QC.Qt.Key_Delete);assert w.sheet_model.columnCount()==3
    w.undo();assert w.sheet_model.columnCount()==4
    sp=w.workspace_spectra()[1];sp.metadata.pop('source_table',None);w.sheet_source_sid=sp.id;w.update_sheet()
    assert w.sheet_model.columnCount()==2
    np.testing.assert_array_equal(w.sheet_model.array(0),sp.steps[0].x);np.testing.assert_array_equal(w.sheet_model.array(1),sp.steps[0].y)


def test_result_documents_and_all_sources_roundtrip(w,tmp_path):
    w.set_stage('fit');sp=w.workspace_spectra()[0];result=fit_peaks(sp.data.x,sp.data.y,[w.make_peak(sp,4.2,width=.7)],'Gaussian',0,2.5,6);result.update(spectrum_id=sp.id,step_id=sp.data.id);w.project.fits.append(result)
    fit_table=w.save_result_table('fit');assert len(fit_table['rows'])==1 and w.document_mode=='result_table'
    w.open_figure(w.figures()[0]['id']);w.set_stage('track');track=w.create_track('轨迹 A');track['points'][sp.id]=dict(x=4.2,status='已确认',step_id=sp.data.id)
    table=w.save_result_table('track');assert table['columns']==['谱线名称','拉曼位移'] and table['rows'][0][-1]==4.2 and table['rows'][1][-1] is None
    w.collect_settings();file=tmp_path/'complete.spectra';w.project.save(file);loaded=Project.load(file)
    assert len(loaded.sources)==1 and len(loaded.fits)==1 and len(loaded.tracks)==1
    assert len(loaded.settings['speake']['documents'])==2
    assert next(t for t in loaded.tables if t['id']==table['id'])['rows']==table['rows']
    w.project=loaded;w.reset_workspace();assert w.document_mode=='result_table' and w.result_document==table['id']
    assert any(i.data(0,QC.Qt.UserRole)==('result_table',fit_table['id']) for i in w.tree_entries())
