import copy
import numpy as np
import pytest
from PyQt5 import QtCore as QC, QtWidgets as QW
from matplotlib.figure import Figure
from spectra_workbench.result_analysis import statistics, trend, fit_records, track_records, dioptas_records
from spectra_workbench.plot_navigation import adapt_axis, adapt_figure
from spectra_workbench.analysis_dialog import ResultAnalysisDialog as AnalysisDialog, export_analysis
from spectra_workbench.core import Project
from spectra_workbench.demo import make_demo


def records():
    return [dict(group='A',project='P',peak='峰1',x=5,unit='GPa',sequence=1,center=10,fwhm=2,height=1,area=10),
            dict(group='A',project='P',peak='峰1',x=5,unit='GPa',sequence=1,center=20,fwhm=6,height=3,area=20)]


def test_equal_and_weighted_centroids_and_parameterwise_missing_data():
    data=records();original=copy.deepcopy(data)
    equal=statistics(data);weighted=statistics(data,'height')
    assert equal[0]['mean']==15 and equal[0]['std']==5
    assert weighted[0]['mean']==17.5 and weighted[1]['mean']==5
    assert weighted[0]['effective_n']==pytest.approx(1.6)
    data[1]['fwhm']=None
    result=statistics(data,'height')
    assert result[0]['count']==2 and result[1]['count']==1 and result[1]['mean']==2
    assert records()==original


def test_missing_nonpositive_weights_do_not_fall_back_to_equal():
    data=records();data[0]['height']=0;data[1]['height']=-2
    result=statistics(data,'height')
    assert result[0]['mean'] is None and result[0]['skipped']==2
    data[1]['height']=None
    assert statistics(data,'height')[0]['count']==0


def test_grouping_never_combines_peaks_without_explicit_choice():
    data=records();data[1]['peak']='峰2'
    assert len(statistics(data))==8
    assert statistics(data,'height','project_all')[0]['mean']==17.5
    data[1]['x']=6
    assert statistics(data,'height','project_all')[0]['x'] is None
    data[1]['unit']='K'
    assert statistics(data,'height','all')[0]['x'] is None


def test_piecewise_coefficients_boundaries_and_missing_peaks():
    data=[]
    for x in range(8):
        data.append(dict(group='A',peak='峰1',x=x,sequence=x+1,center=2*x+1 if x<4 else -3*x+40,unit='GPa'))
    data.append(dict(group='A',peak='峰1',x=9,center=None,unit='GPa'))
    fits,curves,messages=trend(data,breaks=[4])
    assert not messages and len(fits)==2 and len(curves)==320
    assert fits[0]['coefficients']==pytest.approx([1,2])
    assert fits[1]['coefficients']==pytest.approx([40,-3])
    assert fits[0]['xmax']==3 and fits[1]['xmin']==4 and all(f['count']==4 for f in fits)
    fits,_,_=trend(data,degree=2,xmin=0,xmax=3)
    assert fits[0]['coefficients']==pytest.approx([1,2,0],abs=1e-10)
    assert not trend(data,degree=3,breaks=[2,4,6])[0]
    with pytest.raises(ValueError):trend(data,breaks=[4,4])
    data[1]['unit']='K'
    with pytest.raises(ValueError,match='单位'):trend(data)


def test_adapters_use_current_fits_and_reviewed_tracks_and_dioptas_filter():
    project=make_demo();spectra=project.active_spectra()
    assert fit_records(project,spectra)
    spectrum=next(s for s in spectra if any(f['spectrum_id']==s.id for f in project.fits))
    before=len(fit_records(project,spectra));spectrum.add(spectrum.data.x,spectrum.data.y,'新步骤')
    assert len(fit_records(project,spectra))<before
    for point in track_records(project,spectra):
        if point['source']==spectrum.id:assert point['center'] is None
    state=dict(mapping={'P':10},x_unit='GPa',intensity_filter=dict(enabled=True,threshold=50),subprojects=[
        dict(name='P',columns=['图片名称','Peak1','HWHM1','Intensity1','Peak2','FWHM2','Intensity2'],rows=[['x',13,.2,80,15,.3,20]])])
    result=dioptas_records(state)
    assert result[0]['fwhm']==.4 and result[0]['center']==13
    assert result[1]['center'] is None and result[1]['height'] is None


def test_axis_adaptation_respects_visible_segment_scatter_and_shared_axes():
    figure=Figure();ax=figure.add_subplot(111)
    ax.plot([0,10],[0,100]);ax.scatter([3,4],[40,50])
    ax.set_xlim(2,4);ax.set_ylim(-100,1000)
    adapt_axis(ax,'y');assert ax.get_xlim()==(2,4)
    assert ax.get_ylim()==pytest.approx((18.2,51.8))
    ax.set_ylim(20,30);adapt_axis(ax,'x');assert ax.get_ylim()==(20,30)
    assert ax.get_xlim()==pytest.approx((1.94,3.06))
    ax.set_xlim(100,200);old=ax.get_ylim();assert not adapt_axis(ax,'y');assert ax.get_ylim()==old
    figure.clear();one=figure.add_subplot(211);two=figure.add_subplot(212,sharex=one)
    one.plot([0,1],[0,1]);two.plot([10,11],[0,1]);one.set_ylim(0,1);two.set_ylim(0,1)
    adapt_figure(figure,'x')
    assert one.get_xlim()==two.get_xlim() and one.get_xlim()[0]<0 and one.get_xlim()[1]>11


def test_gui_weight_toggle_trend_save_reopen_and_export(tmp_path):
    app=QW.QApplication.instance() or QW.QApplication([])
    data=[]
    for i in range(6):
        for h,delta in [(1,0),(3,2)]:
            row=records()[0];row.update(project='P'+str(i),x=i,sequence=i+1,center=2*i+delta,height=h)
            data.append(row)
    project=Project();dialog=ResultAnalysisDialog(data,project,'合成分析')
    assert not dialog.weighted.isChecked() and not dialog.weight.isEnabled()
    dialog.weighted.setChecked(True);assert dialog.weight.isEnabled()
    dialog.source.setCurrentIndex(1);dialog.breaks.setText('3');dialog.compute_trend()
    assert len(dialog.fits)==2 and dialog.fits[0]['coefficients']==pytest.approx([1.5,2])
    dialog.save();project.save(tmp_path/'analysis.spectra')
    saved=Project.load(tmp_path/'analysis.spectra').analyses[0]
    assert saved['settings']['weighted'] and len(saved['input_records'])==12
    export_analysis(saved,tmp_path)
    assert (tmp_path/'描述统计.csv').exists() and (tmp_path/'拟合值与残差.csv').exists()
    dialog.weighted.setChecked(False);assert not dialog.stats and not dialog.fits and not dialog.save_button.isEnabled()
    dialog.close()


def test_empty_welcome_text_boxes_do_not_overlap_at_small_view():
    app=QW.QApplication.instance() or QW.QApplication([])
    from spectra_workbench.app import Workbench
    window=Workbench();window.resize(960,510);window.show();app.processEvents();window.plot.canvas.draw()
    labels=window.plot._message;renderer=window.plot.canvas.get_renderer()
    boxes=[text.get_window_extent(renderer) for text in labels]
    assert boxes[0].y0>boxes[1].y1 and boxes[1].y0>boxes[2].y1
    toolbar=window.plot.toolbar
    buttons=[toolbar.widgetForAction(action) for action in toolbar.actions()]
    buttons=[w for w in buttons if isinstance(w,QW.QToolButton) and w.isVisible()]
    assert toolbar.toolButtonStyle()==QC.Qt.ToolButtonIconOnly
    for first,second in zip(buttons,buttons[1:]):assert not first.geometry().intersects(second.geometry())
    toolbar.pan();window.set_mode('peak');assert not toolbar.mode
    window.dirty=False;window.close()


def test_saved_all_peaks_option_is_restored():
    app=QW.QApplication.instance() or QW.QApplication([])
    data=records();data[1]['peak']='峰2'
    project=Project();dialog=ResultAnalysisDialog(data,project,'测试恢复')
    dialog.peak.setCurrentIndex(0);dialog.compute_stats();dialog.save();dialog.close()
    reopened=ResultAnalysisDialog(data,project,'测试恢复')
    assert reopened.peak.currentIndex()==0 and len(reopened.selected_records())==2
    reopened.close()


def test_symbol_toolbar_view_undo_redo_and_axis_rescale_do_not_change_data():
    app=QW.QApplication.instance() or QW.QApplication([])
    from spectra_workbench.widgets import PlotWidget
    plot=PlotWidget();line,=plot.ax.plot([0,10],[0,100]);plot.show();app.processEvents();plot.canvas.draw()
    original=line.get_xydata().copy();plot.ax.set_xlim(2,4);before=plot.ax.get_ylim()
    plot.toolbar._actions['fit_y'].trigger();adapted=plot.ax.get_ylim()
    assert plot.ax.get_xlim()==(2,4) and adapted!=before
    plot.toolbar._actions['back'].trigger();assert plot.ax.get_ylim()==before
    plot.toolbar._actions['forward'].trigger();assert plot.ax.get_ylim()==adapted
    plot.toolbar._actions['home'].trigger();assert plot.ax.get_xlim()[0]<0 and plot.ax.get_xlim()[1]>10
    plot.toolbar._actions['back'].trigger();assert plot.ax.get_xlim()==(2,4)
    assert np.array_equal(line.get_xydata(),original)
    assert all(not action.icon().isNull() for action in plot.toolbar._actions.values())
    plot.toolbar.pan();plot.toolbar.select_direction(1);assert plot.toolbar.mode.name=='ZOOM'
    plot.close()


def ResultAnalysisDialog(*args,**kwargs):
    dialog=AnalysisDialog(*args,**kwargs);dialog.confirm_filters();return dialog
