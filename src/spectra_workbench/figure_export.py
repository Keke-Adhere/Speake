"""One explicit publication-resolution export path, including toolbar saves."""
from io import BytesIO
from pathlib import Path
from PyQt5 import QtCore as QC,QtWidgets as QW
from .ui_layout import AdaptiveDialog

FORMATS={'png':'PNG 无损位图','tiff':'TIFF 无损位图','bmp':'BMP 无损位图','jpg':'JPEG','pdf':'PDF 矢量图','svg':'SVG 矢量图'}


def save_figure(figure,path,dpi=600,width_cm=18,height_cm=13):
    from PIL import Image
    path=Path(path);suffix=path.suffix.lower().lstrip('.')
    if suffix=='jpeg':suffix='jpg'
    if suffix=='tif':suffix='tiff'
    if suffix not in FORMATS:raise ValueError('请选择 PNG、TIFF、BMP、JPEG、PDF 或 SVG。')
    if not (72<=dpi<=2400 and 3<=width_cm<=100 and 3<=height_cm<=100):raise ValueError('导出尺寸或分辨率超出范围。')
    if width_cm/2.54*height_cm/2.54*dpi*dpi>100_000_000:raise ValueError('位图超过一亿像素，请降低尺寸或 DPI。')
    original=figure.get_size_inches().copy()
    try:
        figure.set_size_inches(width_cm/2.54,height_cm/2.54,forward=False)
        if suffix in ('bmp','jpg'):
            buffer=BytesIO();figure.savefig(buffer,format='png',dpi=dpi,facecolor='white')
            buffer.seek(0)
            with Image.open(buffer) as image:
                image=image.convert('RGB');image.save(path,format='BMP' if suffix=='bmp' else 'JPEG',dpi=(dpi,dpi),**({'quality':98,'subsampling':0} if suffix=='jpg' else {}))
        else:figure.savefig(path,format=suffix,dpi=dpi,facecolor='white')
    finally:figure.set_size_inches(original,forward=False);figure.canvas.draw_idle()


class FigureExportDialog(AdaptiveDialog):
    def __init__(self,plot,parent=None):
        super().__init__(parent or plot);self.plot=plot;self.setWindowTitle('高清导出图形');self.resize(450,360)
        self.project=None;node=parent or plot
        while node is not None:
            if hasattr(node,'project'):self.project=node.project;break
            node=node.parentWidget()
        self.preferences=dict(self.project.settings.get('figure_export',{})) if self.project else dict(getattr(plot,'export_preferences',{}))
        root=QW.QVBoxLayout(self);form=QW.QFormLayout();self.format=QW.QComboBox()
        for key,label in FORMATS.items():self.format.addItem(label,key)
        self.format.setCurrentIndex(max(0,self.format.findData(self.preferences.get('format','png'))))
        self.dpi=QW.QSpinBox();self.dpi.setRange(72,2400);self.dpi.setValue(self.preferences.get('dpi',600));self.dpi.setFixedWidth(100)
        self.figure_width=QW.QDoubleSpinBox();self.figure_width.setRange(3,100);self.figure_width.setValue(18);self.figure_width.setSuffix(' cm')
        self.figure_height=QW.QDoubleSpinBox();self.figure_height.setRange(3,100);self.figure_height.setValue(13);self.figure_height.setSuffix(' cm')
        self.figure_width.setValue(self.preferences.get('width_cm',18));self.figure_height.setValue(self.preferences.get('height_cm',13))
        dpi_row=QW.QWidget();dpi_layout=QW.QHBoxLayout(dpi_row);dpi_layout.setContentsMargins(0,0,0,0);dpi_layout.addWidget(self.dpi);dpi_layout.addWidget(QW.QLabel('DPI'));dpi_layout.addStretch()
        for label,control in [('文件格式',self.format),('分辨率',dpi_row),('图宽',self.figure_width),('图高',self.figure_height)]:form.addRow(label,control)
        root.addLayout(form);self.info=QW.QLabel();self.info.setWordWrap(True);root.addWidget(self.info)
        note=QW.QLabel('PNG、TIFF、BMP 均可无损保存；清晰度由像素尺寸和 DPI 决定。PDF / SVG 可缩放，适合后续排版。保存整个画布，不截取屏幕。');note.setWordWrap(True);root.addWidget(note)
        controls=QW.QDialogButtonBox(QW.QDialogButtonBox.Save|QW.QDialogButtonBox.Cancel);controls.accepted.connect(self.save);controls.rejected.connect(self.reject);root.addWidget(controls)
        for widget in (self.figure_width,self.figure_height,self.dpi):widget.valueChanged.connect(self.update_info)
        self.format.currentIndexChanged.connect(self.update_info);self.update_info()
    def update_info(self,*args):
        raster=self.format.currentData() not in ('pdf','svg');self.dpi.setEnabled(raster)
        self.info.setText(f'像素尺寸约 {round(self.figure_width.value()/2.54*self.dpi.value())} × {round(self.figure_height.value()/2.54*self.dpi.value())}' if raster else '矢量输出：线条与文字不受屏幕分辨率限制。')
    def save(self):
        suffix=self.format.currentData();directory=self.preferences.get('directory','');default=str(Path(directory)/('统计图.'+suffix))
        path,_=QW.QFileDialog.getSaveFileName(self,'保存高清图形',default,FORMATS[suffix]+' (*.'+suffix+')')
        if not path:return
        if not Path(path).suffix:path+='.'+suffix
        try:save_figure(self.plot.figure,path,self.dpi.value(),self.figure_width.value(),self.figure_height.value())
        except Exception as error:QW.QMessageBox.warning(self,'导出未完成',str(error));return
        self.preferences=dict(format=Path(path).suffix.lower().lstrip('.'),dpi=self.dpi.value(),width_cm=self.figure_width.value(),height_cm=self.figure_height.value(),directory=str(Path(path).resolve().parent))
        self.plot.export_preferences=dict(self.preferences)
        if self.project:
            self.project.settings['figure_export']=dict(self.preferences);self.project.record('保存图形导出偏好',**self.preferences)
            node=self.parentWidget()
            while node is not None:
                if hasattr(node,'committed'):node.committed.emit()
                if hasattr(node,'mark_dirty'):node.mark_dirty();break
                node=node.parentWidget()
        self.accept()
