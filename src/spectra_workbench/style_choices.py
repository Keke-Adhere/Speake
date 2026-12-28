"""Compact style controls with separately centred vector samples and labels."""
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW


def sample_icon(kind):
    wide=kind in ('solid','dashed','dotted','dashdot')
    pix=QG.QPixmap(176 if wide else 60,44);pix.setDevicePixelRatio(2.);pix.fill(QC.Qt.transparent)
    painter=QG.QPainter(pix);painter.setRenderHint(QG.QPainter.Antialiasing)
    color=QG.QColor('#e6e7e6');pen=QG.QPen(color,1.7);painter.setPen(pen)
    if wide:
        pen.setStyle(dict(solid=QC.Qt.SolidLine,dashed=QC.Qt.DashLine,dotted=QC.Qt.DotLine,dashdot=QC.Qt.DashDotLine)[kind]);painter.setPen(pen);painter.drawLine(4,11,84,11)
    elif kind in ('curve','straight'):
        path=QG.QPainterPath();path.moveTo(3,17)
        if kind=='curve':path.cubicTo(26,20,3,2,27,5)
        else:path.lineTo(27,5)
        painter.drawPath(path)
    else:
        painter.setBrush(QC.Qt.NoBrush if kind=='open' else color)
        if kind in ('o','open'):painter.drawEllipse(QC.QRectF(10,6,10,10))
        elif kind=='s':painter.drawRect(QC.QRectF(10,6,10,10))
        elif kind=='D':painter.drawPolygon(QG.QPolygonF([QC.QPointF(15,4),QC.QPointF(22,11),QC.QPointF(15,18),QC.QPointF(8,11)]))
    painter.end();return QG.QIcon(pix)


class StyleChoice(QW.QComboBox):
    def __init__(self,choices,sample_only=False,parent=None):
        super().__init__(parent);self.sample_only=sample_only
        self.setFixedWidth(156);self.setMinimumHeight(30);self.setIconSize(QC.QSize(88 if sample_only else 30,22))
        for label,key,kind in choices:
            self.addItem(sample_icon(kind),label,key);self.setItemData(self.count()-1,label,QC.Qt.ToolTipRole)
        self.setItemDelegate(StyleChoiceDelegate(self))

    def paint_choice(self,painter,rect,icon,text,palette,selected=False,enabled=True):
        color=palette.color(QG.QPalette.Active if enabled else QG.QPalette.Disabled,QG.QPalette.HighlightedText if selected else QG.QPalette.Text)
        painter.setPen(color)
        if self.sample_only:icon.paint(painter,rect.adjusted(8,2,-8,-2),QC.Qt.AlignCenter)
        else:
            icon_rect=QC.QRect(rect.left()+2,rect.top(),32,rect.height())
            icon.paint(painter,icon_rect,QC.Qt.AlignCenter)
            painter.drawText(rect.adjusted(36,0,-3,0),QC.Qt.AlignCenter,text)

    def paintEvent(self,event):
        painter=QG.QPainter(self);option=QW.QStyleOptionComboBox();self.initStyleOption(option)
        self.style().drawComplexControl(QW.QStyle.CC_ComboBox,option,painter,self)
        rect=self.style().subControlRect(QW.QStyle.CC_ComboBox,option,QW.QStyle.SC_ComboBoxEditField,self)
        self.paint_choice(painter,rect,self.itemIcon(self.currentIndex()),self.currentText(),self.palette(),enabled=self.isEnabled())


class StyleChoiceDelegate(QW.QStyledItemDelegate):
    def __init__(self,combo):super().__init__(combo);self.combo=combo
    def sizeHint(self,option,index):return QC.QSize(self.combo.width(),30)
    def paint(self,painter,option,index):
        opt=QW.QStyleOptionViewItem(option);self.initStyleOption(opt,index);icon=opt.icon;text=opt.text;opt.icon=QG.QIcon();opt.text=''
        style=opt.widget.style() if opt.widget else QW.QApplication.style();style.drawControl(QW.QStyle.CE_ItemViewItem,opt,painter,opt.widget)
        painter.save();self.combo.paint_choice(painter,opt.rect.adjusted(3,0,-3,0),icon,text,opt.palette,bool(opt.state&QW.QStyle.State_Selected),bool(opt.state&QW.QStyle.State_Enabled));painter.restore()
