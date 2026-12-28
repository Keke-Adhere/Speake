import copy
from pathlib import Path
import pytest
from PyQt5 import QtCore as QC,QtWidgets as QW
from PyQt5.QtTest import QTest
from spectra_workbench.core import Project
from spectra_workbench.analysis_dialog import ResultAnalysisDialog
from spectra_workbench.dioptas_module import DioptasDialog
from spectra_workbench.figure_export import FigureExportDialog
from spectra_workbench.statistical_groups import result_records


@pytest.fixture(scope='module')
def app():return QW.QApplication.instance() or QW.QApplication([])

def records():
    return [dict(group='母项目',project=p,folder=f,peak='峰1',source=p+f,x=x,unit='GPa',center=c,fwhm=w,height=h,area=10*h) for p,x in [('000207',40),('000215',71)] for f,c,w,h in [('B01',10,2,1),('B01-O',20,6,3)]]

def test_confirmation_is_atomic_and_draft_does_not_change_old_candidates(app):
    project=Project();d=ResultAnalysisDialog(records(),project,'确认工作流')
    assert not d.selector.selection_panel.isVisible() and not d.selected_records() and not d.add_group_button.isEnabled()
    with pytest.raises(ValueError,match='确认筛选'):d.add_statistical_group()
    d.confirm_filters();assert len(d.selected_records())==4 and d.selection_ready()
    before=set(d.selector.visible_ids);d.selector.exclude.setText('*-O')
    assert d.filter_pending and d.selector.visible_ids==before and len(d.selected_records())==4
    with pytest.raises(ValueError,match='确认筛选'):d.compute_stats()
    d.confirm_filters();assert len(d.selected_records())==2
    d.selector.mode.setCurrentIndex(d.selector.mode.findData('regex'));d.selector.pattern.setText('[')
    with pytest.raises(ValueError):d.confirm_filters()
    assert len(d.selected_records())==2 and d.filter_pending
    assert not any(b.text()=='勾选可见' for b in d.selector.findChildren(QW.QPushButton))
    assert d.selector.clear_button.text()=='清除勾选' and d.selector.highlight_button.text()=='勾选高亮及其下级'
    d.close()

def test_selected_matrix_is_pooled_and_names_increment_and_plot_is_lazy(app,monkeypatch,tmp_path):
    project=Project();d=ResultAnalysisDialog(records(),project,'矩阵合并');d.confirm_filters()
    d.selector.set_checked([r['record_id'] for r in d.records if r['x']==40]);calls=[]
    monkeypatch.setattr(d,'plot_points',lambda *a,**k:calls.append(1));d.group_name.setText('统计组 3');d.weighted.setChecked(True);d.add_statistical_group()
    assert not calls and d.group_name.text()=='统计组 4' and not d.plot_is_active()
    assert d.stat_mode.isHidden() and d.weight.itemText(0)=='峰强'
    assert d.statistical_groups[0]['mode']=='pooled' and result_records(d.statistical_groups)[0]['center']==17.5
    d.selector.set_checked([r['record_id'] for r in d.records if r['x']==71]);d.append_to_statistical_group()
    assert len(d._detail_rows)==2 and d.detail_table.rowCount()==2
    d.detail_table.selectRow(1);d.move_result(-1);assert [r['X'] for r in d._detail_rows]==[71,40]
    assert d.plot_order.currentData()=='manual'
    d.plot_button.click();assert len(calls)==1 and d.plot_is_active()
    d.tables.setCurrentWidget(d.detail_table);d.plot_kind.setCurrentIndex(1);assert len(calls)==1
    d.selection_section.set_expanded(False);d.method_section.set_expanded(False)
    assert d.selection_section.maximumWidth()<100 and d.method_section.maximumWidth()<100
    d.sync_workspace();project.save(tmp_path/'组.spectra');reopened=ResultAnalysisDialog(records(),Project.load(tmp_path/'组.spectra'),'矩阵合并')
    assert [r['X'] for r in reopened.statistical_groups[0]['summary_rows']]==[71,40]
    assert reopened.plot_order.currentData()=='manual';d.close();reopened.close()

def test_batch_edit_updates_only_loaded_point_and_can_undo(app):
    d=ResultAnalysisDialog(records(),Project(),'批次编辑');d.confirm_filters()
    for i,x in enumerate((40,71)):
        d.selector.set_checked([r['record_id'] for r in d.records if r['x']==x])
        (d.add_statistical_group if i==0 else d.append_to_statistical_group)()
    d.groups_table.selectRow(0);d.detail_table.selectRow(0);d.restore_statistical_group()
    assert len(d.selected_records())==2 and d.update_group_button.isEnabled()
    d.weighted.setChecked(True);d.update_statistical_group()
    assert [r['center'] for r in result_records(d.statistical_groups)]==[17.5,15]
    d.undo_groups();assert [r['center'] for r in result_records(d.statistical_groups)]==[15,15];d.close()

def test_project_export_preferences_success_only_and_shared_between_charts(app,monkeypatch,tmp_path):
    p=Project();d=ResultAnalysisDialog(records()[:2],p,'图形偏好');d.confirm_filters();d.add_statistical_group();d.plot_summary()
    export=FigureExportDialog(d.plot,d);export.format.setCurrentIndex(export.format.findData('bmp'));export.dpi.setValue(300);export.figure_width.setValue(10.16);export.figure_height.setValue(7.62)
    seen=[]
    monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *args:(seen.append(args) or (str(tmp_path/'图.bmp'),'')))
    export.save();assert (tmp_path/'图.bmp').exists() and p.settings['figure_export']['format']=='bmp'
    p.save(tmp_path/'偏好.spectra');other=ResultAnalysisDialog(records()[:2],Project.load(tmp_path/'偏好.spectra'),'其他图')
    second=FigureExportDialog(other.plot,other)
    assert second.format.currentData()=='bmp' and second.dpi.value()==300 and second.preferences['directory']==str(tmp_path)
    assert second.dpi.suffix()=='' and second.dpi.maximumWidth()==100
    second.format.setCurrentIndex(second.format.findData('png'))
    monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *args:(seen.append(args) or ('','')));second.save()
    assert Path(seen[-1][2]).parent==tmp_path and seen[-1][2].endswith('.png') and '*.png' in seen[-1][3]
    assert other.project.settings['figure_export']['format']=='bmp';d.close();other.close();second.close()

@pytest.mark.parametrize('font_size',[9,14,20])
def test_mapping_and_selector_actions_never_overlap_tables(app,font_size,tmp_path):
    d=DioptasDialog(Project(dioptas=dict(root=str(tmp_path),mapping={'000207':40},subprojects=[])));font=d.font();font.setPointSize(font_size);d.setFont(font);d.show();QTest.qWait(120)
    assert d.tabs.count()==3 and not hasattr(d,'intensity_enabled')
    box=d.mapping.parentWidget()
    assert d.mapping.mapTo(d,QC.QPoint(0,d.mapping.height())).y()<=d.edit_mapping_button.mapTo(d,QC.QPoint(0,0)).y(),(box.geometry().getRect(),box.minimumHeight(),box.layout().totalMinimumSize().height(),box.layout().totalSizeHint().height(),d.mapping.geometry().getRect(),d.edit_mapping_button.geometry().getRect())
    a=ResultAnalysisDialog(records(),Project(),'布局');a.setFont(font);a.show();a.confirm_filters();QTest.qWait(120)
    assert a.selector.tree.mapTo(a,QC.QPoint(0,a.selector.tree.height())).y()<=a.selector.clear_button.mapTo(a,QC.QPoint(0,0)).y()
    a.plot_button.click();QTest.qWait(120)
    assert a.plot_is_active() and not a.detail_table.isVisible() and not a.result_order_controls.isVisible()
    assert not hasattr(a,'result_split') and not hasattr(a,'figure_section')
    assert a.tables.cornerWidget(QC.Qt.TopRightCorner) is a.plot_button and a.plot_button.property('section')
    assert a.plot_view.height()>=a.tables.height()-a.tables.tabBar().height()-8
    a.tables.setCurrentWidget(a.detail_table);assert a.detail_table.isVisible() and not a.plot_view.isVisible() and not a.plot_button.isChecked()
    a.close();d.close()

def test_secondary_close_cancel_discard_and_save_roundtrip(app,monkeypatch,tmp_path):
    p=Project(dioptas=dict(root=str(tmp_path),mapping={},subprojects=[]));d=DioptasDialog(p);d.show();app.processEvents();initial=copy.deepcopy(d._saved_state)
    p.settings['unsaved_test']=1
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**k:QW.QMessageBox.Cancel);d.reject();assert d.isVisible() and p.settings['unsaved_test']==1
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**k:QW.QMessageBox.Discard);d.reject();assert not d.isVisible() and p.settings==initial['settings']
    d2=DioptasDialog(p);d2.show();app.processEvents();p.settings['saved_test']=2
    monkeypatch.setattr(QW.QMessageBox,'question',lambda *a,**k:QW.QMessageBox.Save)
    monkeypatch.setattr(QW.QFileDialog,'getSaveFileName',lambda *a,**k:(str(tmp_path/'完整.spectra'),''));d2.reject()
    assert not d2.isVisible() and Project.load(tmp_path/'完整.spectra').settings['saved_test']==2
