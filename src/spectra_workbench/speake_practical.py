"""Confirmed workbench interactions, using the existing scientific engines."""
import copy
import numpy as np
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from matplotlib.path import Path as MPath
from .app import Workbench
from .core import uid, now, json_ready
from .speake_data import index_ranges, group_spectra, screen_reference_y
from .speake_widgets import icon,drawing_icon
from . import sheet_links


class VectorToolButton(QW.QToolButton):
    def __init__(self):
        super().__init__();self.setProperty('vectorTool',True);self.setFixedSize(32,32);self.setIconSize(QC.QSize(21,21))
        self.setStyleSheet('QToolButton {padding:1px;border:0;background:transparent;} QToolButton:hover {background:#505050;} QToolButton:checked {background:#59656b;}')
    def paintEvent(self,event):
        p=QW.QStylePainter(self);option=QW.QStyleOptionToolButton();self.initStyleOption(option)
        option.icon=QG.QIcon();option.text='';p.drawComplexControl(QW.QStyle.CC_ToolButton,option)
        size=self.iconSize();rect=QC.QRect((self.width()-size.width())//2,(self.height()-size.height())//2,size.width(),size.height())
        self.icon().paint(p,rect,QC.Qt.AlignCenter,QG.QIcon.Normal if self.isEnabled() else QG.QIcon.Disabled,QG.QIcon.On if self.isChecked() else QG.QIcon.Off)


class DrawingToolButton(QW.QToolButton):
    def __init__(self):
        super().__init__();self.setProperty('drawingSplit',True);self.setFixedSize(32,32);self.setIconSize(QC.QSize(21,21))
        self.setStyleSheet('QToolButton {padding:1px;border:0;background:transparent;} QToolButton:hover {background:#505050;} QToolButton:checked {background:#59656b;} QToolButton::menu-button {width:8px;border:0;background:transparent;} QToolButton::menu-arrow {image:none;}')
    def paintEvent(self,event):
        # Keep the primary glyph on the same centre line as ordinary tools.
        # Qt's split-button label otherwise shifts it into the menu indicator.
        p=QW.QStylePainter(self);option=QW.QStyleOptionToolButton();self.initStyleOption(option)
        option.icon=QG.QIcon();option.text='';p.drawComplexControl(QW.QStyle.CC_ToolButton,option)
        size=self.iconSize();rect=QC.QRect((self.width()-size.width())//2,(self.height()-size.height())//2,size.width(),size.height())
        self.icon().paint(p,rect,QC.Qt.AlignCenter,QG.QIcon.Normal if self.isEnabled() else QG.QIcon.Disabled,QG.QIcon.On if self.isChecked() else QG.QIcon.Off)
        p.setRenderHint(QG.QPainter.Antialiasing);p.setPen(QC.Qt.NoPen);p.setBrush(QG.QColor('#dedede'))
        x=self.width()-4.;y=self.height()/2.
        p.drawPolygon(QG.QPolygonF([QC.QPointF(x-1.5,y-1),QC.QPointF(x+1.5,y-1),QC.QPointF(x,y+1.5)]))


class PracticalWorkbenchMixin:
    def __init__(self):
        self._practical_ready=False;self.bad_pending={};self.result_document=None
        super().__init__()

    def build_ui(self):
        super().build_ui()
        self.configure_tools();self.configure_bad_points();self.configure_participants();self.configure_track_header();self.configure_documents();self.configure_sheet_options()
        self.right_stack.setMinimumWidth(350);self.splitter.setSizes([240,900,360])
        self._practical_ready=True
        self.page_view.gestureStarted.connect(lambda:setattr(self,'_page_before',self.capture_view()))
        self.page_view.gestureFinished.connect(self.page_gesture_finished)
        self.page_view.setContextMenuPolicy(QC.Qt.CustomContextMenu)
        self.page_view.customContextMenuRequested.connect(lambda pos:self.graph_context(pos,self.page_view.viewport()))
        self.sheet.installEventFilter(self);self.sheet.horizontalHeader().installEventFilter(self);self.page_view.installEventFilter(self);self.page_view.viewport().installEventFilter(self)
        for action in self.data_toolbar.actions():
            if not action.isSeparator():action.setToolTip(action.text().replace('…',''))
        self.document_stack.currentChanged.connect(self.sync_document_tools)
        self.sync_document_tools()
        self.sheet.setStyleSheet(self.sheet.styleSheet().replace('#e2d8c2','#9eb6cf'))
        self.set_stage(self.stage,save=False);self.refresh_tree();self.refresh_participants()

    def sync_document_tools(self,*args):
        # Column formatting, roles and the funnel belong to the worksheet,
        # never to a graph (including fit, tracking and saved figure pages).
        self.data_toolbar.setVisible(self.document_stack.currentWidget() is self.table_page)

    def configure_tools(self):
        toolbar=self.plot.toolbar
        for action in list(toolbar.actions()):toolbar.removeAction(action)
        for action in self.page_zoom_actions.values():self.mainbar.removeAction(action)
        self.operative_actions={}
        def tool(text,key,mode):
            action=self.action(text,lambda checked=False,m=mode:self.invoke(lambda:self.set_mode(m)));action.setIcon(icon(key));action.setToolTip(text);action.setCheckable(True);toolbar.addAction(action);self.operative_actions[mode]=action;return action
        tool('普通鼠标','pointer','browse')
        for key,label in [('home','自动适配全部数据'),('fit_x','横向重标'),('fit_y','纵向重标')]:
            action=toolbar._actions[key]
            try:action.triggered.disconnect()
            except TypeError:pass
            action.triggered.connect(lambda checked=False,k=key:self.adapt_view(k));action.setToolTip(label);toolbar.addAction(action)
        toolbar.addSeparator()
        tool('数据范围放大','data_plus','data_zoom');tool('数据范围缩小','data_minus','zoom_out')
        toolbar.addSeparator()
        for key,mode,text in [('in','page_in','画布放大'),('out','page_out','画布缩小')]:
            a=self.page_zoom_actions[key]
            try:a.triggered.disconnect()
            except TypeError:pass
            a.triggered.connect(lambda checked=False,m=mode:self.invoke(lambda:self.set_mode(m)));a.setText(text);a.setToolTip(text);a.setCheckable(True);toolbar.addAction(a);self.operative_actions[mode]=a
        tool('视区平移','pan','page_pan')
        reset=self.page_zoom_actions['reset'];reset.setText('画布复原 100%');reset.setToolTip('画布复原 100%');toolbar.addAction(reset)
        toolbar.addSeparator()
        for key in ('back','forward'):toolbar.addAction(toolbar._actions[key])
        toolbar.addSeparator()
        action=self.action('添加文字',lambda checked=False:self.invoke(lambda:self.set_mode('draw_text')));action.setIcon(icon('text'));action.setCheckable(True);action.setToolTip('添加文字');self.operative_actions['draw_text']=action
        self.text_tool_button=VectorToolButton();self.text_tool_button.setDefaultAction(action);toolbar.addWidget(self.text_tool_button)
        self.drawing_groups=[]
        for choices in [ [('直箭头','arrow','draw_arrow'),('曲箭头','curve_arrow','draw_curve_arrow')], [('直线','line','draw_line'),('折线','polyline','draw_polyline'),('曲线','spline','draw_spline'),('手绘','freehand','draw_freehand')], [('矩形','rect','draw_rect'),('圆或椭圆','ellipse','draw_ellipse'),('多边形','polygon','draw_polygon'),('曲线区域','region','draw_region')] ]:
            b=DrawingToolButton();b.setPopupMode(QW.QToolButton.MenuButtonPopup);menu=QW.QMenu(b)
            for text,key,mode in choices:
                a=self.action(text,lambda checked=False,m=mode:self.invoke(lambda:self.set_mode(m)));a.setIcon(drawing_icon(key));a.setCheckable(True);a.setToolTip(text);self.operative_actions[mode]=a;menu.addAction(a)
            b.setMenu(menu);b.setDefaultAction(self.operative_actions[choices[0][2]])
            menu.triggered.connect(lambda action,button=b:button.setDefaultAction(action));toolbar.addWidget(b);self.drawing_groups.append(b)
        toolbar.addSeparator();a=self.action('图形属性',self.open_graph_properties);a.setIcon(icon('settings'));a.setToolTip('图形属性');toolbar.addAction(a)
        toolbar.setFixedWidth(36);toolbar.setIconSize(QC.QSize(21,21))
        for button in self.left_split.widget(1).findChildren(QW.QToolButton):
            if button.toolTip()=='保存当前图件':button.hide()
        for text,fn in [('保存当前图件到项目…',self.new_figure),('保存拟合结果表到项目',lambda:self.save_result_table('fit')),('保存追踪结果表到项目',lambda:self.save_result_table('track'))]:self.edit_menu.addAction(self.action(text,lambda checked=False,f=fn:self.invoke(f)))

    def configure_bad_points(self):
        page=self.clean_pages.widget(0);layout=page.layout()
        self.bad_enabled=QW.QCheckBox('启用移除坏点');self.bad_enabled.toggled.connect(self.bad_enabled_changed)
        self.bad_buttons={};row=QW.QHBoxLayout();row.setContentsMargins(0,0,0,0)
        for text,key,mode in [('单点','point','select_badpoint'),('矩形区域','rect','screen_rect'),('圆或椭圆区域','ellipse','screen_ellipse'),('多边形区域','polygon','screen_polygon')]:
            button=QW.QToolButton();button.setIcon(icon(key));button.setIconSize(QC.QSize(22,22));button.setToolTip(text);button.setAccessibleName(text);button.setCheckable(True);button.setFixedSize(33,32);button.clicked.connect(lambda checked=False,m=mode:self.invoke(lambda:self.set_mode(m)));row.addWidget(button);self.bad_buttons[mode]=button
        row.addStretch();self.bad_note=QW.QLabel('待移除 0 个点');self.bad_confirm=QW.QPushButton('确定移除');self.bad_confirm.clicked.connect(lambda:self.invoke(self.confirm_bad_points))
        layout.insertWidget(0,self.bad_enabled);layout.insertLayout(1,row);layout.insertWidget(2,self.bad_note);layout.insertWidget(3,self.bad_confirm)
        self.clean_nav.buttons['screen'].setText('移除坏点')
        for control in (self.screen_nav,self.point_tools,self.area_tools):control.hide()
        for label in page.findChildren(QW.QLabel):
            if '直接在图中画封闭区域' in label.text():label.hide()
        self.mask_list.setHeaderLabels(['移除记录','点数'])
        self.bad_enabled_changed(False)

    def configure_participants(self):
        self.participants_box=QW.QGroupBox('本图曲线');layout=QW.QVBoxLayout(self.participants_box);layout.setContentsMargins(7,7,7,7)
        self.participants=QW.QTreeWidget();self.participants.setHeaderHidden(True);self.participants.setRootIsDecorated(False);self.participants.setMinimumHeight(80);self.participants.setMaximumHeight(160);self.participants.setUniformRowHeights(True);layout.addWidget(self.participants)
        self.participants.itemChanged.connect(self.participant_checked);self.participants.itemClicked.connect(lambda item,col:self.participant_selected(item.data(0,QC.Qt.UserRole)))
        self.fit_choice_label=QW.QLabel('当前添峰谱');self.fit_choice=QW.QComboBox();self.fit_choice.currentIndexChanged.connect(lambda:self.participant_selected(self.fit_choice.currentData()));layout.addWidget(self.fit_choice_label);layout.addWidget(self.fit_choice)

    def configure_track_header(self):
        layout=self.phase_layouts['track'];layout.removeWidget(self.track_rows)
        header=QW.QWidget();row=QW.QHBoxLayout(header);row.setContentsMargins(0,2,0,2)
        label=QW.QLabel('追踪');label.setStyleSheet('font-weight:600;color:#dfbf7e;');row.addWidget(label)
        layout.removeWidget(self.connect_tracks);self.connect_tracks.setText('连接辅助线');row.addWidget(self.connect_tracks);row.addStretch()
        self.add_track_button=QW.QToolButton();self.add_track_button.setText('+');self.add_track_button.setToolTip('添加轨迹');self.add_track_button.setAccessibleName('添加轨迹');self.add_track_button.setFixedSize(34,34);self.add_track_button.clicked.connect(lambda:self.invoke(self.new_track));row.addWidget(self.add_track_button)
        layout.insertWidget(0,header);layout.insertWidget(1,self.track_rows);self.track_header=header
        self.track_combo.hide();self.track_locked.hide();self.track_visible.hide()
        self.track_rows.setMinimumHeight(112)
        for button in self.tabs.widget(2).findChildren(QW.QPushButton):
            if '新建' in button.text() and '轨迹' in button.text():button.hide()

    def configure_documents(self):
        self.result_page=QW.QWidget();layout=QW.QVBoxLayout(self.result_page);layout.setContentsMargins(0,0,0,0)
        self.result_table=QW.QTableView();self.result_model=QG.QStandardItemModel(self);self.result_table.setModel(self.result_model);self.result_table.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);self.result_table.setStyleSheet('QTableView {background:#fff9f1;color:#29261f;gridline-color:#d4cfc5;selection-background-color:#9eb6cf;} QHeaderView::section {background:#f5e6ad;color:#30291e;font-weight:600;padding:5px;}');layout.addWidget(self.result_table)
        self.result_page_index=self.document_stack.addWidget(self.result_page)

    def configure_sheet_options(self):
        self.merge_x_box=QW.QCheckBox('汇总合并公共 X');self.merge_x_box.toggled.connect(lambda enabled:self.invoke(lambda:self.change_common_x(enabled)));self.sheet_inspector.insertWidget(0,self.merge_x_box)
        self.sheet_delete=QW.QAction('删除列',self);self.sheet_delete.triggered.connect(lambda:self.invoke(self.delete_sheet_columns))

    def update_sheet(self):
        super().update_sheet()
        if not getattr(self,'_practical_ready',False):return
        group=self.current_group();source=getattr(self.sheet_model,'source_document',False)
        self.merge_x_box.blockSignals(True);self.merge_x_box.setVisible(bool(group) and not source)
        if group:self.merge_x_box.setChecked(group.get('worksheet',{}).get('merge_x',True))
        self.merge_x_box.blockSignals(False)
        self.sheet_links_note.setText('锁链表示列来源；解除后保留数值。原始文件备份不改写。')

    def change_common_x(self,enabled):
        self.worksheet_change('合并公共 X' if enabled else '分别显示各项 XY',lambda group:sheet_links.merge_common_x(self.project,group,enabled))

    def delete_sheet_columns(self):
        if getattr(self.sheet_model,'source_document',False):raise ValueError('完整来源表保留；请在数据组汇总中删除新增列。')
        indices=self.selected_sheet_columns();columns=self.sheet_model.records;chosen=[columns[i] for i in indices if 0<=i<len(columns)]
        if not chosen:return
        if any(c.get('sid') for c in chosen):raise ValueError('这些数据列可能被图件引用，删除影响的处理规则尚待确定；新增独立列可以直接删除。')
        ids={c['id'] for c in chosen}
        self.worksheet_change('删除新增独立列',lambda group:group['worksheet'].update(columns=[c for c in group['worksheet']['columns'] if c['id'] not in ids]))

    def sheet_header_menu(self,pos):
        if not getattr(self,'_practical_ready',False):return super().sheet_header_menu(pos)
        header=self.sheet.horizontalHeader();col=header.logicalIndexAt(pos)
        if col>=0 and col not in self.selected_sheet_columns():header.select_columns(col,col)
        menu=QW.QMenu(self);menu.addAction('解除链接',lambda:self.invoke(self.unlink_sheet_columns));menu.addAction('复制',self.copy_sheet_selection)
        if getattr(self.sheet_model,'source_document',False):menu.addAction('更改框选数据范围…',lambda:self.invoke(self.edit_source_range))
        else:menu.addAction('添加新列',lambda:self.invoke(self.add_sheet_column));menu.addAction(self.sheet_delete)
        menu.exec_(header.mapToGlobal(pos))

    def sheet_cell_menu(self,pos):
        menu=QW.QMenu(self);menu.addAction('复制',self.copy_sheet_selection)
        if not getattr(self.sheet_model,'source_document',False):menu.addAction(self.sheet_delete);menu.addAction('添加新列',lambda:self.invoke(self.add_sheet_column));menu.addAction('列计算…',lambda:self.invoke(self.legacy_sheet_formula))
        else:menu.addAction('更改框选数据范围…',lambda:self.invoke(self.edit_source_range))
        menu.exec_(self.sheet.viewport().mapToGlobal(pos))

    def refresh_participants(self):
        if not getattr(self,'_practical_ready',False):return
        self.participants.blockSignals(True);self.fit_choice.blockSignals(True);self.fit_choice.clear();visible=set(self.checked_ids());figure=self.figure_record();ids=figure['inputs'] if figure else [sp.id for sp in self.workspace_spectra()]
        available={sp.id:sp for sp in self.workspace_spectra()};ids=[sid for sid in ids if sid in available]
        existing=[self.participants.topLevelItem(i) for i in range(self.participants.topLevelItemCount())]
        # Keep the item emitting itemChanged alive throughout its signal. A
        # visibility toggle updates the same rows instead of clearing the tree.
        if [item.data(0,QC.Qt.UserRole) for item in existing]!=ids:
            self.participants.clear();existing=[]
        for index,sid in enumerate(ids):
            sp=available[sid];item=existing[index] if existing else QW.QTreeWidgetItem([sp.name]);item.setText(0,sp.name);item.setData(0,QC.Qt.UserRole,sid);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(0,QC.Qt.Checked if sid in visible else QC.Qt.Unchecked)
            if not existing:self.participants.addTopLevelItem(item)
            if sid in visible:self.fit_choice.addItem(sp.name,sid)
            if sid==self.current_sid:self.participants.setCurrentItem(item)
        self.fit_choice.setCurrentIndex(self.fit_choice.findData(self.current_sid));self.fit_choice.blockSignals(False);self.participants.blockSignals(False)

    def participant_selected(self,sid):
        if not getattr(self,'_practical_ready',False) or not sid:return
        self.select_spectrum(sid);self.refresh_participants();self.draw(preserve=True)

    def participant_checked(self,item,col):
        if self.participants.signalsBlocked():return
        sid=item.data(0,QC.Qt.UserRole);figure=self.figure_record()
        if figure:
            before=list(figure.get('hidden',[]));hidden=set(before)
            if item.checkState(0)==QC.Qt.Checked:hidden.discard(sid)
            else:hidden.add(sid)
            figure['hidden']=[key for key in figure['inputs'] if key in hidden]
            self.command_past.append(dict(kind='visibility',figure=figure['id'],before=before,after=list(figure['hidden']),label='选择参与曲线'));self.command_future=[]
        else:
            checked=set(self.checked_ids());checked.add(sid) if item.checkState(0)==QC.Qt.Checked else checked.discard(sid);self.workspace_state.setdefault('checks',{})[self.check_key()]=list(checked)
        available=self.checked_ids()
        if self.current_sid not in available and available:self.select_spectrum(available[0])
        self.mark_dirty('选择参与曲线');self.refresh_tree();self.scope_changed();self.draw(preserve=True)

    def create_track(self,name):
        targets=self.require_targets()
        if len(targets)<2:raise ValueError('请先选择至少两条参与追踪的曲线。')
        track=dict(id=uid(),name=name,order=[sp.id for sp in targets],points={},visible=True,locked=False,connect=False,symbol=['^','o','s','D','v','P','X','*'][len(self.project.tracks)%8],created=now())
        self.project.tracks.append(track);self.mark_dirty('新建轨迹');self.refresh_tracks(track['id']);self.select_spectrum(targets[0].id);self.set_mode('track');return track

    def new_track(self):
        name,ok=QW.QInputDialog.getText(self,'添加轨迹','名称',text=f'轨迹 {len(self.project.tracks)+1}')
        if ok and name.strip():return self.create_track(name.strip())

    def set_stage(self,stage,save=True):
        result=super().set_stage(stage,save)
        if not getattr(self,'_practical_ready',False):return result
        self.clear_bad_candidates();self.page_view.set_tool();self.phase_layouts[stage].insertWidget(0,self.participants_box);self.participants_box.show()
        tracking=stage=='track';self.presentation.setVisible(not tracking);self.display_panel.setTitle('堆叠显示' if tracking else '显示 / 逐谱检查')
        if tracking:
            self.presentation.blockSignals(True);self.presentation.setCurrentIndex(self.presentation.findData('stack'));self.presentation.blockSignals(False);self.only_current.setChecked(False)
        self.fit_choice.setVisible(stage=='fit');self.fit_choice_label.setVisible(stage=='fit');self.refresh_participants();self.draw(preserve=True);self.sync_tools();return result

    def open_figure(self,identifier,save=True):
        result=super().open_figure(identifier,save)
        if getattr(self,'_practical_ready',False) and self.stage=='track' and self.presentation.currentData()!='stack':
            self.presentation.setCurrentIndex(self.presentation.findData('stack'));self.only_current.setChecked(False);self.draw()
        return result

    def set_mode(self,mode):
        if not getattr(self,'_practical_ready',False):return super().set_mode(mode)
        if mode=='data_pan':mode='page_pan'
        if mode=='point':mode='select_badpoint'
        bad=mode=='select_badpoint' or mode.startswith('screen_')
        if bad and (self.stage!='clean' or not self.bad_enabled.isChecked()):return
        actual=mode
        if mode in ('data_zoom','data_pan'):
            target='ZOOM' if mode=='data_zoom' else 'PAN'
            same=getattr(self.plot.toolbar.mode,'name','')==target
        else:same=self.mode==mode
        if same and mode!='browse':actual='browse'
        self.page_view.set_tool()
        if actual in ('page_in','page_out','page_pan'):
            super().set_mode('browse');self.mode=actual;self.page_view.set_tool({'page_in':'in','page_out':'out','page_pan':'pan'}[actual])
        elif actual in ('data_zoom','data_pan'):
            super().set_mode('browse');getattr(self.plot.toolbar,'zoom' if actual=='data_zoom' else 'pan')()
        else:super().set_mode(actual)
        self.sync_tools();self.status_text.setText({'browse':'普通鼠标','select_badpoint':'选择坏点'}.get(actual,self.operative_actions[actual].text() if actual in self.operative_actions else '选择区域'))

    def sync_tools(self):
        if not getattr(self,'_practical_ready',False):return
        native=getattr(self.plot.toolbar.mode,'name','');active='data_zoom' if native=='ZOOM' else 'data_pan' if native=='PAN' else self.mode
        for mode,action in self.operative_actions.items():action.blockSignals(True);action.setChecked(mode==active);action.blockSignals(False)
        for mode,button in self.bad_buttons.items():button.blockSignals(True);button.setChecked(mode==active);button.setEnabled(self.bad_enabled.isChecked());button.blockSignals(False)

    def zoom_page(self,key):
        if key!='reset':return self.set_mode('page_'+key)
        before=self.capture_view();self.page_view.reset();self.set_mode('browse');self.commit_view(before,'画布复原');self.status_text.setText('画布 100%')

    def capture_view(self):
        value=super().capture_view()
        if hasattr(self,'page_view'):
            center=self.page_view.mapToScene(self.page_view.viewport().rect().center());value['page_view']=dict(factor=self.page_view.factor,center=[center.x(),center.y()])
        return value

    def restore_view(self,state):
        super().restore_view(state)
        if hasattr(self,'page_view') and state.get('page_view'):
            page=state['page_view'];self.page_view.set_zoom(page['factor'],QC.QPointF(*page['center']))

    def page_gesture_finished(self):
        if getattr(self,'_page_before',None):before=self._page_before;self._page_before=None;self.commit_view(before,'画布视区')

    def adapt_view(self,target):
        if target=='home' and hasattr(self,'page_view'):self.page_view.reset()
        return super().adapt_view(target)

    def bad_enabled_changed(self,enabled):
        self.clear_bad_candidates()
        for button in getattr(self,'bad_buttons',{}).values():button.setEnabled(enabled)
        if getattr(self,'_practical_ready',False) and (self.mode=='select_badpoint' or self.mode.startswith('screen_')):self.set_mode('browse')
        elif getattr(self,'_practical_ready',False):self.draw(preserve=True)

    def clear_bad_candidates(self):
        self.bad_pending={}
        if hasattr(self,'bad_note'):self.bad_note.setText('待移除 0 个点');self.bad_confirm.setEnabled(False)

    def update_bad_candidates(self):
        count=sum(len(value['indices']) for value in self.bad_pending.values());self.bad_note.setText(f'待移除 {count} 个点');self.bad_confirm.setEnabled(bool(count));self.draw(preserve=True)

    def region_selected(self,vertices):
        if not getattr(self,'_practical_ready',False):return super().region_selected(vertices)
        if self.stage!='clean' or not self.bad_enabled.isChecked():return
        vertices=np.asarray(vertices,float)
        if len(vertices)<3:return
        path=MPath(np.vstack([vertices,vertices[0]]),closed=True);targets={sp.id for sp in self.targets()}
        for sp in self.visible:
            if sp.id not in targets:continue
            reference=screen_reference_y(sp)
            mask=path.contains_points(np.c_[sp.data.x,self.transform(sp,reference)],radius=1e-10)&np.isfinite(reference)
            if mask.any():
                pending=self.bad_pending.setdefault(sp.id,dict(step=sp.data.id,indices=set()));pending['indices'].update(np.flatnonzero(mask).tolist())
        self.update_bad_candidates()

    def confirm_bad_points(self):
        if self.stage!='clean' or not self.bad_enabled.isChecked():return
        for sid,record in self.bad_pending.items():
            if self.project.spectrum(sid).data.id!=record['step']:raise ValueError('数据版本已变化，请重新选择坏点。')
        identifier=uid();operations={}
        for sid,record in self.bad_pending.items():
            mask=np.zeros(len(self.project.spectrum(sid).data.x),bool);mask[list(record['indices'])]=True
            if mask.any():operations[sid]=dict(kind='mask',id=identifier,name='移除坏点',ranges=index_ranges(mask),active=True,visible=False)
        if operations:self.clear_bad_candidates();self.apply_data_ops(operations,'移除坏点：Y 置空')

    def draw(self,preserve=False):
        if getattr(self,'document_mode',None)=='result_table':return
        super().draw(preserve)
        if not getattr(self,'_practical_ready',False):return
        for sid,record in self.bad_pending.items():
            sp=self.project.spectrum(sid)
            if sp.data.id!=record['step'] or sid not in {s.id for s in self.visible}:continue
            indices=np.array(sorted(record['indices']),int)
            self.plot.ax.plot(sp.data.x[indices],self.transform(sp,sp.data.y[indices]),'o',mfc='none',mec='#ba4d3e',ms=5,zorder=25)
        self.sync_tools();self.plot.canvas.draw_idle()

    def canvas_click(self,event):
        if not getattr(self,'_practical_ready',False):return super().canvas_click(event)
        if self.mode=='select_badpoint':
            if event.button!=1 or self.stage!='clean' or not self.bad_enabled.isChecked():return
            hit=self.nearest_hit(event)
            if hit:
                sp,index=hit
                if sp not in self.targets():return
                record=self.bad_pending.setdefault(sp.id,dict(step=sp.data.id,indices=set()));record['indices'].symmetric_difference_update({index});self.plot.canvas.setFocus();self.update_bad_candidates()
            return
        if self.mode=='draw_text' and event.button==1 and event.inaxes is self.plot.ax:
            text,ok=QW.QInputDialog.getText(self,'添加文字','文字')
            if ok and text:
                before=self.capture_view();position=self.plot.ax.transAxes.inverted().transform((event.x,event.y));self.current_view().setdefault('annotations',[]).append(dict(id=uid(),text=text,position=position.tolist(),fontsize=12,color='#333'));self.commit_view(before,'添加文字',redraw=True)
            return
        if self.stage=='fit' and self.mode=='peak' and self.current(False):
            sp=self.current();self.ensure_spectrum_editable(sp);old=self.handles;self.handles=[h for h in old if h['sid']==sp.id]
            try:return super().canvas_click(event)
            finally:self.handles=old;self.draw(preserve=True)
        return super().canvas_click(event)

    def nearest_spectrum(self,event):
        if getattr(self,'_practical_ready',False) and self.stage=='fit' and self.mode=='peak':return self.current(False)
        return super().nearest_spectrum(event)

    def canvas_motion(self,event):
        gesture=getattr(self,'draw_gesture',None)
        if gesture and gesture['mode']=='draw_line' and event.x is not None and event.key and 'shift' in event.key:
            original=(event.x,event.y);a=gesture['start']
            if abs(event.x-a[0])>=abs(event.y-a[1]):event.y=a[1]
            else:event.x=a[0]
            try:return super().canvas_motion(event)
            finally:event.x,event.y=original
        return super().canvas_motion(event)

    def draw_shape_preview(self):
        gesture=getattr(self,'draw_gesture',None)
        if gesture and gesture['mode'] in ('draw_line','draw_arrow','draw_freehand'):
            from matplotlib.lines import Line2D
            if getattr(self,'_shape_artist',None):
                try:self._shape_artist.remove()
                except (ValueError,NotImplementedError):pass
            p=self.plot.ax.transData.inverted().transform(gesture.get('samples',[gesture['start'],gesture['end']]))
            self._shape_artist=Line2D(p[:,0],p[:,1],color='#b49762',lw=1.2,zorder=25);self.plot.ax.add_line(self._shape_artist);self.plot.canvas.draw_idle();return
        if gesture and gesture['mode'].startswith('draw_') and gesture['mode'] not in ('draw_line','draw_arrow','draw_freehand'):
            self.draw_gesture=dict(gesture,mode=gesture['mode'].replace('draw_','screen_'))
            try:return super().draw_shape_preview()
            finally:self.draw_gesture=gesture
        return super().draw_shape_preview()

    def run_fit(self,current_only=False,advance=False):
        if getattr(self,'data_version','current')=='raw':raise ValueError('原始备份只读；请切换到当前工作数据后拟合。')
        return Workbench.run_fit(self,current_only=current_only,advance=advance)

    def eventFilter(self,obj,event):
        if getattr(self,'_practical_ready',False) and event.type()==QC.QEvent.KeyPress:
            if obj in (self.sheet,self.sheet.horizontalHeader()) and event.key()==QC.Qt.Key_Delete:self.invoke(self.delete_sheet_columns);return True
            if obj is self.plot.canvas:
                if event.key()==QC.Qt.Key_Escape:self.clear_bad_candidates();self.page_view.set_tool()
                if event.key() in (QC.Qt.Key_Delete,QC.Qt.Key_Space) and self.mode=='select_badpoint':self.invoke(self.confirm_bad_points);return True
            if obj in (self.page_view,self.page_view.viewport()) and event.key()==QC.Qt.Key_Escape:self.set_mode('browse');return True
        return super().eventFilter(obj,event)

    def graph_context(self,pos,widget=None):
        menu=QW.QMenu(self);menu.addAction('画布复原 100%',lambda:self.zoom_page('reset'));menu.addAction('适配整个画布',lambda:self.aspect_host.fit(self.project.style['width']/self.project.style['height']));menu.addAction('图形属性…',self.open_graph_properties);menu.addSeparator();menu.addAction('保存图件到项目…',lambda:self.invoke(self.new_figure));menu.addAction('导出高清图形…',self.plot.toolbar.save_figure);menu.exec_((widget or self.plot.canvas).mapToGlobal(pos))

    def refresh_track_rows(self):
        super().refresh_track_rows()
        if not getattr(self,'_practical_ready',False):return
        self.track_rows.blockSignals(True)
        for i in range(self.track_rows.topLevelItemCount()):
            item=self.track_rows.topLevelItem(i);button=self.track_rows.itemWidget(item,1)
            if button:button.setIconSize(QC.QSize(25,25));button.setFixedSize(33,31)
        self.track_rows.blockSignals(False)

    def refresh_tree(self,select=None,checked=None):
        result=super().refresh_tree(select,checked)
        if not getattr(self,'_practical_ready',False):return result
        for document in self.workspace_state.get('documents',[]):
            if document['project']!=self.active_project or document.get('archived'):continue
            item=QW.QTreeWidgetItem([document['name'],document['kind_label']]);item.setData(0,QC.Qt.UserRole,('result_table',document['table']));item.setIcon(0,icon('table','#9bb9c9'));self.contents.addTopLevelItem(item)
        self.refresh_participants();return result

    def save_result_table(self,kind,name=None):
        spectra=self.workspace_spectra();by_id={sp.id:sp for sp in spectra};rows=[]
        if kind=='fit':
            columns=['原文件名','X','数据组','峰','峰位','FWHM','峰高','面积','数据版本']
            for sp in spectra:
                fit=Workbench.latest_fit(self,sp)
                if fit:
                    for i,p in enumerate(fit['peaks']):rows.append([sp.name,sp.metadata.get('sequence_value'),self.project.group_name(sp),i+1,p['center'],p['fwhm'],p['height'],p.get('area'),fit['step_id']])
        else:
            tracks=[t for t in self.project.tracks if set(t['order']).intersection(by_id)];columns=['原文件名','X','数据组','单位']+[t['name'] for t in tracks]
            for sp in spectra:rows.append([sp.name,sp.metadata.get('sequence_value'),self.project.group_name(sp),sp.metadata.get('sequence_unit','')]+[t.get('points',{}).get(sp.id,{}).get('x') for t in tracks])
            if not tracks:rows=[]
        if not rows:raise ValueError('当前项目没有可保存的'+('拟合' if kind=='fit' else '追踪')+'结果。')
        label='拟合数据' if kind=='fit' else '追踪数据';name=name or label+' '+str(1+sum(d.get('kind')==kind for d in self.workspace_state.get('documents',[])))
        table=dict(id=uid(),name=name,columns=columns,rows=json_ready(rows),source=dict(kind='speake_result',project=self.project.id),metadata=dict(speake_project=self.active_project,artifact_kind=kind,source_versions={sp.id:sp.data.id for sp in spectra}),roles={})
        self.project.tables.append(table);document=dict(id=uid(),project=self.active_project,name=name,kind=kind,kind_label=label,table=table['id']);self.workspace_state.setdefault('documents',[]).append(document);self.mark_dirty('保存结果表到项目');self.refresh_tree();self.open_result_table(table['id']);return table

    def open_result_table(self,identifier):
        table=next(t for t in self.project.tables if t['id']==identifier);self.save_current_figure();self.result_document=identifier;self.result_model.clear();self.result_model.setHorizontalHeaderLabels([str(c) for c in table['columns']])
        for row in table['rows']:
            items=[]
            for value in row:
                item=QG.QStandardItem('' if value is None else f'{value:.9g}' if isinstance(value,(int,float)) else str(value));item.setTextAlignment(QC.Qt.AlignRight|QC.Qt.AlignVCenter if isinstance(value,(int,float)) else QC.Qt.AlignLeft|QC.Qt.AlignVCenter);items.append(item)
            self.result_model.appendRow(items)
        self.document_mode='result_table';self.document_stack.setCurrentIndex(self.result_page_index);self.sheet_description.setText(table['name']+'\n已保存的独立结果表');self.sheet_sources.clear();self.merge_x_box.hide();self.sheet_links_note.setText('结果表保存在当前项目中；计算使用的原始数据和步骤版本同时保留。');self.right_stack.setCurrentIndex(self.sheet_inspector_index);self.remember_session()

    def content_clicked(self,item,col):
        data=item.data(0,QC.Qt.UserRole)
        if data and data[0]=='result_table':return self.open_result_table(data[1])
        return super().content_clicked(item,col)

    def remember_session(self):
        super().remember_session()
        if getattr(self,'document_mode',None)=='result_table':self.workspace_state['sessions'][self.active_project]['result_document']=self.result_document

    def restore_session(self):
        result=super().restore_session()
        if getattr(self,'_practical_ready',False):
            session=self.workspace_state.get('sessions',{}).get(self.active_project,{})
            if session.get('mode')=='result_table' and any(t['id']==session.get('result_document') for t in self.project.tables):self.open_result_table(session['result_document'])
        return result

    def reset_workspace(self):
        if getattr(self,'_practical_ready',False):
            self.clear_bad_candidates();self.result_document=None;self.document_mode='graph';self.result_model.clear();self.page_view.reset();self.page_view.set_tool()
        return super().reset_workspace()
