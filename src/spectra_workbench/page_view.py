"""Screen-only page zoom through a proxy transform, not a canvas resize.

The Matplotlib canvas retains its unscaled size, axes limits and scientific
artists while Qt transforms its presentation and input coordinates together.
"""
import copy
import io
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW,QtSvg


class VectorPlotItem(QW.QGraphicsItem):
    """Vector presentation above the live canvas; mouse events pass through."""
    def __init__(self):
        super().__init__();self.renderer=QtSvg.QSvgRenderer();self.rect=QC.QRectF()
        self.setAcceptedMouseButtons(QC.Qt.NoButton);self.setAcceptHoverEvents(False)
        self.setCacheMode(QW.QGraphicsItem.NoCache);self.setZValue(5);self.hide()
    def boundingRect(self):return self.rect
    def place(self,rect,position):
        self.prepareGeometryChange();self.rect=QC.QRectF(rect);self.setPos(position)
    def set_plot(self,payload,rect,position):
        self.place(rect,position)
        valid=self.renderer.load(QC.QByteArray(payload));self.setVisible(valid);self.update()
    def paint(self,painter,option,widget=None):
        painter.setRenderHint(QG.QPainter.Antialiasing);self.renderer.render(painter,self.rect)


class PageView(QW.QGraphicsView):
    gestureStarted=QC.pyqtSignal()
    gestureFinished=QC.pyqtSignal()
    def __init__(self,host,parent=None):
        super().__init__(parent);self.host=host;self.factor=1.;self._ready=False;self.tool=None;self._origin=None
        self.setScene(QW.QGraphicsScene(self));host.setParent(None);self.proxy=self.scene().addWidget(host)
        self.vector_item=VectorPlotItem();self.scene().addItem(self.vector_item)
        self._vector_refreshing=False;self._vector_pending=False
        self._vector_frame=None;self.vector_render_count=0
        self.host.plot.canvas.mpl_connect('draw_event',lambda event:self.schedule_vector())
        self.setFrameShape(QW.QFrame.NoFrame);self.setBackgroundBrush(QG.QColor('white'));self.setStyleSheet('QGraphicsView {border:0;background:white;}')
        self.setAlignment(QC.Qt.AlignCenter);self.setTransformationAnchor(QW.QGraphicsView.AnchorViewCenter);self.setResizeAnchor(QW.QGraphicsView.AnchorViewCenter)
        self.setRenderHint(QG.QPainter.SmoothPixmapTransform,True);self._ready=True
        self.rubber=QW.QRubberBand(QW.QRubberBand.Rectangle,self.viewport())
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self._ready:self.fit_base()
    def fit_base(self):
        # Use the outer viewport before zoom scrollbars. Zooming itself never
        # calls this routine and never changes the scientific figure's size.
        self.host.resize(max(160,self.width()-2),max(160,self.height()-2));self.host.fit();self.scene().setSceneRect(self.proxy.sceneBoundingRect())
    def set_zoom(self,factor,center=None):
        factor=max(.1,min(16.,float(factor)))
        center=center if center is not None else self.mapToScene(self.viewport().rect().center())
        self.factor=factor;self.setTransform(QG.QTransform.fromScale(factor,factor));self.centerOn(center);self.refresh_vector()
    def schedule_vector(self):
        if self._vector_refreshing or self._vector_pending:return
        if abs(self.factor-1)<1e-9:self.vector_item.hide();return
        self._vector_pending=True;QC.QTimer.singleShot(0,self.refresh_vector)
    def refresh_vector(self):
        self._vector_pending=False
        if self._vector_refreshing:return
        canvas=self.host.plot.canvas
        if abs(self.factor-1)<1e-9 or any(w.isVisible() for w in canvas.findChildren(QW.QLineEdit)):
            self.vector_item.hide();return
        self._vector_refreshing=True
        try:
            origin=canvas.mapTo(self.host,QC.QPoint(0,0));rect=QC.QRectF(0,0,canvas.width(),canvas.height());position=self.proxy.mapToScene(QC.QPointF(origin))
            # QTAgg.print_figure restores its raster buffer with a draw event.
            # Re-exporting every such event schedules an endless redraw loop.
            # Compare exact native pixels (no lossy hash) and reuse the vector
            # paths until the underlying plot really changes.
            renderer=getattr(canvas,'renderer',None)
            frame=(self.factor,renderer.width,renderer.height,bytes(renderer.buffer_rgba())) if renderer is not None else None
            if frame is not None and frame==self._vector_frame and self.vector_item.renderer.isValid():
                self.vector_item.place(rect,position);self.vector_item.show();return
            self._vector_frame=frame
            # SVG contains paths at the original figure geometry; neither the
            # data limits nor the export DPI is changed to make zoom clearer.
            # Export a detached Figure. Saving the live Qt figure changes its
            # DPI temporarily and can queue endless redraws at fractional DPI.
            # Matplotlib's Figure state excludes the native canvas.
            output=io.BytesIO();vector_figure=copy.deepcopy(self.host.plot.figure)
            vector_figure.set_layout_engine('none')
            # Compensate presentation zoom in the detached copy only. Geometry
            # and text scale normally; line widths and point glyphs stay the
            # same screen size. Native/export artists are never mutated.
            from matplotlib.lines import Line2D
            from matplotlib.patches import Patch
            from matplotlib.collections import Collection,PathCollection
            for artist in vector_figure.findobj():
                if isinstance(artist,Line2D):
                    artist.set_linewidth(artist.get_linewidth()/self.factor)
                    artist.set_markersize(artist.get_markersize()/self.factor)
                    artist.set_markeredgewidth(artist.get_markeredgewidth()/self.factor)
                elif isinstance(artist,Patch):artist.set_linewidth(artist.get_linewidth()/self.factor)
                elif isinstance(artist,Collection):
                    artist.set_linewidth(artist.get_linewidth()/self.factor)
                    if isinstance(artist,PathCollection):artist.set_sizes(artist.get_sizes()/self.factor**2)
            vector_figure.savefig(output,format='svg')
            self.vector_item.set_plot(output.getvalue(),rect,position);self.vector_render_count+=1
        finally:self._vector_refreshing=False
    def zoom_in(self):self.set_zoom(self.factor*1.2)
    def zoom_out(self):self.set_zoom(self.factor/1.2)
    def reset(self):self.set_zoom(1.,self.proxy.sceneBoundingRect().center())
    def wheelEvent(self,event):
        # Ordinary scrolling is allowed; it never changes factor or axes.
        super().wheelEvent(event)
    def set_tool(self,tool=None):
        self.tool=tool;self._origin=None;self.rubber.hide()
        self.viewport().setCursor(QC.Qt.OpenHandCursor if tool=='pan' else QC.Qt.CrossCursor if tool else QC.Qt.ArrowCursor)
    def mousePressEvent(self,event):
        if self.tool and event.button()==QC.Qt.LeftButton:
            self.gestureStarted.emit();self._origin=event.pos()
            if self.tool=='pan':
                self._pan_center=self.mapToScene(self.viewport().rect().center())
                self.viewport().setCursor(QC.Qt.ClosedHandCursor)
            else:self.rubber.setGeometry(QC.QRect(self._origin,QC.QSize()))
            event.accept();return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self._origin is not None:
            if self.tool=='pan':
                delta=event.pos()-self._origin
                self.centerOn(self._pan_center-QC.QPointF(delta.x()/self.factor,delta.y()/self.factor))
                event.accept();return
            rect=QC.QRect(self._origin,event.pos()).normalized()
            if self.tool=='in' and rect.width()>5 and rect.height()>5:self.rubber.setGeometry(rect);self.rubber.show()
            event.accept();return
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if self._origin is not None and event.button()==QC.Qt.LeftButton:
            if self.tool=='pan':
                delta=event.pos()-self._origin
                self.centerOn(self._pan_center-QC.QPointF(delta.x()/self.factor,delta.y()/self.factor))
                self._origin=None;self.viewport().setCursor(QC.Qt.OpenHandCursor)
                self.gestureFinished.emit();event.accept();return
            rect=QC.QRect(self._origin,event.pos()).normalized();self._origin=None;self.rubber.hide()
            boxed=self.tool=='in' and rect.width()>10 and rect.height()>10
            center=self.mapToScene(rect.center() if boxed else event.pos())
            factor=min(self.viewport().width()/rect.width(),self.viewport().height()/rect.height()) if boxed else (2. if self.tool=='in' else .5)
            self.set_zoom(self.factor*factor,center);self.gestureFinished.emit();event.accept();return
        super().mouseReleaseEvent(event)
