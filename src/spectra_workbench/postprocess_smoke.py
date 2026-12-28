import json
import sys
import traceback
import numpy as np
from PyQt5 import QtCore as QC
from matplotlib.backend_bases import MouseEvent
from .analysis_dialog import ResultAnalysisDialog
from .widgets import PlotWidget
from .demo import make_demo
from .core import Project,uid
from .dataio import export_project


def verify_postprocess(app,window,runtime):
    folder=runtime/'postprocess_verification';folder.mkdir(parents=True,exist_ok=True)
    report=dict(success=False,frozen_executable=bool(getattr(sys,'frozen',False)))
    def settle():
        loop=QC.QEventLoop();QC.QTimer.singleShot(400,loop.quit);loop.exec_()
    try:
        window.showMaximized();settle();window.plot.canvas.draw()
        renderer=window.plot.canvas.get_renderer()
        boxes=[text.get_window_extent(renderer) for text in window.plot._message]
        assert boxes[0].y0>boxes[1].y1 and boxes[1].y0>boxes[2].y1
        assert window.plot.figure.get_facecolor()==(1.,1.,1.,1.)
        window.grab().save(str(folder/'welcome_dark.png'))
        window.project=make_demo();window.reset_workspace();settle()
        window.grab().save(str(folder/'main_dark.png'))
        navigation=PlotWidget();navigation.setWindowTitle('合成缩放测试');navigation.resize(900,650)
        navigation.ax.plot([0,10],[0,100]);navigation.show();settle();navigation.canvas.draw()
        navigation.zoom_direction.setCurrentIndex(1);navigation.toolbar.zoom()
        a=navigation.ax.transData.transform((2,10));b=navigation.ax.transData.transform((4,90))
        navigation.toolbar.press_zoom(MouseEvent('button_press_event',navigation.canvas,*a,button=1))
        navigation.toolbar.drag_zoom(MouseEvent('motion_notify_event',navigation.canvas,*b,button=1))
        navigation.toolbar.release_zoom(MouseEvent('button_release_event',navigation.canvas,*b,button=1))
        assert np.allclose(navigation.ax.get_xlim(),[2,4],atol=.04)
        assert navigation.ax.get_ylim()[0]>10 and navigation.ax.get_ylim()[1]<50
        navigation.grab().save(str(folder/'axis_navigation.png'))
        navigation.ax.set_ylim(20,30);navigation.adapt('x');assert navigation.ax.get_ylim()==(20,30)
        assert navigation.ax.get_xlim()[0]>1 and navigation.ax.get_xlim()[1]<4
        navigation.reset_all();assert navigation.ax.get_xlim()[0]<0 and navigation.ax.get_xlim()[1]>10
        navigation.close()
        data=[]
        for i in range(8):
            for h,delta in [(1,0),(3,2)]:
                data.append(dict(group='合成示例',project='项目'+str(i+1),peak='峰1',x=i,sequence=i+1,unit='GPa',center=10+2*i+delta,fwhm=1+.1*i,height=h,area=10*h,source='合成记录'))
        dialog=ResultAnalysisDialog(data,window.project,'合成统计验证','压力',window)
        dialog.confirm_filters()
        assert not dialog.weighted.isChecked() and not dialog.weight.isEnabled()
        dialog.showMaximized();settle();dialog.weighted.setChecked(True);dialog.source.setCurrentIndex(1);dialog.breaks.setText('4')
        dialog.compute_trend();settle()
        assert len(dialog.fits)==2 and np.allclose(dialog.fits[0]['coefficients'],[11.5,2])
        dialog.grab().save(str(folder/'weighted_trend.png'))
        dialog.tables.setCurrentWidget(dialog.stat_table);settle();dialog.grab().save(str(folder/'weighted_statistics.png'))
        dialog.save();dialog.close()
        target=folder/'statistics_roundtrip.spectra';window.project.save(target)
        restored=Project.load(target);assert restored.analyses[-1]['kind']=='result_analysis'
        assert restored.analyses[-1]['settings']['weighted']
        export_project(restored,folder/('export_'+uid()))
        report.update(success=True,welcome_no_overlap=True,dark_ui_white_plot=True,box_x_zoom_auto_y=True,
                      fixed_y_auto_x=True,global_reset=True,weighted_centroid=True,piecewise_fit=True,project_roundtrip=True,analysis_csv_export=True)
    except Exception:
        report['error']=traceback.format_exc()
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    window.dirty=False;window.close();app.exit(0 if report['success'] else 1)
