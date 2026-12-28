"""Packaged, native Qt layout verification at configurable Windows DPI."""
import json
import os
import sys
import traceback
from PyQt5 import QtCore as QC, QtWidgets as QW
from .core import Project
from .dioptas_module import DioptasDialog


def verify_layout(app, window, runtime):
    folder = runtime / ('layout_verification_'+os.environ.get('QT_SCALE_FACTOR', '1'))
    folder.mkdir(parents=True, exist_ok=True)
    report = dict(success=False, frozen_executable=bool(getattr(sys, 'frozen', False)))
    def settle():
        loop = QC.QEventLoop()
        QC.QTimer.singleShot(500, loop.quit)
        loop.exec_()
    try:
        window.showMaximized(); settle()
        screen = window.screen().availableGeometry()
        report.update(screen=[screen.width(), screen.height()],
                      window=[window.width(), window.height()],
                      automatic_scale=window.display_settings.factor,
                      device_pixel_ratio=window.devicePixelRatioF())
        assert window.width() <= screen.width() and window.height() <= screen.height()
        assert window.isMaximized() and window.width() >= screen.width()-2
        assert window.edit_button.isVisible() and window.display_button.isVisible() and window.help_button.isVisible()
        assert window.tabs.width() > 150 and window.data_scroll.width() > 100
        if screen.width() >= 960 and screen.height() >= 510:
            assert window.workspace_scroll.verticalScrollBar().maximum() == 0
            assert window.workspace_scroll.horizontalScrollBar().maximum() == 0
            assert window.plot.canvas.height() >= 160
        window.grab().save(str(folder/'main_maximized.png'))
        # Each processing panel has a usable viewport and can reach its final control.
        for i in range(window.tabs.count()):
            window.tabs.setCurrentIndex(i); app.processEvents()
            scroll = window.tabs.widget(i)
            bar = scroll.verticalScrollBar(); bar.setValue(bar.maximum())
            app.processEvents(); assert bar.value() == bar.maximum()
            assert scroll.viewport().height() > 50
        window.grab().save(str(folder/'main_controls_bottom.png'))
        dialog = DioptasDialog(Project(), window); dialog.show(); app.processEvents()
        assert dialog.width() <= screen.width() and dialog.height() <= screen.height()
        dialog.showMaximized(); settle()
        assert dialog.width() <= screen.width() and dialog.height() <= screen.height()
        assert dialog.isMaximized() and dialog.width() >= screen.width()-2
        scroll = dialog.controls_scroll
        save = dialog.save_project_button
        scroll.ensureWidgetVisible(save); app.processEvents()
        point = save.mapTo(scroll.viewport(), save.rect().center())
        assert scroll.viewport().rect().contains(point), (point.x(), point.y())
        window_size = [dialog.width(), dialog.height()]
        dialog.grab().save(str(folder/'dioptas_bottom.png'))
        dialog.close()
        old_mode = window.display_settings.mode
        window.display_settings.mode = 125; window.display_settings.apply(); app.processEvents()
        assert window.width() <= screen.width() and window.height() <= screen.height()
        window.display_settings.mode = old_mode; window.display_settings.apply()
        report.update(success=True, dioptas_size=window_size, bottom_save_reachable=True,
                      processing_panels_scroll=True, large_font_window_fits=True)
    except Exception:
        report['error'] = traceback.format_exc()
    (folder/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    window.dirty=False; window.close(); app.exit(0 if report['success'] else 1)
