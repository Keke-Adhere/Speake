import copy,io
import numpy as np
import pytest
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from matplotlib.backend_bases import MouseEvent
from spectra_workbench.guided_peaks import sampled_path,point_path_distance,horizontal_distance
from spectra_workbench.widgets import PlotWidget
from spectra_workbench.core import Project
from test_tracking_revision import w,click


def test_search_geometry_and_endpoint_radius():
    line=sampled_path([(10,10),(20,20)])
    assert horizontal_distance((21,15),line)==pytest.approx(6)
    assert np.isinf(horizontal_distance((21,21),line))
    assert point_path_distance((21,21),[(20,20)])==pytest.approx(2**.5)
    assert len(sampled_path([(2,3)]))==1
    curve=sampled_path([(10,0),(14,10),(11,20)])
    assert np.isfinite(curve).all() and np.allclose(curve[[0,-1]],[(10,0),(11,20)])


def test_point_marks_are_not_results_and_one_spectrum_supported(w,tmp_path):
    tr=w.create_track('point test');a,b,c=w.display_spectra()
    w.point_mark_button.click();assert w.mode=='mark' and tr['method']=='points'
    assert w.mark_options.currentIndex()==0 and not w.guide_kind.isVisible()
    click(w,a,997);assert len(tr['marks'])==1 and not tr['points']
    w.guide_find_button.click();assert tr['points'][a.id]['x']==pytest.approx(997,abs=1)
    assert b.id not in tr['points'] and c.id not in tr['points']
    table=next(t for t in w.project.tables if t['id']==tr['result_table'])
    assert table['name']==w.figure_record()['name'] and len(table['rows'])==3 and table['rows'][1][1] is None
    w.open_result_table(table['id']);w.result_model.item(0,1).setText('999')
    assert tr['points'][a.id]['x']==999 and table['rows'][0][1]==999
    w.result_model.item(0,1).setText('');assert table['rows'][0][1] is None and a.id not in tr['points']
    w.collect_settings();file=tmp_path/'guided.spectra';w.project.save(file);loaded=Project.load(file)
    assert loaded.tracks[0]['marks']==tr['marks'] and loaded.tracks[0]['search_radius']==12


def test_guide_modes_radius_horizontal_and_null_rows(w):
    tr=w.create_track('guide test');a,b,c=w.display_spectra()
    assert w.mark_options.currentIndex()==1 and not w.track_point_size.isVisible()
    assert w.search_method.currentData()=='radius' and w.radius.value()==12
    click(w,a,997);click(w,b,1024);w.find_along_guide()
    assert tr['points'][a.id]['x']==pytest.approx(997,abs=1)
    assert tr['points'][b.id]['x']==pytest.approx(1024,abs=1)
    assert tr['points'][c.id]['x'] is None
    w.search_method.setCurrentIndex(w.search_method.findData('horizontal'));w.radius.setValue(15.5)
    assert w.search_value_label.text()=='搜索长度' and tr['search_radius']==15.5
    w.find_along_guide();assert tr['points'][c.id]['x'] is None
    assert tr['points'][a.id]['x'] is not None and tr['points'][b.id]['x'] is not None
    w.toggle_track_lock(tr['id'])
    assert not w.guide_find_button.isEnabled()


def test_wheel_is_disabled_on_all_plots_and_vector_sizes_compensate(w,monkeypatch):
    tr=w.create_track('vector');a,b,c=w.display_spectra();click(w,a,997);w.activate_track(tr['id']);w.manual_track(a,997)
    w.plot.canvas.draw();limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());factor=w.page_view.factor
    point=w.plot.ax.transData.transform((997,float(w.transform(a,85))))
    event=MouseEvent('scroll_event',w.plot.canvas,*point,button='up',step=1)
    for stage in ('raw','clean','fit','track','plot'):
        w.set_stage(stage);w.scroll_zoom(event);assert w.page_view.factor==factor
    p=PlotWidget();p.ax.plot([0,1],[0,1]);p.canvas.draw();original=(p.ax.get_xlim(),p.ax.get_ylim())
    p.wheel_enabled=True;p.wheel(MouseEvent('scroll_event',p.canvas,*p.ax.transData.transform((.5,.5)),button='up',step=1));assert (p.ax.get_xlim(),p.ax.get_ylim())==original;p.close()
    w.set_stage('track');w.activate_track(tr['id']);w.plot.canvas.draw();native=w.plot.figure;line=next(l for l in native.axes[0].lines if l.get_gid()=='track-point:'+tr['id']+':'+a.id);size=line.get_markersize();seen=[];savefig=type(native).savefig
    def capture(target,*args,**kwargs):
        if kwargs.get('format')=='svg':
            detached=next(l for l in target.axes[0].lines if l.get_gid()==line.get_gid());seen.append(detached.get_markersize())
        return savefig(target,*args,**kwargs)
    monkeypatch.setattr(type(native),'savefig',capture)
    before=io.BytesIO();native.savefig(before,format='png',dpi=80)
    for factor in (2,4,8):
        w.page_view.set_zoom(factor);assert seen[-1]*factor==pytest.approx(size)
    assert line.get_markersize()==size
    after=io.BytesIO();native.savefig(after,format='png',dpi=80);assert before.getvalue()==after.getvalue()


def test_clean_fit_track_do_not_drag_spectra(w):
    a=w.display_spectra()[0]
    for stage in ('clean','fit','track'):
        w.set_stage(stage);w.set_mode('browse');w.plot.canvas.draw();before=copy.deepcopy(w.current_view().get('free_offsets',{}));click(w,a,997)
        assert not w.drag_state or w.drag_state.get('kind')!='free_curves'
        assert w.current_view().get('free_offsets',{})==before
    assert not w.display_panel.isVisible()
    assert len(w.drawing_groups)==3
    assert all(group.menu().actions() for group in w.drawing_groups)


def test_compound_drawings_preserve_scientific_data(w):
    w.set_stage('plot');sp=w.display_spectra()[0];version=sp.data.id
    def event(kind,x,y,dbl=False):
        p=w.plot.ax.transData.transform((x,y));return MouseEvent(kind,w.plot.canvas,*p,button=1,dblclick=dbl)
    for mode in ('draw_arrow','draw_line','draw_freehand'):
        w.set_mode(mode);w.canvas_click(event('button_press_event',600,15));w.canvas_motion(event('motion_notify_event',650,20));w.canvas_motion(event('motion_notify_event',700,15));w.canvas_release(event('button_release_event',700,15))
        assert w.current_view()['shapes'][-1]['kind']==mode[5:]
    for mode in ('draw_polyline','draw_spline','draw_curve_arrow','draw_region'):
        w.set_mode(mode);w.canvas_click(event('button_press_event',600,15));w.canvas_click(event('button_press_event',650,20));w.canvas_click(event('button_press_event',700,15,True))
        assert w.current_view()['shapes'][-1]['kind']==mode[5:]
    assert sp.data.id==version
