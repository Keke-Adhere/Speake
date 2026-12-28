import json
import traceback
import sys
import time
from pathlib import Path
from .core import Project
from .dataio import export_project
from .dioptas_module import DioptasDialog
from .baseline_dialog import BaselineDialog

def smoke(app,window,runtime):
    report={'version':'1.0.0','success':False,'frozen_executable':bool(getattr(sys,'frozen',False)),'executable':sys.executable}
    folder=Path(runtime)/'executable_verification';folder.mkdir(parents=True,exist_ok=True)
    try:
        window.collect_settings();window.project.save(folder/'roundtrip.spectra')
        p=Project.load(folder/'roundtrip.spectra')
        assert len(p.spectra)==15 and len(p.fits)==12 and len(p.tracks)==4
        assert window.tree.topLevelItem(0).text(0)=='合成示例 A · 升压'
        assert hasattr(window,'center_split')
        export_folder=folder/('export_'+p.id)
        export_project(p,export_folder)
        window.grab().save(str(folder/'main.png'))
        window.tabs.setCurrentIndex(1);window.set_mode('peak');app.processEvents()
        window.grab().save(str(folder/'fitting.png'))
        baseline=BaselineDialog([window.current()],window.project,window)
        baseline.show();app.processEvents();baseline.grab().save(str(folder/'manual_baseline.png'));baseline.reject()
        window.tabs.setCurrentIndex(2);app.processEvents();window.grab().save(str(folder/'tracking.png'))
        window.facet_figure().savefig(folder/'facets.png',dpi=110)
        # Synthetic hierarchy exercises the exact second-level folder scope in the shipped UI.
        inputs=folder/'合成筛选示例_非实验数据'
        for name in ('B01','B02','B01-O','123'):
            target=inputs/'示例子项目'/name/'峰位峰宽汇总.csv';target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text('图片名称,Peak1,FWHM1,Intensity1,Peak2,FWHM2,Intensity2\n合成示例.tif,13.3,0.2,80,15,0.4,20\n',encoding='utf-8-sig')
        demo_project=Project(dioptas=dict(root=str(inputs),mapping={'示例子项目':10},x_label='示例压力',x_unit='GPa'))
        d=DioptasDialog(demo_project,window);d.show();app.processEvents()
        d.folder_mode.setCurrentIndex(d.folder_mode.findData('regex'));d.folder_pattern.setText('B0[0-9]')
        def wait_scan():
            until=time.monotonic()+30
            while d.scanning and time.monotonic()<until:
                app.processEvents();d.worker.wait(10)
            assert not d.scanning
            d.worker.wait(3000);app.processEvents()
        d.preview_folders();wait_scan()
        assert d.folder_table.rowCount()==4 and not d.state.get('subprojects')
        d.scan();wait_scan()
        assert len(d.state['subprojects'][0]['rows'])==2
        assert {s['path'].split('\\')[-2] for s in d.state['subprojects'][0]['source_files']}=={'B01','B02'}
        d.save_to_project();demo_project.save(folder/'folder_filter_roundtrip.spectra')
        assert Project.load(folder/'folder_filter_roundtrip.spectra').dioptas['folder_filter']['mode']=='regex'
        d.tabs.setCurrentIndex(d.folder_tab_index);app.processEvents();d.grab().save(str(folder/'folder_filter.png'))
        d.tabs.setCurrentIndex(0);app.processEvents();d.grab().save(str(folder/'dioptas.png'))
        assert not hasattr(d,'intensity_enabled') and d.tabs.count()==3
        from .analysis_dialog import ResultAnalysisDialog
        from .peak_database import database_records
        a=ResultAnalysisDialog(database_records(demo_project),demo_project,'峰筛选验证',parent=d);a.intensity_enabled.setChecked(True);a.intensity_threshold.setValue(50);a.confirm_filters()
        assert len(a.selected_records())==2
        app.processEvents();a.grab().save(str(folder/'intensity_filter.png'));a.close()
        d.sync_state();d.persist_state();d.capture_saved_state()
        d.close()
        report.update(success=True,spectra=len(p.spectra),fits=len(p.fits),tracks=len(p.tracks),project_roundtrip=True,csv_export=True,manual_baseline_dialog=True,folder_filter_preview_scan_roundtrip=True,intensity_filter_preview_export_roundtrip=True)
    except Exception:
        report['error']=traceback.format_exc()
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    window.dirty=False;window.close();app.exit(0 if report['success'] else 1)
