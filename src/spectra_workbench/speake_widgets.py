"""Compact desktop controls, aspect-preserving canvas and nullable worksheet."""
import json
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW,QtSvg

PATHS={
 'raw':'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v13c0 4 16 4 16 0V5M4 10c0 4 16 4 16 0M4 14c0 4 16 4 16 0"/>',
 'clean':'<circle cx="3" cy="18" r="2"/><circle cx="21" cy="18" r="2"/><circle cx="12" cy="8" r="2"/><path d="m8.5 4.5 7 7m0-7-7 7" stroke-width="2"/>',
 'fit':'<path d="M2 20h2C8 20 7 4 12 4s4 16 8 16h2"/>',
 'track':'<path d="m3 18 5-9 6 4 7-8"/><circle cx="3" cy="18" r="2"/><circle cx="8" cy="9" r="2"/><circle cx="14" cy="13" r="2"/><circle cx="21" cy="5" r="2"/>',
 'plot':'<path d="M2 21h4c4 0 2-6 5-6s2 6 5 6h6M2 14h7c4 0 2-6 5-6s2 6 5 6h3M2 7h10c4 0 2-5 5-5s2 5 5 5"/>',
 'table':'<rect x="3" y="3" width="18" height="18"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
 'module':'<path d="M12 5C8 2 3 3 2 4v16c4-2 7-1 10 1 3-2 6-3 10-1V4c-2-1-6-2-10 1Zm0 0v16M5 7l4 1M15 8l4-1M5 11l4 1M15 12l4-1"/>',
 'folder':'<path d="M2 7V4h8l2 3h10v14H2Z" fill="#dfbc5d" stroke="#d8bc76"/><path d="M2 8h20v13H2Z" fill="#e9c96f" stroke="#d8bc76"/>',
 'folder_open':'<path d="M3 7V3h7l3 3h8v14H3Z" fill="#d9b14d" stroke="#d8bc76"/><path d="M1.5 9h21l-4 12h-15Z" fill="#f0d17a" stroke="#d8bc76"/>',
 'picture':'<rect x="2" y="2" width="20" height="20" rx="1" stroke="#ddd0ac"/><path d="M4 18h3c2 0 1-4 3-4s1 4 3 4h7" stroke="#69a2e5"/><path d="M4 12h6c2 0 1-4 3-4s1 4 3 4h4" stroke="#74c8aa"/><path d="M4 6h10c2 0 1-3 3-3s1 3 3 3" stroke="#e9917b"/>',
 'save':'<path d="M3 3h15l3 3v15H3Z" fill="#75a6cf" stroke="#315d87" stroke-width="2"/><path d="M7 3v7h10V3" fill="#bfd5e7" stroke="#315d87"/><rect x="7" y="14" width="10" height="7" fill="#dfeaf2" stroke="#315d87"/><path d="M14 4v4" stroke="#315d87" stroke-width="2"/>',
 'link':'<path d="M9 15l6-6M9 7l3-3a4 4 0 0 1 6 6l-3 3M15 17l-3 3a4 4 0 0 1-6-6l3-3"/>',
 'unlink':'<path d="m4 3 17 18M9 7l3-3a4 4 0 0 1 6 6l-3 3M15 17l-3 3a4 4 0 0 1-6-6l3-3"/>',
 'copy':'<path d="M8 7h11l3 3v12H8ZM4 17H2V2h11l3 3v2M18 7v4h4"/>',
 'paste':'<path d="M8 4H4v18h16V4h-4M8 2h8v5H8ZM8 12h8M8 16h8"/>',
 'delete':'<path d="m5 5 14 14M19 5 5 19" stroke="#ef8b8b" stroke-width="2.3"/>',
 'up':'<path d="M12 21V3m-7 7 7-7 7 7" stroke-width="2.8"/>',
 'down':'<path d="M12 3v18m-7-7 7 7 7-7" stroke-width="2.8"/>',
 'add_column':'<rect x="12" y="3" width="9" height="18" rx=".8"/><path d="M12 8h9m-9 4h9m-9 4h9"/><path d="M2 12h7M5.5 8.5v7" stroke="#ef6c61" stroke-width="2.3"/>',
 'error':'<path d="M12 3v18M6 3h12M6 21h12"/><circle cx="12" cy="12" r="2"/>',
 'filter':'<path d="M3 4h18l-7 9v6l-4 2v-8Z"/>',
 'settings':'<path d="M3 6h18M3 12h18M3 18h18"/><rect x="7" y="3" width="3" height="6"/><rect x="15" y="9" width="3" height="6"/><rect x="9" y="15" width="3" height="6"/>',
 'bold':'<path d="M7 3h6a5 5 0 0 1 0 9H7m0-9v18h7a5 5 0 0 0 0-9H7" stroke-width="2.6"/>',
 'superscript':'<path d="m3 11 8 10m0-10L3 21M14 4q6-5 7 1c0 3-7 4-7 7h7"/>',
 'subscript':'<path d="m3 4 8 10m0-10L3 14M14 13q6-5 7 1c0 3-7 4-7 7h7"/>',
 'greek':'<path d="M19 7c-2 7-1 13 2 12M19 9C7-3-2 24 11 20c3-1 6-8 8-13"/>',
 'font_color':'<path d="m5 18 7-15 7 15M8 12h8"/><path d="M3 22h18" stroke="#e58d75" stroke-width="3"/>',
 'fill':'<rect x="3" y="2" width="18" height="17" rx="1" fill="#d6d6d6" fill-opacity=".15"/><path d="m4 7 4-4m-4 9 9-9m-9 14 14-14m-9 15 12-12m-7 12 7-7" stroke="#c3c7cc" stroke-opacity=".22"/><path d="m8 15 4-9 4 9M9.5 12h5"/><path d="M3 22h18" stroke="#dfbd70" stroke-width="3"/>',
 'role_x':'<path d="m5 3 14 18m0-18L5 21"/>',
 'role_y':'<path d="m4 3 8 10 8-10M12 13v8"/>',
 'role_z':'<path d="M4 3h16L4 21h16"/>',
 'page':'<path d="M5 2h10l5 5v15H5ZM15 2v6h5M8 17l3-6 3 5 3-2"/>',
 'text':'<path d="M3 4h18M12 4v17M8 21h8"/>',
 'line':'<path d="m3 20 18-16"/>',
 'arrow':'<path d="M3 21 20 4M12 4h8v8"/>',
 'curve_arrow':'<path d="M3 21C3 6 17 21 20 4M13 6l7-2 1 8"/>',
 'polyline':'<path d="m2 19 6-13 7 12 7-16"/>',
 'spline':'<path d="M2 19C6 19 5 4 10 4s4 16 8 16 2-10 4-10"/>',
 'freehand':'<path d="M2 18c1-11 6-10 4-3s6 7 6-2 5-9 5-2 5 6 5-7"/>',
 'region':'<path d="M3 17C0 8 8 1 12 5s11 1 10 10-13 8-19 2Z"/>',
 'undo':'<path d="M4 9a8 8 0 1 1 2 10M4 9V3M4 9h6"/>',
 'redo':'<path d="M20 9a8 8 0 1 0-2 10M20 9V3M20 9h-6"/>',
 'plus':'<circle cx="10" cy="10" r="7"/><path d="m15 15 7 7M6 10h8M10 6v8"/>',
 'minus':'<circle cx="10" cy="10" r="7"/><path d="m15 15 7 7M6 10h8"/>',
 'curve':'<path d="M2 19c4 0 4-9 8-9s4 9 12 9M12 2v20m-3-17 3-3 3 3m-6 14 3 3 3-3"/>',
 'pointer':'<path d="m5 3 14 10-8 1-4 7Z"/>',
 'pan':'<path d="M12 2v20M2 12h20M8 6l4-4 4 4M8 18l4 4 4-4M6 8l-4 4 4 4M18 8l4 4-4 4"/>',
 'rect':'<rect x="3" y="5" width="18" height="14"/>',
 'square':'<rect x="4" y="4" width="16" height="16"/>',
 'circle':'<circle cx="12" cy="12" r="9"/>',
 'ellipse':'<ellipse cx="12" cy="12" rx="10" ry="6"/>',
 'polygon':'<path d="m3 17 3-12 13 1 3 14Z"/>',
 'lasso':'<path d="M8 19C-3 15 4 3 15 4s10 14-1 15c-7 0-4-6 0-3s-2 9-5 7"/>',
 'point':'<circle cx="12" cy="12" r="4"/><path d="M12 1v5M12 18v5M1 12h5M18 12h5"/>',
 'lock':'<rect x="6" y="11" width="12" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/><path d="M12 15v3" stroke-width="1.4"/>',
 'unlock':'<rect x="4" y="11" width="12" height="10" rx="2"/><path d="M14 11V6a4 4 0 0 1 8 0v2M10 15v3"/>',
}
def icon(name,color='#e2e5e9'):
    vector=Path(__file__).resolve().parent/'assets'/'toolbar'/(name+'.svg')
    if color=='#e2e5e9' and vector.is_file():return QG.QIcon(str(vector))
    if name in ('bold','superscript','subscript','greek'):
        pix=QG.QPixmap(96,96);pix.fill(QC.Qt.transparent);pix.setDevicePixelRatio(4);p=QG.QPainter(pix);p.setRenderHint(QG.QPainter.TextAntialiasing);p.setPen(QG.QColor(color));font=QG.QFont('Segoe UI');font.setPixelSize(20 if name in ('bold','greek') else 18);font.setBold(name=='bold');font.setItalic(False);p.setFont(font);p.drawText(QC.QRect(0,0,24,24),QC.Qt.AlignCenter,{'bold':'B','superscript':'x²','subscript':'x₂','greek':'α'}[name]);p.end();return QG.QIcon(pix)
    if name in ('data_plus','data_minus','page_in','page_out'):
        base=PATHS['plus' if name in ('data_plus','page_in') else 'minus'].replace('<circle cx="10" cy="10" r="7"/>','<circle cx="10" cy="10" r="7" fill="#303030"/>')
        if name.startswith('data_'):
            badge='<path d="M1 18h13v5H1ZM4 18v3M7 18v2M10 18v3" stroke-width="1.2"/>'
        else:
            badge='<rect x="1" y="14" width="12" height="9" rx=".5" fill="#f2f4f5" stroke="#b8c0c9" stroke-width="1"/><path d="M3 16h8M3 18h8M3 20h8M3 22h8" stroke="#424950" stroke-width=".8"/>'
        # The magnifier stays above the small ruler or illustrated page.
        shape=badge+base
    elif name=='page_reset':shape='<rect x="5" y="2" width="14" height="20" fill="#f2f4f5" stroke="#b8c0c9"/><path d="M8 6h8M8 9h8M8 12h8M8 15h8M8 18h8" stroke="#424950" stroke-width="1.2"/>'
    else:shape=PATHS.get(name,PATHS['table'])
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{shape}</svg>'
    pix=QG.QPixmap(96,96);pix.fill(QC.Qt.transparent);pix.setDevicePixelRatio(4);p=QG.QPainter(pix);QtSvg.QSvgRenderer(QC.QByteArray(svg.encode())).render(p,QC.QRectF(0,0,24,24));p.end();return QG.QIcon(pix)


def drawing_icon(name,color='#e2e5e9'):
    """Use the T glyph's exact content box for every drawing choice."""
    vector=Path(__file__).resolve().parent/'assets'/'toolbar'/('drawing_'+name+'.svg')
    if color=='#e2e5e9' and vector.is_file():return QG.QIcon(str(vector))
    def renderer(key):
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><g id="glyph">{PATHS[key]}</g></svg>'
        return QtSvg.QSvgRenderer(QC.QByteArray(svg.encode()))
    reference=renderer('text').boundsOnElement('glyph');source=renderer(name)
    source.setViewBox(source.boundsOnElement('glyph'));source.setAspectRatioMode(QC.Qt.IgnoreAspectRatio)
    pix=QG.QPixmap(96,96);pix.fill(QC.Qt.transparent);pix.setDevicePixelRatio(4)
    painter=QG.QPainter(pix);source.render(painter,reference);painter.end();return QG.QIcon(pix)

class Segments(QW.QWidget):
    changed=QC.pyqtSignal(str)
    def __init__(self,items,parent=None):
        super().__init__(parent);self.setSizePolicy(QW.QSizePolicy.Maximum,QW.QSizePolicy.Fixed);layout=QW.QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0);self.buttons={};self.group=QW.QButtonGroup(self);self.group.setExclusive(True)
        for i,(key,label,image) in enumerate(items):
            b=QW.QToolButton();b.setObjectName('segmentButton');b.setSizePolicy(QW.QSizePolicy.Expanding,QW.QSizePolicy.Fixed);b.setText(label);b.setCheckable(True);b.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon)
            if image:b.setIcon(icon(image))
            b.setProperty('segment','first' if i==0 else 'last' if i==len(items)-1 else 'middle');b.setMinimumHeight(31);b.clicked.connect(lambda checked,k=key:self.changed.emit(k));self.group.addButton(b);self.buttons[key]=b;layout.addWidget(b,1)
    def select(self,key):
        if key in self.buttons:self.buttons[key].setChecked(True)

class FoldHandle(QW.QSplitterHandle):
    def __init__(self,orientation,parent):
        super().__init__(orientation,parent);self.button=QW.QToolButton(self);self.button.setText('‹');self.button.setToolTip('折叠 / 恢复侧栏；拖动分隔条调宽');self.button.setFixedSize(12,23);self.button.clicked.connect(self.toggle)
    def toggle(self):
        splitter=self.splitter();i=splitter.indexOf(self);side=0 if i==1 else 2;sizes=splitter.sizes()
        if sizes[side]>0:splitter.remember[side]=sizes[side];sizes[1]+=sizes[side];sizes[side]=0
        else:sizes[side]=splitter.remember.get(side,190 if side==0 else 280);sizes[1]=max(250,splitter.width()-sizes[0]-sizes[2]-24)
        splitter.setSizes(sizes);self.update_arrow()
    def update_arrow(self):
        side=0 if self.splitter().indexOf(self)==1 else 2;closed=self.splitter().sizes()[side]==0;self.button.setText(('›' if closed else '‹') if side==0 else ('‹' if closed else '›'))
    def resizeEvent(self,e):
        super().resizeEvent(e);self.button.move((self.width()-12)//2,0);self.update_arrow()

class PaneSplitter(QW.QSplitter):
    def __init__(self):super().__init__(QC.Qt.Horizontal);self.remember={};self.setHandleWidth(4);self.setChildrenCollapsible(False)

class WindowGlyph(QW.QToolButton):
    """Equal hit targets and the same stroke for all caption controls."""
    def __init__(self,kind,parent):
        super().__init__(parent);self.kind=kind;self.setObjectName('caption_'+kind);self.setFixedSize(46,36);self.setFocusPolicy(QC.Qt.ClickFocus)
        name={'min':'最小化','max':'最大化 / 还原','close':'关闭'}[kind];self.setToolTip(name);self.setAccessibleName(name)
        self.setStyleSheet('QToolButton {border:0;border-radius:0;background:transparent;} QToolButton:hover {background:'+('#b84343' if kind=='close' else '#505050')+';}')
    def paintEvent(self,event):
        super().paintEvent(event);p=QG.QPainter(self);p.setRenderHint(QG.QPainter.Antialiasing);p.setPen(QG.QPen(QG.QColor('#eeeeee'),1.25));p.translate(self.width()/2-6,self.height()/2-6)
        if self.kind=='min':p.drawLine(QC.QPointF(0,7),QC.QPointF(12,7))
        elif self.kind=='close':p.drawLine(QC.QPointF(1,1),QC.QPointF(11,11));p.drawLine(QC.QPointF(11,1),QC.QPointF(1,11))
        elif self.window().isMaximized():p.drawRect(QC.QRectF(3,1,9,9));p.fillRect(QC.QRectF(0,4,9,9),QG.QColor('#303030'));p.drawRect(QC.QRectF(0,4,9,9))
        else:p.drawRect(QC.QRectF(1,1,10,10))

class AppMark(QW.QWidget):
    """Draw the approved master directly into the current DPI backing store."""
    def __init__(self,asset,parent=None):
        super().__init__(parent);self.setFixedSize(32,30);self.pixmap=QG.QPixmap(str(asset));self.source=QC.QRectF(self.pixmap.rect())
        bounds=Path(asset).with_name('speake-icon-bounds.json')
        if bounds.exists():
            x,y,w,h=json.loads(bounds.read_text(encoding='utf-8'))['source_rect'];self.source=QC.QRectF(x,y,w,h)
        self.setAttribute(QC.Qt.WA_TransparentForMouseEvents);self.setStyleSheet('background:transparent;')
    def paintEvent(self,event):
        painter=QG.QPainter(self);painter.setRenderHint(QG.QPainter.SmoothPixmapTransform);rect=QC.QRectF(self.rect()).adjusted(1,1,-1,-1);size=self.source.size();size.scale(rect.size(),QC.Qt.KeepAspectRatio);target=QC.QRectF(QC.QPointF(),size);target.moveCenter(rect.center());painter.drawPixmap(target,self.pixmap,self.source)

class CaptionBar(QW.QWidget):
    def __init__(self,owner,asset):
        super().__init__(owner);self.owner=owner;self.setObjectName('speakeCaption');self.setFixedHeight(38);layout=QW.QHBoxLayout(self);layout.setContentsMargins(7,0,0,0);layout.setSpacing(7)
        self.mark=AppMark(asset,self);layout.addWidget(self.mark)
        self.title=QW.QLabel();self.title.setStyleSheet('background:transparent;font-size:11pt;font-weight:600;');layout.addWidget(self.title,1);self.controls={}
        for kind,callback in [('min',owner.showMinimized),('max',self.toggle_max),('close',owner.close)]:
            b=WindowGlyph(kind,self);b.clicked.connect(callback);layout.addWidget(b);self.controls[kind]=b
        owner.installEventFilter(self)
    def eventFilter(self,obj,event):
        if event.type()==QC.QEvent.WindowStateChange:
            for button in self.controls.values():button.update()
        return False
    def toggle_max(self):
        self.owner.showNormal() if self.owner.isMaximized() else self.owner.showMaximized();self.update()
    def mouseDoubleClickEvent(self,event):
        if event.button()==QC.Qt.LeftButton:self.toggle_max()
    def mousePressEvent(self,event):
        if event.button()==QC.Qt.LeftButton:
            handle=self.owner.windowHandle()
            if handle and hasattr(handle,'startSystemMove'):handle.startSystemMove()

class AspectHost(QW.QWidget):
    def __init__(self,plot,parent=None):
        super().__init__(parent);self.setAttribute(QC.Qt.WA_StyledBackground,True);self.plot=plot;plot.setParent(self);self.aspect=7.2/5;self.setMinimumSize(160,160)
        plot.setMinimumSize(0,0);plot.canvas.setMinimumSize(0,0);self.setStyleSheet('background:white;')
    def fit(self,aspect=None):
        if aspect and np.isfinite(aspect) and aspect>0:self.aspect=float(aspect)
        rect=self.contentsRect();w=rect.width();h=round(w/self.aspect)
        if h>rect.height():h=rect.height();w=round(h*self.aspect)
        self.plot.setGeometry((rect.width()-w)//2,(rect.height()-h)//2,max(1,w),max(1,h));self.plot.canvas.draw_idle()
    def resizeEvent(self,e):super().resizeEvent(e);self.fit()

class SheetModel(QC.QAbstractTableModel):
    def __init__(self,owner):super().__init__(owner);self.owner=owner;self.specs=[];self.columns=[]
    def set_group(self,specs):
        self.beginResetModel();self.specs=specs;self.columns=[]
        shared=bool(specs) and all(np.array_equal(self.owner.display_step(s).x,self.owner.display_step(specs[0]).x) for s in specs)
        if shared:self.columns=[('X',specs[0])]+[('Y',s) for s in specs]
        else:
            for s in specs:self.columns.extend([('X',s),('Y',s)])
        self.endResetModel()
    def rowCount(self,parent=QC.QModelIndex()):return 0 if parent.isValid() else max([len(self.owner.display_step(s).x) for s in self.specs] or [0])
    def columnCount(self,parent=QC.QModelIndex()):return 0 if parent.isValid() else len(self.columns)
    def data(self,index,role=QC.Qt.DisplayRole):
        if not index.isValid():return None
        kind,sp=self.columns[index.column()];step=self.owner.display_step(sp);arr=step.x if kind=='X' else step.y
        if index.row()>=len(arr):return None
        value=arr[index.row()]
        if role==QC.Qt.DisplayRole:return '' if not np.isfinite(value) else f'{value:.9g}'
        if role==QC.Qt.EditRole:return '' if not np.isfinite(value) else repr(float(value))
        if role==QC.Qt.TextAlignmentRole:return int(QC.Qt.AlignRight|QC.Qt.AlignVCenter)
        if role==QC.Qt.BackgroundRole and kind=='Y' and not np.isfinite(value):return QG.QColor('#51483a')
        if role==QC.Qt.ToolTipRole:return 'Y 空值，不参与拟合与统计' if not np.isfinite(value) else sp.name
    def headerData(self,section,orientation,role=QC.Qt.DisplayRole):
        if role!=QC.Qt.DisplayRole:return None
        if orientation==QC.Qt.Vertical:return section+1
        kind,sp=self.columns[section];label=chr(65+section) if section<26 else str(section+1)
        return label+' ('+kind+')'+('\n'+sp.name if kind=='Y' else '')
    def flags(self,index):
        flags=QC.Qt.ItemIsEnabled|QC.Qt.ItemIsSelectable
        if index.isValid() and self.columns[index.column()][0]=='Y' and self.owner.stage!='raw' and getattr(self.owner,'data_version','current')!='raw':flags|=QC.Qt.ItemIsEditable
        return flags
    def setData(self,index,value,role=QC.Qt.EditRole):
        try:
            kind,sp=self.columns[index.column()]
            if self.owner.stage=='raw' or getattr(self.owner,'data_version','current')=='raw' or kind!='Y' or index.row()>=len(sp.data.x):return False
            text=str(value).strip();number=float(text) if text else None
            if number is not None and not np.isfinite(number):raise ValueError('请输入有限数值或留空。')
            self.owner.apply_data_ops({sp.id:dict(kind='cell',row=index.row(),value=number)},'编辑 Y 单元格');return True
        except Exception as e:self.owner.error(e);return False
