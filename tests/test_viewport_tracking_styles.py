import copy
import numpy as np
from PyQt5 import QtCore as QC, QtWidgets as QW, QtTest
from spectra_workbench.core import Project
from test_shared_curve_order import w
from test_point_editor import click


def center(view):
    p=view.mapToScene(view.viewport().rect().center())
    return np.array([p.x(),p.y()])


def test_viewport_pan_moves_only_camera_and_can_be_undone(w):
    window,_=w;view=window.page_view
    view.set_zoom(2.);QW.QApplication.processEvents()
    original=[(sp.data.x.copy(),sp.data.y.copy(),sp.data.id) for sp in window.visible]
    limits=(window.plot.ax.get_xlim(),window.plot.ax.get_ylim())
    geometry=window.plot.figure.get_size_inches().copy();start=center(view)
    window.set_mode('page_pan');p=view.viewport().rect().center();end=p+QC.QPoint(70,40)
    QtTest.QTest.mousePress(view.viewport(),QC.Qt.LeftButton,pos=p)
    QtTest.QTest.mouseMove(view.viewport(),end)
    QtTest.QTest.mouseRelease(view.viewport(),QC.Qt.LeftButton,pos=end)
    moved=center(view)
    assert np.linalg.norm(moved-start)>10 and view.factor==2.
    assert (window.plot.ax.get_xlim(),window.plot.ax.get_ylim())==limits
    np.testing.assert_array_equal(window.plot.figure.get_size_inches(),geometry)
    for sp,(x,y,step) in zip(window.visible,original):
        np.testing.assert_array_equal(sp.data.x,x);np.testing.assert_array_equal(sp.data.y,y);assert sp.data.id==step
    window.undo();np.testing.assert_allclose(center(view),start,atol=1)
    window.redo();np.testing.assert_allclose(center(view),moved,atol=1)
    window.set_mode('page_pan');assert window.mode=='browse' and view.tool is None


def test_guide_display_styles_keep_positions_and_roundtrip(w,tmp_path):
    window,_=w;window.set_stage('track');track=window.create_track('引导线样式')
    y=float(np.mean(window.plot.ax.get_ylim()))
    click(window,997,y);click(window,1024,y+10)
    assert len(window.draft()['initial'])==2
    original=copy.deepcopy(window.draft()['initial']);window.final_table.setChecked(True)
    window.guide_line_width.setValue(1.8);window.guide_line_style.setCurrentIndex(window.guide_line_style.findData('-.'))
    assert window.draft()['final'] and window.draft()['initial']==original
    lines=[line for line in window.plot.ax.lines if line.get_gid()=='track-guide:'+track['id']]
    assert len(lines)==1 and lines[0].get_linewidth()==1.8 and lines[0].get_linestyle()=='-.'
    window.point_mark_button.click();window.point_shape.setCurrentIndex(window.point_shape.findData('s'))
    window.guide_button.click();assert window.guide_line_width.value()==1.8 and window.guide_line_style.currentData()=='-.'
    assert window.draft()['initial']==original
    window.collect_settings();path=tmp_path/'styles.spectra';window.project.save(path);loaded=Project.load(path)
    drafts=loaded.tracks[0]['editor']['drafts']
    assert drafts['guide']['line_width']==1.8 and drafts['guide']['line_style']=='-.' and drafts['points']['shape']=='s'
    window.toggle_track_lock(track['id']);assert not window.guide_line_width.isEnabled() and not window.guide_line_style.isEnabled()
