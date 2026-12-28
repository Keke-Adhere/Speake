"""Native screen and scientific workflow checks using explicitly synthetic data."""
import copy
import json
import os
import sys
import time
import traceback
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from .core import Project,bm_pressure
from .demo import make_demo
from .dioptas_data import scan_dioptas
from .dioptas_module import DioptasDialog
from .project_data_dialog import ProjectDataDialog
from .widgets import PlotWidget,AnalysisDialog
from .baseline_dialog import BaselineDialog
from .analysis_dialog import ResultAnalysisDialog
from .result_analysis import dioptas_records


def verify_shared(app,window,runtime):
    folder=runtime/('shared_verification_'+os.environ.get('QT_SCALE_FACTOR','1'));folder.mkdir(parents=True,exist_ok=True)
    report=dict(success=False,frozen_executable=bool(getattr(sys,'frozen',False)),plots={});dialogs=[]
    def settle(ms=250):
        loop=QC.QEventLoop();QC.QTimer.singleShot(ms,loop.quit);loop.exec_()
    def inspect(dialog,plot,name):
        dialog.showMaximized();settle();plot.canvas.draw();area=plot._plot_view
        assert plot.canvas.height()>=plot.canvas.minimumHeight()>=260,(name,plot.canvas.size())
        start=area.toolbar.pos();bar=area.verticalScrollBar();bar.setValue(bar.maximum());settle()
        assert area.toolbar.pos()==start and area.toolbar.isVisible()
        assert area.viewport().height()>100
        report['plots'][name]=dict(canvas=[plot.canvas.width(),plot.canvas.height()],viewport=[area.viewport().width(),area.viewport().height()],scroll_max=bar.maximum())
        bar.setValue(0);settle();dialog.grab().save(str(folder/(name+'.png')))
    try:
        window.showMaximized();settle();window.grab().save(str(folder/'welcome_dark.png'));window.project=make_demo();window.reset_workspace();settle()
        window.tabs.setCurrentIndex(1);window.set_mode('peak');inspect(window,window.plot,'stack_fit')
        report.update(device_pixel_ratio=window.devicePixelRatioF(),screen=[window.screen().availableGeometry().width(),window.screen().availableGeometry().height()])
        assert window.edit_button.menu() and window.display_button.menu() and window.help_button.menu()
        window.grab().save(str(folder/'main_menus.png'))
        menu=window.edit_button.menu();menu.popup(window.edit_button.mapToGlobal(window.edit_button.rect().bottomLeft()));settle()
        window.grab().save(str(folder/'edit_menu.png'));menu.close()
        from .fit_selection import FitSelectionDialog
        selection_dialog=FitSelectionDialog(window);selection_dialog.show();settle();selection_dialog.grab().save(str(folder/'fit_selection.png'));selection_dialog.close()
        for theme in ('light','slate','graphite'):
            window.display_settings.theme=theme;window.display_settings.apply();settle()
            assert window.plot.figure.get_facecolor()==(1.,1.,1.,1.)
            window.grab().save(str(folder/('theme_'+theme+'.png')))
        # Reproduce the user's 79-row Dioptas chart, with real controls above/alongside.
        data_root=folder/'合成扫描数据';volumes=np.linspace(100,86,8);pressures=bm_pressure(volumes,100,150,4.5)
        for index,volume in enumerate(volumes):
            path=data_root/f'{index:06d}'/'B01'/'峰位峰宽汇总.csv';path.parent.mkdir(parents=True,exist_ok=True)
            count=9 if index==7 else 10
            rows='\n'.join(f'{j:03d}.tif,{volume**(1/3):.14g},0.2,{80+j}' for j in range(count))
            path.write_text('图片名称,Peak1,FWHM1,Intensity1\n'+rows+'\n',encoding='utf-8-sig')
        state=scan_dioptas(data_root);state['mapping']={f'{i:06d}':float(p) for i,p in enumerate(pressures)};window.project.dioptas=state
        dioptas=DioptasDialog(window.project,window);dialogs.append(dioptas);dioptas.tabs.setCurrentIndex(0);dioptas.render_plot()
        assert '79' in dioptas.plot_message.text();dioptas.showMaximized();settle();dioptas.grab().save(str(folder/'dioptas_79_rows.png'))
        from .analysis_dialog import ResultAnalysisDialog
        from .peak_database import database_records
        rawplot=ResultAnalysisDialog(database_records(window.project),window.project,'共享原始记录','压力',dioptas);dialogs.append(rawplot);rawplot.confirm_filters();rawplot.plot_summary();inspect(rawplot,rawplot.plot,'dioptas_analysis_79_rows');rawplot.hide()
        assert not dioptas.folder_recursive.isChecked()
        dioptas.hide()
        shared=ProjectDataDialog(window.project,window,select_xy=True,target='PV');dialogs.append(shared)
        shared.column_name.setText('V');shared.expression.setText('col("Peak1") ** 3');shared.calculate();shared.showMaximized();settle()
        shared.grab().save(str(folder/'shared_column_calculation.png'));shared.preview_plot();inspect(shared,shared.plot,'shared_xy_preview')
        for control in shared.findChildren(QW.QPushButton):
            if control.isVisible():assert control.height()>=control.sizeHint().height(),(control.text(),control.height(),control.sizeHint().height())
        shared.use_xy();selection=shared.selection
        pv=AnalysisDialog(window.project,'PV',window);dialogs.append(pv);pv.load_values(selection['values'],selection);pv.v0.setValue(100);pv.fit()
        assert abs(pv.result['params']['B0']-150)<1e-5 and abs(pv.result['params']['Bprime']-4.5)<1e-5
        inspect(pv,pv.plot,'pv_from_shared');pv.commit()
        generic=AnalysisDialog(window.project,'polynomial',window);dialogs.append(generic);generic.load_values([[x,4+3*x] for x in range(8)],selection);generic.fit()
        assert np.allclose(generic.result['coefficients_ascending'],[4,3]);inspect(generic,generic.plot,'generic_from_shared');generic.commit()
        baseline=BaselineDialog(window.project.active_spectra()[:2],window.project,window);dialogs.append(baseline);inspect(baseline,baseline.plot,'baseline_dual_chart');baseline.hide()
        stats=ResultAnalysisDialog(dioptas_records(state),window.project,'合成 Dioptas 验证','压力',window);dialogs.append(stats);stats.confirm_filters();stats.compute_trend();inspect(stats,stats.plot,'statistics_trend');stats.hide()
        # Modal plot windows use the same viewport, including their paired axes.
        def check_modal(name):
            def verify():
                dialog=app.activeModalWidget()
                try:inspect(dialog,dialog.findChild(PlotWidget),name)
                except Exception:report['modal_error']=traceback.format_exc()
                finally:dialog.reject()
            QC.QTimer.singleShot(250,verify)
        window.select_spectrum(window.project.spectra[0].id)
        check_modal('fit_diagnostic');window.fit_diagnostic();check_modal('track_comparison');window.track_comparison()
        assert 'modal_error' not in report,report.get('modal_error')
        # Stacked selected spectra + selected trajectory; all other metadata and track nodes fixed.
        selected=window.project.spectra[:2];excluded=window.project.spectra[2];snapshot=copy.deepcopy(excluded.metadata)
        window.refresh_tree(checked=[s.id for s in selected]);window.scope.setCurrentIndex(2)
        window.fit_track_ids=[window.project.tracks[0]['id']];window.fit_unassigned=False;window.fit_sequence.setCurrentIndex(1)
        initial_count=len(window.project.fits);window.run_fit()
        until=time.monotonic()+30
        while window.busy and time.monotonic()<until:settle(50)
        assert not window.busy and len(window.project.fits)==initial_count+2 and excluded.metadata==snapshot
        window.view_mode.setCurrentIndex(1);window.select_spectrum(selected[0].id);window.fit_current_next()
        until=time.monotonic()+30
        while window.busy and time.monotonic()<until:settle(50)
        assert not window.busy and window.current().id==selected[1].id
        window.grab().save(str(folder/'single_fit_next.png'))
        path=folder/'shared_workflow.spectra';window.path=path;window.collect_settings();window.project.save(path)
        window.save_version(folder/'shared_workflow_版本.spectra');assert window.path==path
        restored=Project.load(folder/'shared_workflow_版本.spectra')
        assert restored.tables and len(restored.tables[-1]['steps'])==2 and restored.settings['fit_sequence']==1
        report.update(success=True,menus=True,three_themes_white_plot=True,all_plot_viewports=True,dioptas_79_rows=True,internal_column_to_pv=True,internal_to_generic=True,stack_selection_protected=True,sequential_fit=True,single_fit_next=True,version_snapshot=True,embedded_steps_roundtrip=True)
    except Exception:report['error']=traceback.format_exc()
    finally:
        for dialog in reversed(dialogs):
            if hasattr(dialog,'capture_saved_state'):dialog.sync_state();dialog.persist_state();dialog.capture_saved_state()
            dialog.close()
        (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window.dirty=False;window.close();app.exit(0 if report['success'] else 1)
