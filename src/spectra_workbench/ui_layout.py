"""Screen-aware UI sizing; independent of scientific plot/export dimensions."""
import json
import re
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW


def auto_scale(rect):
    return .8 if rect.height() < 720 or rect.width() < 1150 else .9 if rect.height() < 900 else 1.


class _ViewportLayout(QW.QVBoxLayout):
    def hasHeightForWidth(self):
        # Wrapped notes must not make QScrollArea reserve a splitter's full
        # preferred height. Children still wrap inside the allocated geometry.
        return False


class UncompressedVBoxLayout(QW.QVBoxLayout):
    """Never allocate an item less than its explicit widget minimum height."""
    def setGeometry(self,rect):
        margins=self.contentsMargins();width=max(1,rect.width()-margins.left()-margins.right());heights=[]
        for index in range(self.count()):
            item=self.itemAt(index)
            if item.isEmpty():continue
            widget=item.widget();height=max(item.minimumSize().height(),item.sizeHint().height())
            if widget is not None:
                height=max(height,widget.minimumHeight())
                if widget.hasHeightForWidth():height=max(height,widget.heightForWidth(width))
            elif item.hasHeightForWidth():height=max(height,item.heightForWidth(width))
            heights.append(height)
        needed=sum(heights)+max(0,len(heights)-1)*max(0,self.spacing())+margins.top()+margins.bottom()
        parent=self.parentWidget()
        if parent is not None and parent.minimumHeight()<needed:parent.setMinimumHeight(needed)
        expanded=QC.QRect(rect);expanded.setHeight(max(rect.height(),needed));super().setGeometry(expanded)


class VerticalContentGuard(QC.QObject):
    """Let controls grow inside a scroll pane instead of overlapping tables."""
    def __init__(self,widget):
        super().__init__(widget);self.widget=widget;self.adjusting=False
        self.timer=QC.QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.update_height)
        widget.installEventFilter(self);self.timer.start(0)
    def eventFilter(self,obj,event):
        if not hasattr(self,'timer') or not hasattr(self,'adjusting'):return False
        if not self.adjusting and event.type() in (QC.QEvent.LayoutRequest,QC.QEvent.Show,QC.QEvent.FontChange,QC.QEvent.StyleChange):self.timer.start(0)
        if not self.adjusting and event.type()==QC.QEvent.Resize and event.size().width()!=event.oldSize().width():self.timer.start(0)
        return False
    def update_height(self):
        if not hasattr(self,'widget'):return
        self.adjusting=True
        try:
            containers=[]
            def collect(node):
                if node is not self.widget and isinstance(node,(QW.QAbstractScrollArea,QW.QSplitter,QW.QTabWidget,QW.QStackedWidget)):return
                if node.layout():containers.append(node)
                for child in node.findChildren(QW.QWidget,options=QC.Qt.FindDirectChildrenOnly):collect(child)
            collect(self.widget)
            for container in reversed(containers):
                layout=container.layout()
                if not layout or not isinstance(layout,(QW.QBoxLayout,QW.QFormLayout,QW.QGridLayout)):continue
                layout.setSizeConstraint(QW.QLayout.SetMinimumSize)
                container.ensurePolished()
                minimum=layout.totalMinimumSize().height();preferred=layout.totalSizeHint().height()
                if layout.hasHeightForWidth():preferred=max(preferred,layout.totalHeightForWidth(max(1,container.contentsRect().width())))
                needed=max(minimum,preferred)
                if container.minimumHeight()!=needed:container.setMinimumHeight(needed)
                layout.activate()
        except RuntimeError:pass
        finally:self.adjusting=False


def protect_vertical_layout(widget):
    if not hasattr(widget,'_vertical_content_guard'):
        widget._vertical_content_guard=VerticalContentGuard(widget)
        widget._vertical_content_guard.update_height()
    return widget._vertical_content_guard


def scrollable(widget, name=''):
    scroll = QW.QScrollArea()
    scroll.setObjectName(name)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QW.QFrame.NoFrame)
    scroll.setMinimumSize(0, 0)
    content = QW.QWidget()
    layout = _ViewportLayout(content)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    scroll.setWidget(content)
    return scroll


class PlotScrollArea(QW.QScrollArea):
    """Fixed navigation bar above an independently scrollable chart."""
    def __init__(self,plot,name):
        super().__init__();self.setObjectName(name);self.setWidgetResizable(True);self.setFrameShape(QW.QFrame.NoFrame)
        self.toolbar=plot.toolbar;plot.layout().removeWidget(self.toolbar);self.toolbar.setParent(self)
        plot.setMinimumHeight(plot.canvas.minimumHeight()+8)
        content=QW.QWidget();layout=_ViewportLayout(content);layout.setContentsMargins(0,0,0,0);layout.addWidget(plot);self.setWidget(content)
        self.setMinimumSize(240,220);self.setSizePolicy(QW.QSizePolicy.Expanding,QW.QSizePolicy.Expanding)
        self.toolbar.show();self.arrange_toolbar()

    def arrange_toolbar(self):
        if not hasattr(self,'toolbar'):return
        height=max(28,self.toolbar.sizeHint().height())
        if self.viewportMargins().top()!=height:self.setViewportMargins(0,height,0,0)
        self.toolbar.setGeometry(0,0,self.viewport().width(),height);self.toolbar.raise_()

    def resizeEvent(self,event):
        super().resizeEvent(event);self.arrange_toolbar()

    def event(self,event):
        result=super().event(event)
        if event.type() in (QC.QEvent.StyleChange,QC.QEvent.LayoutRequest):QC.QTimer.singleShot(0,self.arrange_toolbar)
        return result


def plot_scroll(plot, name='plotViewport'):
    if not hasattr(plot,'_plot_view'):plot._plot_view=PlotScrollArea(plot,name)
    return plot._plot_view


def theme_style(style,theme):
    if theme=='light':
        colors={'#2C2F33':'#F1F3F6','#24272B':'#DDE3EA','#23262A':'#FFFFFF','#25282D':'#FFFFFF','#30343A':'#E9EEF4',
                '#25282C':'#E1E6ED','#383D44':'#DAE1E9','#3A4047':'#FFFFFF','#3A3E44':'#F7F9FB','#303338':'#E5E9EF',
                '#2F3338':'#E8ECF1','#E3E5E8':'#263343','#EBEDF0':'#263343','#F0F1F3':'#263343','#E8EAED':'#263343',
                '#BBC1C9':'#475A6D','#BAC2CD':'#536579','#E1E5EB':'#334B60','#454B53':'#C4CED8'}
    elif theme=='slate':
        colors={'#2C2F33':'#28374A','#24272B':'#1D2B3D','#23262A':'#202F42','#25282D':'#213044','#30343A':'#30435B',
                '#25282C':'#223247','#383D44':'#354A63','#3A4047':'#3B526D','#3A3E44':'#354B64','#303338':'#2A3C52'}
    else:colors={}
    result=re.sub(r'#[0-9A-Fa-f]{6}',lambda m:colors.get(m[0].upper(),m[0]),style)
    # Chart backgrounds and symbol contrast stay stable across UI themes.
    return result+'\nQToolBar#plotToolbar {background:#24272B;} QToolBar#plotToolbar QToolButton {color:#E0E5EB;}\n'


def fit_window(window):
    screen = window.screen() or QW.QApplication.primaryScreen()
    rect = screen.availableGeometry()
    # Reserve room for native frame/title bar, including on secondary screens.
    width, height = max(1, rect.width()-24), max(1, rect.height()-64)
    window.setMinimumSize(min(640, width), min(360, height))
    if not window.isMaximized():
        window.resize(min(window.width(), width), min(window.height(), height))
        QW.QWidget.move(window, rect.x()+(rect.width()-window.width())//2,
                        rect.y()+max(0, (rect.height()-window.height()-40)//2))


class AdaptiveDialog(QW.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from .ui_inputs import install_input_guard
        install_input_guard()
        self.setWindowFlag(QC.Qt.WindowMaximizeButtonHint, True)

    def showEvent(self, event):
        if not hasattr(self, 'content_scroll'):
            content = QW.QWidget()
            content.setLayout(self.layout())
            self.content_scroll = scrollable(content, 'dialogContentScroll')
            layout = QW.QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.content_scroll)
            self.setMinimumSize(0, 0)
        fit_window(self)
        super().showEvent(event)


class DisplaySettings(QC.QObject):
    def __init__(self, window, style, path):
        super().__init__(window)
        self.window, self.style, self.path = window, style, path
        self.mode = 'auto'
        self.theme='graphite'
        try:
            preferences=json.loads(path.read_text(encoding='utf-8'));mode=preferences.get('display_scale')
            if mode in ('auto', 80, 90, 100, 110, 125): self.mode = mode
            if preferences.get('theme') in ('graphite','light','slate'):self.theme=preferences['theme']
        except (OSError, ValueError, TypeError): pass
        menu=QW.QMenu('显示',window);window.display_button.setMenu(menu);self.menu=menu
        self.actions = {}
        group = QW.QActionGroup(self)
        for value, label in [('auto', '自动适配屏幕'), (80, '80%（紧凑）'), (90, '90%'),
                             (100, '100%'), (110, '110%'), (125, '125%（大字）')]:
            action = menu.addAction(label)
            action.setCheckable(True); group.addAction(action)
            action.triggered.connect(lambda checked, v=value: self.select(v))
            self.actions[value] = action
        self.actions['auto'].setShortcut('Ctrl+Alt+0')
        window.addAction(self.actions['auto'])
        themes=menu.addMenu('主题颜色');theme_group=QW.QActionGroup(self);self.theme_actions={}
        for value,label in [('graphite','深灰（默认）'),('light','浅灰'),('slate','深蓝灰')]:
            action=themes.addAction(label);action.setCheckable(True);theme_group.addAction(action)
            action.triggered.connect(lambda checked,v=value:self.select_theme(v));self.theme_actions[value]=action
        menu.addSeparator()
        self.results_action = menu.addAction('显示下方结果区')
        self.results_action.setCheckable(True)
        screen = window.screen() or QW.QApplication.primaryScreen()
        show_results = screen.availableGeometry().height() >= 700
        self.results_action.setChecked(show_results)
        window.results.setVisible(show_results)
        self.results_action.toggled.connect(window.results.setVisible)
        menu.addAction('恢复面板布局', self.reset_panels)
        self.apply()

    def select(self, value):
        self.mode = value
        self.apply()
        self.save_preferences()

    def select_theme(self,value):
        self.theme=value;self.apply();self.save_preferences()

    def save_preferences(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({'display_scale':self.mode,'theme':self.theme}), encoding='utf-8')
        except OSError as error:
            self.window.status_text.setText('显示比例已应用，但未能保存偏好：'+str(error))

    def apply(self, *args):
        screen = self.window.screen() or QW.QApplication.primaryScreen()
        speake=hasattr(self.window,'workspace_state')
        # The workbench scrolls its controls rather than shrinking every label
        # on a logical high-DPI screen. Explicit compact settings remain usable.
        factor = (1. if speake else auto_scale(screen.availableGeometry())) if self.mode == 'auto' else self.mode/100
        self.factor = factor
        style = re.sub(r'(\d+(?:\.\d+)?)(pt|px)',
                       lambda m: f'{max(1, float(m[1])*factor):g}{m[2]}', theme_style(self.style,self.theme))
        QW.QApplication.instance().setStyleSheet(style)
        QW.QApplication.instance().setFont(QG.QFont('Microsoft YaHei UI', round((11 if speake else 10)*factor)))
        self.actions[self.mode].setChecked(True)
        self.theme_actions[self.theme].setChecked(True)
        color='#263343' if self.theme=='light' else '#E5E7EB'
        self.window.logo.setStyleSheet(f'font-size:{17*factor:g}pt;font-weight:600;color:{color};')
        self.window.tabs.setMinimumWidth(round((180 if speake else 285)*factor))
        self.window.tabs.setMaximumWidth(round((600 if speake else 420)*factor))

    def reset_panels(self):
        self.window.splitter.setSizes([210, 900, round(285*self.factor)])
        self.window.center_split.setSizes([650, 105])
