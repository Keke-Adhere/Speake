import numpy as np
"""Native UI checks of the hierarchical, reusable statistics workflow."""
import copy
import json
import os
import sys
import traceback
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from PyQt5.QtTest import QTest
from .core import Project,Spectrum
from .dioptas_data import scan_dioptas
from .dioptas_module import DioptasDialog
from .peak_database import store_active,database_records,new_data_project,add_rows,undo_edit
from .analysis_dialog import ResultAnalysisDialog,export_analysis
from .statistical_groups import make_statistical_group
from .figure_export import FigureExportDialog
from PIL import Image
from .raw_sum_dialog import RawSumDialog
from .raw_curve_sources import discover_curves,read_curve_frame,CurveColumnsDialog


def verify_statistics(app,window,runtime):
    folder=runtime/('statistics_verification_'+os.environ.get('QT_SCALE_FACTOR','1'));folder.mkdir(parents=True,exist_ok=True)
    report=dict(success=False,frozen_executable=bool(getattr(sys,'frozen',False)));dialogs=[]
    def settle(ms=250):
        loop=QC.QEventLoop();QC.QTimer.singleShot(ms,loop.quit);loop.exec_()
    def screenshot(dialog,name):dialog.showMaximized();settle();dialog.grab().save(str(folder/(name+'.png')))
    try:
        path=folder/'合成峰参数数据_非实验数据'
        for name,pressure in [('000207',40),('000215',71),('000229',120)]:
            for fit,delta in [('B01',0),('B01-O',10)]:
                target=path/name/fit/'峰位峰宽汇总.csv';target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text('图片名称,Peak1,FWHM1,Intensity1\n'+f'0.tif,{100+.2*pressure+delta},2,1\n1.tif,{102+.2*pressure+delta},6,3\n',encoding='utf-8-sig')
        state=scan_dioptas(path);state['mapping']={'000207':40,'000215':71,'000229':120};project=Project();dataset=store_active(project,state);window.project=project;window.reset_workspace();window.showMaximized();settle()
        labels=[action.text() for action in window.mainbar.actions() if action.text()]
        assert labels.index('原始数据加和')<labels.index('通用曲线')<labels.index('峰参数处理')<labels.index('P–V 拟合')
        peak=DioptasDialog(project,window);dialogs.append(peak);screenshot(peak,'project_tree')
        tree=peak.peak_view.tree;root=tree.topLevelItem(0);assert root.isExpanded() and not root.child(0).isExpanded() and root.child(0).text(2)=='4'
        root.child(0).setExpanded(True);root.child(0).child(0).setExpanded(True);screenshot(peak,'project_expanded')
        leaf=root.child(0).child(0).child(0);tree.setCurrentItem(leaf);tree.setFocus();QTest.keyClick(tree,QC.Qt.Key_Delete);settle()
        assert len(project.peak_projects[0]['state']['subprojects'][0]['rows'])==3
        peak.peak_view.undo();assert len(project.peak_projects[0]['state']['subprojects'][0]['rows'])==4
        peak.flat_view.setChecked(True);screenshot(peak,'flat_preview');assert peak.preview_stack.currentIndex()==1;peak.flat_view.setChecked(False)
        assert peak.folder_mode.findData('b0digit')==-1
        old=peak.folder_mode.currentIndex();event=QG.QWheelEvent(QC.QPointF(4,4),QC.QPointF(4,4),QC.QPoint(),QC.QPoint(0,-120),QC.Qt.NoButton,QC.Qt.NoModifier,QC.Qt.NoScrollPhase,False);app.sendEvent(peak.folder_mode,event);assert peak.folder_mode.currentIndex()==old
        assert not hasattr(peak,'intensity_enabled') and peak.tabs.count()==3
        peak.controls_scroll.ensureWidgetVisible(peak.mapping);settle();peak.grab().save(str(folder/'mapping_layout.png'))
        assert peak.mapping.mapTo(peak,QC.QPoint(0,peak.mapping.height())).y()<=peak.edit_mapping_button.mapTo(peak,QC.QPoint(0,0)).y()
        peak.data_type.setCurrentIndex(1);assert project.dioptas['data_type']=='raman';peak.data_type.setCurrentIndex(0)
        # Context help is reached by the same button as an actual user click.
        def inspect_help():
            modal=app.activeModalWidget();settle(300);modal.repaint();modal.grab().save(str(folder/'context_help.png'));modal.accept()
        QC.QTimer.singleShot(250,inspect_help);peak.context_help.click()
        data=database_records(project,[dict(dataset=dataset['id'])]);analysis=ResultAnalysisDialog(data,project,'合成统计工作流','压力',peak);dialogs.append(analysis)
        selection_root=analysis.selector.tree.topLevelItem(0);assert selection_root.isExpanded() and all(not selection_root.child(i).isExpanded() for i in range(selection_root.childCount()))
        assert not analysis.selector.selection_panel.isVisible() and not analysis.selected_records()
        screenshot(analysis,'peak_filter_pending')
        analysis.intensity_enabled.setChecked(True);analysis.intensity_threshold.setValue(2);analysis.confirm_filters();assert len(analysis.selected_records())==6
        assert not peak.state['intensity_filter']['enabled'] and len(database_records(project))==12
        analysis.intensity_comparison.setCurrentIndex(analysis.intensity_comparison.findData('between'));analysis.intensity_upper.setValue(3);analysis.confirm_filters();screenshot(analysis,'range_filter')
        analysis.intensity_enabled.setChecked(False);analysis.confirm_filters();assert len(analysis.selected_records())==12
        analysis.selector.selection_panel.show();settle()
        assert analysis.selector.tree.mapTo(analysis,QC.QPoint(0,analysis.selector.tree.height())).y()<=analysis.selector.clear_button.mapTo(analysis,QC.QPoint(0,0)).y()
        screenshot(analysis,'statistics_selection')
        analysis.selector.mode.setCurrentIndex(analysis.selector.mode.findData('regex'));analysis.selector.pattern.setText('B0[0-9]');analysis.confirm_filters();analysis.group_name.setText('区域 A');analysis.weighted.setChecked(True)
        analysis.selector.set_checked([r['record_id'] for r in analysis.records if r['project']=='000207']);analysis.add_statistical_group()
        for sub in ('000215','000229'):
            analysis.selector.set_checked([r['record_id'] for r in analysis.records if r['project']==sub]);analysis.append_to_statistical_group()
        assert len(analysis.statistical_groups[0]['summary_rows'])==3
        assert abs(analysis.statistical_groups[0]['summary_rows'][0]['峰位_均值']-109.5)<1e-10
        analysis.selector.pattern.setText('.*-O');assert analysis.filter_pending and len(analysis.selector.visible_ids)==6;analysis.confirm_filters();analysis.group_name.setText('区域 B');analysis.weighted.setChecked(False)
        for i,sub in enumerate(('000207','000215','000229')):
            analysis.selector.set_checked([r['record_id'] for r in analysis.records if r['project']==sub])
            (analysis.add_statistical_group if i==0 else analysis.append_to_statistical_group)()
            if i==0:assert analysis.group_name.text()=='统计组 3'
        assert not analysis.plot_is_active() and not analysis.has_plot
        analysis.groups_table.setCurrentCell(0,1);analysis.detail_table.selectRow(2);analysis.move_result(-1);assert [r['X'] for r in analysis._detail_rows]==[40,120,71];analysis.undo_groups()
        analysis.groups_table.setCurrentCell(0,1);assert analysis.detail_table.rowCount()==3
        screenshot(analysis,'statistics_details')
        screenshot(analysis,'statistics_groups');analysis.control_tabs.setCurrentIndex(1);analysis.plot_kind.setCurrentIndex(2);analysis.plot_summary();screenshot(analysis,'statistics_plot')
        assert analysis.tables.cornerWidget(QC.Qt.TopRightCorner) is analysis.plot_button and analysis.plot_button.isChecked()
        assert not analysis.detail_table.isVisible() and not analysis.result_order_controls.isVisible() and not hasattr(analysis,'result_split')
        assert analysis.plot_view.height()>=analysis.tables.height()-analysis.tables.tabBar().height()-8
        assert analysis.plot.canvas.height()>=260 and len(analysis.trend_input())==6
        assert [row['x'] for row in analysis.trend_input()].count(40)==2
        settle();before=copy.deepcopy(analysis.statistical_groups);original_limits=analysis.plot.ax.get_xlim();draws=[];cid=analysis.plot.canvas.mpl_connect('draw_event',lambda event:draws.append(1))
        selection_root.setCheckState(0,QC.Qt.Unchecked);settle(90);assert not draws and analysis.statistical_groups==before and analysis.plot.ax.get_xlim()==original_limits
        analysis.plot.canvas.mpl_disconnect(cid);analysis.selector.set_checked([r['record_id'] for r in analysis.records])
        analysis.control_tabs.setCurrentIndex(0);analysis.controls_scroll.ensureWidgetVisible(analysis.groups_table);settle()
        analysis.groups_table.setCurrentCell(1,1);analysis.detail_table.selectRow(0);analysis.restore_statistical_group();assert analysis.editing_group_id==analysis.statistical_groups[1]['id'] and analysis.update_group_button.isEnabled()
        following=next(control for control in analysis.control_tabs.widget(0).findChildren(QW.QPushButton) if control.text().startswith('载入所选'))
        assert analysis.groups_table.mapTo(analysis,QC.QPoint(0,analysis.groups_table.height())).y()<=following.mapTo(analysis,QC.QPoint(0,0)).y()
        analysis.controls_scroll.ensureWidgetVisible(analysis.groups_table);settle();analysis.grab().save(str(folder/'statistics_update_target.png'))
        analysis.groups_table.selectRow(1);analysis.groups_table.setFocus();QTest.keyClick(analysis.groups_table,QC.Qt.Key_Delete);assert len(analysis.statistical_groups)==1
        QTest.keyClick(analysis.groups_table,QC.Qt.Key_Z,QC.Qt.ControlModifier);assert len(analysis.statistical_groups)==2
        QTest.keyClick(analysis.groups_table,QC.Qt.Key_Y,QC.Qt.ControlModifier);assert len(analysis.statistical_groups)==1;analysis.undo_groups()
        analysis.groups_table.selectAll();analysis.combine_groups('统一符号系列');assert len(analysis.statistical_groups)==1 and len(analysis.statistical_groups[0]['summary_rows'])==6;analysis.undo_groups()
        analysis.control_tabs.setCurrentIndex(1);analysis.plot_kind.setCurrentIndex(1);analysis.plot_button.click();assert len(analysis.plot.ax.lines)==2 and len(analysis.plot.ax.lines[0].get_xdata())==3
        analysis.plot.toolbar._actions['edit_plot'].trigger();settle();editor=analysis.appearance_dialog;dialogs.append(editor)
        editor.marker.setCurrentIndex(editor.marker.findData('D'));editor.color.setText('#2864AE');editor.legend_font.setValue(10);editor.kind.setCurrentIndex(4);editor.apply();editor.grab().save(str(folder/'plot_editor.png'));editor.close()
        analysis.plot.canvas.draw();legend=analysis.plot.ax.get_legend();bbox=legend.get_window_extent();ratio=analysis.plot.canvas.device_pixel_ratio
        start=QC.QPoint(round(bbox.x0/ratio+10),round(analysis.plot.canvas.height()-(bbox.y0+bbox.height/2)/ratio));end=start+QC.QPoint(-25,-12)
        QTest.mousePress(analysis.plot.canvas,QC.Qt.LeftButton,pos=start);QTest.mouseMove(analysis.plot.canvas,end,30);QTest.mouseRelease(analysis.plot.canvas,QC.Qt.LeftButton,pos=end);settle()
        assert isinstance(analysis.plot.ax.get_legend()._loc,tuple),'Native legend dragging did not update its location'
        analysis.capture_legend_position();assert analysis.legend_options.get('position')
        assert analysis.error_source.findData('sem')==-1 and analysis.error_source.findData('hwhm')==-1
        analysis.field.setCurrentIndex(analysis.field.findData('fwhm'));assert np.allclose(sorted(analysis._plotted_errors),[3**.5]*3+[2.]*3)
        analysis.field.setCurrentIndex(analysis.field.findData('center'))
        screenshot(analysis,'editable_error_plot')
        def save_high_resolution():
            modal=app.activeModalWidget();assert isinstance(modal,FigureExportDialog);modal.format.setCurrentIndex(modal.format.findData('bmp'));modal.dpi.setValue(300);modal.figure_width.setValue(10.16);modal.figure_height.setValue(7.62);settle();modal.grab().save(str(folder/'high_resolution_export.png'))
            original=QW.QFileDialog.getSaveFileName;QW.QFileDialog.getSaveFileName=lambda *args,**kwargs:(str(folder/'native_300dpi.bmp'),'')
            try:modal.save()
            finally:QW.QFileDialog.getSaveFileName=original
        QC.QTimer.singleShot(150,save_high_resolution);analysis.plot.toolbar._actions['save_figure'].trigger()
        with Image.open(folder/'native_300dpi.bmp') as saved:assert saved.size==(1200,900)
        remembered=FigureExportDialog(analysis.plot,analysis);assert remembered.format.currentData()=='bmp' and remembered.dpi.value()==300 and remembered.preferences['directory']==str(folder);remembered.close()
        analysis.selection_section.set_expanded(False);analysis.method_section.set_expanded(False);analysis.show_plot();screenshot(analysis,'statistics_plot_only');analysis.selection_section.set_expanded(True);analysis.method_section.set_expanded(True)
        analysis.compute_trend();assert len(analysis.fits)==2
        assert abs(analysis.fits[0]['coefficients'][1]-.2)<1e-10
        analysis.save();export_analysis(analysis.snapshot(),folder)
        result=analysis.results_to_project('统计均值_再次处理');derived=database_records(project,[dict(dataset=result['id'])]);assert len(derived)==6
        second=make_statistical_group(derived,'二次统计',mode='condition');assert len(second['summary_rows'])==3
        analysis.hide();peak.reload_database();peak.tabs.setCurrentIndex(0);screenshot(peak,'derived_project')
        extra=new_data_project(project,'手动选择区域','压力','GPa');assert add_rows(project,extra['id'],[dict(dataset=dataset['id'],sub='000207',row=0)])==1
        undo_edit(project);assert not next(item for item in project.peak_projects if item['id']==extra['id'])['state']['subprojects']
        # A separate raw-curve database uses the same selection/filter interaction.
        curve_root=folder/'合成曲线_非实验数据'
        for sub in ('000207','000215'):
            for fit,shift in [('B2-001',0),('B2-007',1),('B2-009-O',2)]:
                path=curve_root/sub/fit/'curves'/'0000.csv';path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text('X,Y,fit_X,fit_Y,Peak1_Y\n'+''.join(f'{i+shift},{i+1},{10+i},{2*(i+1)},{i+1}\n' for i in range(5)),encoding='utf-8-sig')
        raw=RawSumDialog(project,window);dialogs.append(raw);raw.root_path.setText(str(curve_root));raw.folder_exclude.setText('*-O');raw.scan()
        import time
        deadline=time.monotonic()+20
        while raw.worker.isRunning() and time.monotonic()<deadline:settle(40)
        settle();assert len(raw.external_entries)==4
        raw.scope_mode.setCurrentIndex(raw.scope_mode.findData('sub'));raw.compute()
        assert raw.round_x.isChecked() and raw.decimals.value()==4
        columns=CurveColumnsDialog(read_curve_frame(next(curve_root.glob('*/*/curves/*.csv')).read_bytes()),parent=raw);dialogs.append(columns);columns.show();settle();columns.grab().save(str(folder/'raw_columns.png'));columns.close()
        assert len(raw.candidates)==2 and raw.candidates[0]['x'].tolist()==[0,1,2,3,4,5] and raw.candidates[0]['y'].tolist()==[1,3,5,7,9,5]
        screenshot(raw,'raw_sum_union');raw.grid_mode.setCurrentIndex(raw.grid_mode.findData('linear'));raw.grid_step.setValue(.5);raw.x_range_mode.setCurrentIndex(raw.x_range_mode.findData('overlap'));raw.compute();assert raw.candidates[0]['x'].tolist()==[1,1.5,2,2.5,3,3.5,4]
        raw.findChild(QW.QScrollArea,'rawSumControls').ensureWidgetVisible(raw.decimals);settle();raw.grab().save(str(folder/'raw_sum_alignment.png'))
        raw.crop_min.setValue(1.5);raw.crop_max.setValue(3.5);raw.crop_results();screenshot(raw,'raw_sum_crop');summed=raw.commit_result();assert len(summed)==2 and len(summed[0].steps)==2
        assert summed[0].data.x.tolist()==[1.5,2,2.5,3,3.5] and summed[0].data.y.tolist()==[4,5,6,7,8]
        from .shared_data import project_tables
        assert any(item['id']=='spectrum:'+summed[0].id for item in project_tables(project));raw.close()
        filename=folder/'完整层级统计.spectra';project.save(filename);restored=Project.load(filename)
        assert len(restored.peak_projects)==len(project.peak_projects) and restored.settings['statistical_group_workspaces']['合成统计工作流']['groups']
        assert restored.spectrum(summed[0].id).data.y.tolist()==[4,5,6,7,8] and restored.sources
        report.update(full_area_chart_tab=True,chart_entry_top_right=True,update_target_highlight=True,statistics_table_no_overlap=True,raw_curves_fixed_hierarchy=True,raw_sum_group_scope=True,raw_sum_union_zero_fill=True,raw_sum_uniform_interpolation=True,raw_sum_crop_preserved=True,raw_sum_shared_and_embedded=True)
        report.update(success=True,device_pixel_ratio=window.devicePixelRatioF(),hierarchy_default_collapsed=True,folder_counts=True,delete_undo=True,cross_project_copy=True,numeric_first_click_replaces=True,wheel_guard=True,range_filter=True,data_types_share_csv=True,context_help=True,independent_statistics_groups=True,same_x_multiple_points=True,weighted_mean=True,separate_trends=True,statistics_to_new_project=True,second_stage_statistics=True,embedded_roundtrip=True,white_chart_min_height=analysis.plot.canvas.height(),collection_unfiltered=True,filter_confirmation=True,selection_actions_no_overlap=True,lazy_collapsible_plot=True,editable_result_order=True,project_export_preferences=True,selection_no_plotting=True,statistics_append_series=True,groups_delete_undo_redo=True,merge_series=True,editable_styles=True,native_legend_drag=True,parameter_specific_sd=True,toolbar_bmp_300dpi_pixels=[1200,900])
    except Exception:report['error']=traceback.format_exc()
    finally:
        for dialog in reversed(dialogs):
            if hasattr(dialog,'capture_saved_state'):dialog.sync_state();dialog.persist_state();dialog.capture_saved_state()
            dialog.close()
        (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');window.dirty=False;window.close();app.exit(0 if report['success'] else 1)
