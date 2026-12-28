from PyQt5 import QtCore as QC, QtWidgets as QW
from spectra_workbench.ui_layout import auto_scale, AdaptiveDialog, fit_window


def test_auto_scale_uses_logical_screen_size():
    assert auto_scale(QC.QRect(0,0,960,540)) == .8
    assert auto_scale(QC.QRect(0,0,1280,720)) == .9
    assert auto_scale(QC.QRect(0,0,1920,1080)) == 1.


def test_long_dialog_can_reach_bottom_action():
    app = QW.QApplication.instance() or QW.QApplication([])
    dialog = AdaptiveDialog()
    dialog.setMinimumSize(1000,900)
    layout = QW.QVBoxLayout(dialog)
    for i in range(25): layout.addWidget(QW.QPushButton('操作 '+str(i)))
    last = QW.QPushButton('保存项目');layout.addWidget(last)
    dialog.show();app.processEvents()
    dialog.resize(640,400);app.processEvents()
    scroll=dialog.content_scroll
    assert dialog.height() == 400
    assert scroll.verticalScrollBar().maximum() > 0
    scroll.ensureWidgetVisible(last);app.processEvents()
    assert scroll.viewport().rect().contains(last.mapTo(scroll.viewport(),last.rect().center()))
    dialog.close()


def test_screen_fit_does_not_invoke_plot_mouse_move_handler():
    app = QW.QApplication.instance() or QW.QApplication([])
    class PlotDialog(AdaptiveDialog):
        def move(self, event):
            raise AssertionError('Mouse motion handler is not window movement')
    dialog=PlotDialog()
    fit_window(dialog)
    assert dialog.width() <= app.primaryScreen().availableGeometry().width()
