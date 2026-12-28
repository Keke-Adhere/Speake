import copy
import numpy as np
import pandas as pd
import pytest
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from PyQt5.QtTest import QTest
from spectra_workbench.core import Project
from spectra_workbench.statistical_groups import identify_records,make_statistical_group,result_records
from spectra_workbench.analysis_dialog import ResultAnalysisDialog as AnalysisDialog,export_analysis
from spectra_workbench.dioptas_data import normalize_intensity_filter,intensity_matches
from spectra_workbench.dioptas_module import DioptasDialog
from spectra_workbench.ui_inputs import install_input_guard


def records():
    return identify_records([dict(group='原项目',project='000207',peak='峰1',folder=folder,source=str(i),source_row=i+1,x=40,unit='GPa',sequence=1,center=c,fwhm=w,height=h,area=10*h) for i,(folder,c,w,h) in enumerate([('B01',10,2,1),('B01',20,6,3),('B01-O',30,4,2),('B01-O',40,8,2)])])


def test_independent_groups_at_same_x_and_weighted_statistics():
    data=records();a=make_statistical_group(data[:2],'中心区',weight='height');b=make_statistical_group(data[2:],'边缘区')
    assert a['summary_rows'][0]['峰位_均值']==17.5 and a['summary_rows'][0]['FWHM_均值']==5
    assert a['summary_rows'][0]['HWHM_均值']==2.5 and a['summary_rows'][0]['峰位_中位数']==15
    points=result_records([a,b]);assert [r['x'] for r in points]==[40,40] and [r['center'] for r in points]==[17.5,35]
    assert [r['group'] for r in points]==['中心区','边缘区']
    assert [r['sequence'] for r in points]==[1,1]
    assert result_records([a,b],'std')[0]['center']==pytest.approx(np.sqrt(18.75))
    assert len(result_records([a,b],point_visibility={points[0]['result_id']:False}))==1
    assert records()==data


def test_grouping_across_pressure_projects_and_explicit_pooled_x():
    data=records();data[2]['project']='000215';data[3]['project']='000215';data[2]['x']=71;data[3]['x']=71
    series=make_statistical_group(data,'区域 A');assert [p['x'] for p in result_records([series])]==[40,71]
    with pytest.raises(ValueError,match='指定结果 X'):make_statistical_group(data,'混合',mode='pooled')
    pooled=make_statistical_group(data,'混合',mode='pooled',manual_x=50,unit='GPa');assert result_records([pooled])[0]['x']==50
    same=copy.deepcopy(data);same[2]['x']=same[3]['x']=40
    merged=make_statistical_group(same,'同压合并',mode='condition');assert len(merged['summary_rows'])==1
    assert merged['summary_rows'][0]['峰位_N']==4
    data[2]['unit']='K'
    with pytest.raises(ValueError,match='单位'):make_statistical_group(data,'混合',mode='pooled',manual_x=50)


@pytest.mark.parametrize('mode,a,b,expected',[('gt',50,100,[False,False,True]),('ge',50,100,[False,True,True]),('lt',50,100,[True,False,False]),('le',50,100,[True,True,False]),('between',10,50,[True,True,False]),('outside',10,50,[False,False,True])])
def test_intensity_predicates_boundaries_and_missing(mode,a,b,expected):
    rule=normalize_intensity_filter(dict(enabled=True,comparison=mode,threshold=a,upper=b))
    assert [intensity_matches(value,rule) for value in [10,50,100]]==expected
    assert not intensity_matches(None,rule) and not intensity_matches(float('nan'),rule)
    with pytest.raises(ValueError,match='下限'):normalize_intensity_filter(dict(enabled=True,comparison='between',threshold=10,upper=1))


@pytest.fixture(scope='module')
def app():return QW.QApplication.instance() or QW.QApplication([])


def test_tree_selection_group_accumulation_visibility_and_roundtrip(app,tmp_path):
    project=Project();data=records();dialog=ResultAnalysisDialog(data,project,'多组统计')
    dialog.selector.mode.setCurrentIndex(dialog.selector.mode.findData('regex'));dialog.selector.pattern.setText('B0[0-9]');dialog.confirm_filters()
    assert len(dialog.selected_records())==2
    dialog.group_name.setText('中心');dialog.weighted.setChecked(True);dialog.add_statistical_group()
    dialog.selector.pattern.setText('.*-O');dialog.confirm_filters();dialog.group_name.setText('边缘');dialog.weighted.setChecked(False);dialog.add_statistical_group()
    assert len(dialog.statistical_groups)==2
    assert [r['x'] for r in dialog.trend_input()]==[40,40]
    dialog.plot_summary();dialog.plot.canvas.draw();assert len(dialog.plot.ax.collections)==2
    for collection in dialog.plot.ax.collections:assert collection.get_offsets()[0,0]==40
    dialog.summary_table.item(1,0).setCheckState(QC.Qt.Unchecked);assert len(dialog.trend_input())==1
    dialog.save();project.save(tmp_path/'统计.spectra');restored=Project.load(tmp_path/'统计.spectra')
    export_analysis(restored.analyses[-1],tmp_path);summary=pd.read_csv(tmp_path/'统计组汇总.csv');assert len(summary)==1 and summary.loc[0,'峰位_均值']==17.5
    reopened=ResultAnalysisDialog(data,restored,'多组统计');assert len(reopened.statistical_groups)==2 and len(reopened.trend_input())==1
    reopened.groups_table.setCurrentCell(0,1);reopened.restore_statistical_group();assert len(reopened.selected_records())==2
    reopened.remove_statistical_group();assert len(reopened.statistical_groups)==1
    for widget in (dialog,reopened):widget.close()


def test_wheel_does_not_change_choices_and_first_numeric_click_replaces(app):
    install_input_guard();host=QW.QWidget();layout=QW.QVBoxLayout(host);other=QW.QLineEdit();combo=QW.QComboBox();combo.addItems(['A','B','C']);spin=QW.QDoubleSpinBox();spin.setRange(-1000,1000);spin.setValue(50);spin.setKeyboardTracking(False)
    for widget in (other,combo,spin):layout.addWidget(widget)
    host.show();app.processEvents();QTest.mouseClick(other,QC.Qt.LeftButton)
    for widget in (combo,spin):
        event=QG.QWheelEvent(QC.QPointF(5,5),QC.QPointF(5,5),QC.QPoint(),QC.QPoint(0,-120),QC.Qt.NoButton,QC.Qt.NoModifier,QC.Qt.NoScrollPhase,False);app.sendEvent(widget,event)
    assert combo.currentIndex()==0 and spin.value()==50
    QTest.mouseClick(spin.lineEdit(),QC.Qt.LeftButton);assert spin.lineEdit().selectedText()==spin.lineEdit().text()
    QTest.keyClicks(spin.lineEdit(),'12.5');QTest.keyClick(spin,QC.Qt.Key_Return);assert spin.value()==12.5
    QTest.mouseClick(spin.lineEdit(),QC.Qt.LeftButton,pos=QC.QPoint(5,8));assert not spin.lineEdit().selectedText()
    host.close()


def test_range_boxes_follow_operator_and_type_choices_share_loader(app,tmp_path):
    project=Project(dioptas=dict(root=str(tmp_path),subprojects=[],mapping={}));dialog=DioptasDialog(project)
    assert [dialog.data_type.itemData(i) for i in range(dialog.data_type.count())]==['dioptas','raman','other']
    assert dialog.folder_mode.findData('b0digit')==-1 and dialog.context_help.text()=='?'
    analysis=ResultAnalysisDialog(records(),project,'强度控件',parent=dialog)
    analysis.intensity_enabled.setChecked(True);assert analysis.intensity_threshold.isEnabled() and not analysis.intensity_upper.isEnabled()
    analysis.intensity_comparison.setCurrentIndex(analysis.intensity_comparison.findData('between'));assert analysis.intensity_upper.isEnabled()
    analysis.intensity_comparison.setCurrentIndex(analysis.intensity_comparison.findData('lt'));assert not analysis.intensity_upper.isEnabled();analysis.close()
    dialog.data_type.setCurrentIndex(1);dialog.save_to_project();assert project.dioptas['data_type']=='raman'
    dialog.close()


def test_selected_metric_is_used_in_quick_statistics_and_raw_labels(app):
    dialog=ResultAnalysisDialog(records()[:2],Project(),'快速统计量')
    dialog.weighted.setChecked(True);dialog.source.setCurrentIndex(dialog.source.findData('statistics'));dialog.metric.setCurrentIndex(dialog.metric.findData('median'))
    assert dialog.trend_input()[0]['center']==15
    dialog.source.setCurrentIndex(dialog.source.findData('raw'));dialog.compute_trend();assert '原始值' in dialog.plot.ax.get_ylabel()
    dialog.close()


def ResultAnalysisDialog(*args,**kwargs):
    dialog=AnalysisDialog(*args,**kwargs);dialog.confirm_filters();return dialog
