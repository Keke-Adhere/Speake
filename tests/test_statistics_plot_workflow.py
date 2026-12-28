import copy
import time
import numpy as np
import pytest
from PIL import Image
from PyQt5 import QtCore as QC,QtWidgets as QW
from PyQt5.QtTest import QTest
from spectra_workbench.core import Project
from spectra_workbench.analysis_dialog import ResultAnalysisDialog as AnalysisDialog
from spectra_workbench.statistical_groups import identify_records,make_statistical_group,append_statistical_batch,combine_statistical_groups,result_records
from spectra_workbench.peak_database import store_active,database_records,create_statistics_project
from spectra_workbench.dioptas_module import DioptasDialog
from spectra_workbench.figure_export import save_figure,FigureExportDialog
from spectra_workbench.plot_appearance import PlotAppearanceDialog


@pytest.fixture(scope='module')
def app():return QW.QApplication.instance() or QW.QApplication([])


def records():
    return identify_records([dict(group='实验',project=p,peak='峰1',folder='B01',source=p+'_'+str(i),x=x,unit='GPa',sequence=j,center=c+x,fwhm=w,height=h,area=h*10) for j,(p,x) in enumerate([('000207',40),('000215',71),('000229',120)],1) for i,(c,w,h) in enumerate([(10,2,1),(20,6,3)])])


def test_append_merge_and_mean_transfer_preserve_independent_same_x_points():
    data=records();first=make_statistical_group(data[:2],'区域 A',weight='height');batch=make_statistical_group(data[2:4],'临时')
    series=append_statistical_batch(first,batch);assert [r['center'] for r in result_records([series])]==[57.5,86]
    assert [r['group'] for r in result_records([series])]==['区域 A','区域 A']
    assert first['summary_rows'][0]['峰位_均值']==57.5 and len(first['summary_rows'])==1
    same=append_statistical_batch(series,make_statistical_group(data[:1],'同压独立区'))
    project=Project();item=create_statistics_project(project,[same],{},'再分析');derived=database_records(project,[dict(dataset=item['id'])])
    assert [r['center'] for r in derived if r['x']==40]==[57.5,50]
    merged=combine_statistical_groups([first,batch],'主系列');assert len(merged['summary_rows'])==2 and {r['group'] for r in result_records([merged])}=={'主系列'}


def test_checkbox_changes_are_draft_only_and_children_start_collapsed(app,monkeypatch):
    dialog=ResultAnalysisDialog(records(),Project(),'待选');root=dialog.selector.tree.topLevelItem(0)
    assert root.isExpanded() and all(not root.child(i).isExpanded() for i in range(root.childCount()))
    add_series(dialog);before=copy.deepcopy(dialog.statistical_groups);before_rows=dialog.input_table.rowCount()
    calls=[];monkeypatch.setattr(dialog,'plot_summary',lambda:calls.append('plot'));monkeypatch.setattr(dialog,'compute_stats',lambda:calls.append('stats'));monkeypatch.setattr(dialog,'update_input_table',lambda:calls.append('table'))
    root.setCheckState(0,QC.Qt.Unchecked);QTest.qWait(70)
    assert not calls and not dialog.selected_records() and dialog.statistical_groups==before and dialog.input_table.rowCount()==before_rows
    assert '尚未计算' in dialog.report.text();dialog.close()


def test_large_checkbox_burst_emits_one_notification(app):
    from spectra_workbench.analysis_selection import RecordSelection
    data=[dict(group='母项目',project='000207',folder='B01',source=str(i),peak='峰1',record_id=str(i),x=40) for i in range(10000)]
    selector=RecordSelection(data);app.processEvents();events=[];selector.changed.connect(lambda:events.append(1));started=time.monotonic()
    assert selector.tree.topLevelItem(0).checkState(0)==QC.Qt.Checked
    selector.tree.topLevelItem(0).setCheckState(0,QC.Qt.Unchecked)
    for i in range(25):
        QTest.qWait(20)
        if events:break
    assert len(events)==1 and not selector.selected_ids() and time.monotonic()-started<3
    selector.close()


def test_collection_preserves_raw_and_analysis_filter_is_independent(app,tmp_path):
    state=dict(root=str(tmp_path),mapping={'000207':40},x_unit='GPa',subprojects=[dict(name='000207',columns=['图片','Peak1','FWHM1','Intensity1'],rows=[['a',10,2,1],['b',20,6,3]])],intensity_filter=dict(enabled=True,comparison='gt',threshold=2))
    project=Project();item=store_active(project,state);peak=DioptasDialog(project)
    raw=database_records(project,[dict(dataset=item['id'])],unfiltered=True);assert len(raw)==2
    dialog=ResultAnalysisDialog(raw,project,'分析初筛',parent=peak);assert len(dialog.selected_records())==1
    dialog.intensity_threshold.setValue(0);assert len(dialog.selected_records())==1 and dialog.filter_pending
    dialog.confirm_filters();assert len(dialog.selected_records())==2
    assert not peak.state['intensity_filter']['enabled'] and len(database_records(project))==2
    assert project.dioptas['subprojects'][0]['rows']==state['subprojects'][0]['rows'];dialog.close();peak.close()


def test_append_same_series_connects_and_delete_undo_redo_roundtrip(app,tmp_path):
    project=Project();dialog=ResultAnalysisDialog(records(),project,'曲线组');dialog.show();app.processEvents()
    data=dialog.records;dialog.selector.set_checked([r['record_id'] for r in data[:2]]);dialog.group_name.setText('区域 A');dialog.add_statistical_group()
    dialog.selector.set_checked([r['record_id'] for r in data[2:4]]);dialog.append_to_statistical_group()
    dialog.plot_summary();dialog.plot_kind.setCurrentIndex(1);assert len(dialog.plot.ax.lines)==1 and list(dialog.plot.ax.lines[0].get_xdata())==[40,71]
    assert len(dialog.statistical_groups[0]['batches'])==2
    dialog.groups_table.selectRow(0);dialog.groups_table.setFocus();QTest.keyClick(dialog.groups_table,QC.Qt.Key_Delete);assert not dialog.statistical_groups
    QTest.keyClick(dialog.groups_table,QC.Qt.Key_Z,QC.Qt.ControlModifier);assert len(dialog.statistical_groups)==1 and len(dialog.statistical_groups[0]['summary_rows'])==2
    QTest.keyClick(dialog.groups_table,QC.Qt.Key_Y,QC.Qt.ControlModifier);assert not dialog.statistical_groups
    dialog.undo_groups();dialog.tables.setCurrentWidget(dialog.summary_table);dialog.summary_table.selectRow(0);dialog.summary_table.setFocus();QTest.keyClick(dialog.summary_table,QC.Qt.Key_Delete);assert len(dialog.statistical_groups[0]['summary_rows'])==1
    dialog.undo_groups();dialog.save();project.save(tmp_path/'组.spectra');restored=Project.load(tmp_path/'组.spectra');reopened=ResultAnalysisDialog(records(),restored,'曲线组')
    assert len(reopened.statistical_groups[0]['summary_rows'])==2 and reopened.undo_stack
    assert reopened.plot_kind.currentIndex()==1;reopened.close();dialog.close()


def test_y_error_definitions_hwhm_and_trend(app):
    dialog=ResultAnalysisDialog(records(),Project(),'误差');dialog.weighted.setChecked(True);add_series(dialog);dialog.plot_kind.setCurrentIndex(2)
    assert dialog.error_source.currentData()=='std';assert dialog._plotted_errors==pytest.approx([np.sqrt(18.75)]*3)
    assert dialog.error_source.findData('sem')==-1 and dialog.error_source.findData('fwhm')==-1
    dialog.field.setCurrentIndex(dialog.field.findData('fwhm'));assert dialog._plotted_errors==pytest.approx([np.sqrt(3)]*3) and 'FWHM' in dialog.metric.currentText()
    dialog.field.setCurrentIndex(dialog.field.findData('hwhm'));assert all(r['hwhm']==2.5 for r in dialog.trend_input());dialog.compute_trend();assert dialog.fits[0]['coefficients'][0]==pytest.approx(2.5)
    assert dialog._plotted_errors==pytest.approx([np.sqrt(.75)]*3)
    dialog.plot_kind.setCurrentIndex(0);dialog.metric.setCurrentIndex(dialog.metric.findData('count'));assert all(r['hwhm']==2 for r in dialog.trend_input());dialog.close()


def test_selecting_group_highlights_update_target_and_preserves_draft(app):
    dialog=ResultAnalysisDialog(records(),Project(),'更新目标');add_series(dialog);dialog.group_name.setText('第二组');add_series(dialog)
    selected=[r['record_id'] for r in dialog.records[:2]];dialog.groups_table.setCurrentCell(0,1);dialog.detail_table.selectRow(0);dialog.restore_statistical_group();dialog.selector.set_checked(selected)
    assert dialog.editing_group_id==dialog.statistical_groups[0]['id'] and dialog.update_group_button.isEnabled()
    assert dialog.selector.checked_ids()==set(selected) and dialog.groups_table.item(0,1).background().color().name()=='#385a6a'
    dialog.update_statistical_group();assert len(dialog.statistical_groups[0]['summary_rows'])==3 and len(dialog.statistical_groups[1]['summary_rows'])==3
    dialog.show();dialog.control_tabs.setCurrentIndex(0);app.processEvents()
    table=dialog.groups_table
    following=next(child for child in dialog.control_tabs.widget(0).findChildren(QW.QPushButton) if child.text().startswith('载入所选'))
    assert table.mapTo(dialog,QC.QPoint(0,table.height())).y()<=following.mapTo(dialog,QC.QPoint(0,0)).y()
    dialog.close()


def test_style_editor_legend_and_project_persistence(app,tmp_path):
    project=Project();dialog=ResultAnalysisDialog(records(),project,'样式');add_series(dialog);editor=PlotAppearanceDialog(dialog)
    editor.show();app.processEvents();editor.color.setText('#AA1122');editor.marker.setCurrentIndex(editor.marker.findData('D'));editor.marker_size.setValue(9);editor.legend_font.setValue(12);editor.kind.setCurrentIndex(4);editor.apply()
    assert dialog.plot_kind.currentIndex()==4 and dialog.plot.ax.get_legend().get_draggable() and dialog.plot.ax.get_legend().get_texts()[0].get_fontsize()==12
    style=dialog.series_style(dialog.plot_series_keys()[0]);assert style['color']=='#AA1122' and style['marker']=='D' and style['markersize']==9
    legend=dialog.plot.ax.get_legend();legend._loc=(.2,.7);dialog.capture_legend_position();dialog.plot_summary();assert dialog.plot.ax.get_legend()._loc==(.2,.7)
    project.save(tmp_path/'样式.spectra');reopened=ResultAnalysisDialog(records(),Project.load(tmp_path/'样式.spectra'),'样式');reopened.plot_summary();assert reopened.legend_options['position']==[.2,.7] and reopened.series_style(reopened.plot_series_keys()[0])['marker']=='D'
    editor.close();reopened.close();dialog.close()


@pytest.mark.parametrize('extension',['png','tiff','bmp','jpg','pdf','svg'])
def test_export_whole_figure_at_explicit_dimensions(app,tmp_path,extension):
    dialog=ResultAnalysisDialog(records(),Project(),'导出');add_series(dialog);original=dialog.plot.figure.get_size_inches().copy();target=tmp_path/('高清.'+extension)
    save_figure(dialog.plot.figure,target,dpi=300,width_cm=10.16,height_cm=7.62)
    assert target.stat().st_size>1000 and dialog.plot.figure.get_size_inches()==pytest.approx(original)
    if extension in ('png','tiff','bmp','jpg'):
        with Image.open(target) as image:assert image.size==(1200,900)
    if extension=='svg':assert '<svg' in target.read_text(encoding='utf-8')
    if extension=='pdf':assert target.read_bytes().startswith(b'%PDF')
    export=FigureExportDialog(dialog.plot,dialog);export.show();app.processEvents();assert export.dpi.value()==600 and export.format.findData('bmp')>=0
    export.close();dialog.close()


def ResultAnalysisDialog(*args,**kwargs):
    dialog=AnalysisDialog(*args,**kwargs);dialog.confirm_filters();return dialog


def add_series(dialog):
    name=dialog.group_name.text();all_ids=dialog.selector.selected_ids()
    for i,project in enumerate(dict.fromkeys(r['project'] for r in dialog.records if r['record_id'] in all_ids)):
        dialog.selector.set_checked([r['record_id'] for r in dialog.records if r['record_id'] in all_ids and r['project']==project])
        if i==0:dialog.add_statistical_group()
        else:dialog.append_to_statistical_group()
    dialog.selector.set_checked(all_ids);dialog.group_name.setText(name)
    dialog.plot_summary()
