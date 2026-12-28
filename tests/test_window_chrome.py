import hashlib,json
from pathlib import Path
import pytest
from PyQt5 import QtCore as QC,QtWidgets as QW
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.window_chrome import edge_hit

@pytest.mark.parametrize('scale',[1.,1.25,1.5,1.75,2.])
def test_caption_controls_are_client_area_at_fractional_dpi(scale):
    width,height=round(1200*scale),round(700*scale);margin=round(5*scale)
    # Three rightmost title-bar controls must never be classified as resizing.
    for logical_x in (1178,1134,1090):assert edge_hit(round(logical_x*scale),round(16*scale),width,height,margin) is None
    assert edge_hit(1,1,width,height,margin)==13
    assert edge_hit(width-1,height-1,width,height,margin)==17
    assert edge_hit(width//2,1,width,height,margin)==12
    assert edge_hit(width-1,height//2,width,height,margin)==11

def test_caption_callbacks_and_bottom_right_progress():
    app=QW.QApplication.instance() or QW.QApplication([]);w=SpeakeWorkbench();w.timer.stop();w.show();w.resize(1280,800)
    def pump():
        for _ in range(4):app.processEvents()
    try:
        pump();w.caption.controls['max'].click();pump();assert w.isMaximized()
        w.caption.controls['max'].click();pump();assert not w.isMaximized()
        w.caption.controls['min'].click();pump();assert w.isMinimized()
        w.showNormal();pump()
        assert w.progress.mapTo(w,QC.QPoint()).x()>w.width()*.7
        assert w.status_text.mapTo(w,QC.QPoint()).x()<w.progress.mapTo(w,QC.QPoint()).x()
        for key,label in [('min','最小化'),('max','最大化 / 还原'),('close','关闭')]:assert w.caption.controls[key].accessibleName()==label
        w.dirty=False;w.caption.controls['close'].click();pump();assert not w.isVisible()
    finally:w.dirty=False;w.close()

def test_approved_master_is_unchanged_and_icon_has_native_sizes():
    from PIL import Image
    assets=Path(__file__).resolve().parents[1]/'src'/'spectra_workbench'/'assets'
    assert hashlib.sha256((assets/'speake.png').read_bytes()).hexdigest()=='00e16a2b3b06cf50fb69f0c2c787dee66e22651a045df59b470977d784bf0907'
    with Image.open(assets/'speake.ico') as image:assert {(s,s) for s in (16,20,24,32,40,48,64,128,256)}<=image.ico.sizes()
    bounds=json.loads((assets/'speake-icon-bounds.json').read_text(encoding='utf-8'))
    assert bounds['colors_and_lines_unchanged']
