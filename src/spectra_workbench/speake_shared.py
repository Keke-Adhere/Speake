"""Shared scientific data and independently editable figure documents.

Switching a tool never changes data identity or silently makes another copy.
Figure inputs are persistent references; hidden inputs are presentation only.
"""
import copy
from pathlib import Path
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from .app import Workbench
from .speake_data import STAGES,group_spectra
from .speake_widgets import CaptionBar,icon

class SharedWorkspaceMixin:
    def build_ui(self):
        super().build_ui()
        brand=self.logo.parentWidget();self.removeToolBar(brand);brand.hide();self.removeToolBarBreak(self.mainbar)
        self.setWindowFlags(self.windowFlags()|QC.Qt.FramelessWindowHint)
        asset=Path(__file__).parent/'assets'/'speake.png'
        app_icon=asset.with_suffix('.ico');self.setWindowIcon(QG.QIcon(str(app_icon if app_icon.exists() else asset)))
        self.caption=CaptionBar(self,asset);self.setMenuWidget(self.caption)
        self.mainbar.setStyleSheet('QToolBar {border:0;background:#303030;} QToolBar > QWidget {background:transparent;} QToolButton#mainMenuEntry {background:transparent;border:0;padding:5px 10px;} QToolButton::menu-indicator {image:none;width:0;}')
        for action in self.mainbar.actions():
            widget=self.mainbar.widgetForAction(action)
            if widget is not None and type(widget) is QW.QWidget and widget.sizePolicy().horizontalPolicy()==QW.QSizePolicy.Expanding:
                widget.setObjectName('navigationSpacer');widget.setStyleSheet('background:#303030;border:0;')
        for action in self.edit_menu.actions():
            if action.text() in ('撤销数据处理','重做数据处理'):
                undo=action.text().startswith('撤销');action.setText('撤销' if undo else '重做');action.setIcon(icon('undo' if undo else 'redo'))
        self.pull_button.hide()
        self.raw_layout.itemAt(4).widget().hide() # reversible removal is in Edit / context menu
        for label in self.raw_page.findChildren(QW.QLabel):
            if '原始备份只读' in label.text():label.setText('五个功能区共用数据组。原始备份与各步处理结果保存在项目中；图件只控制显示。')
        self.contents_label.setText('项目内容');self.contents.setIndentation(17);self.contents.setUniformRowHeights(True)
        asset_url=(Path(__file__).parent/'assets').as_posix()
        self.contents.setStyleSheet('QTreeView::item {height:30px;} QTreeView::branch:has-children:closed {image:url('+asset_url+'/branch-right.svg);} QTreeView::branch:has-children:open {image:url('+asset_url+'/branch-down.svg);}')
        self.contents.header().setStretchLastSection(False);self.contents.header().setSectionResizeMode(0,QW.QHeaderView.Stretch);self.contents.header().setSectionResizeMode(1,QW.QHeaderView.ResizeToContents)
        self.left_split.widget(0).setMinimumHeight(90);self.left_split.widget(1).setMinimumHeight(150)
        self.splitter.widget(0).setMinimumWidth(165);self.splitter.widget(1).setMinimumWidth(300);self.splitter.widget(2).setMinimumWidth(235);self.setMinimumSize(920,560)
        self.scope.setItemText(1,'当前图件显示的谱');self.scope.setItemText(2,'当前数据组中显示的谱')
        self.spacing_mode=QW.QComboBox();self.spacing_mode.addItem('自由堆叠（可上下拖动曲线）','free');self.spacing_mode.addItem('指定距离堆叠','fixed');self.spacing_mode.currentIndexChanged.connect(self.spacing_changed)
        self.display_panel.layout().insertWidget(1,self.spacing_mode)
        self.version_choice=QW.QComboBox();self.version_choice.addItem('当前工作数据（含处理步骤）','current');self.version_choice.addItem('v0 原始备份（只读预览）','raw');self.version_choice.currentIndexChanged.connect(self.version_changed)
        self.display_panel.layout().insertWidget(0,self.version_choice)
        self.data_version='current';self.curve_selection=set()
        # General drawing objects are annotations. Cleaning masks are separate.
        toolbar=self.plot.toolbar;toolbar.addSeparator()
        for name,key,callback in [('文字注释','text',self.add_annotation),('绘制线条','line',lambda:self.set_mode('draw_line')),('绘制圆形','circle',lambda:self.set_mode('draw_circle')),('绘制正方形','square',lambda:self.set_mode('draw_square')),('绘制自由多边形','polygon',lambda:self.set_mode('draw_polygon')),('自由绘制','lasso',lambda:self.set_mode('draw_free'))]:
            action=self.action(name,callback);action.setIcon(icon(key));toolbar.addAction(action)
        status=self.centralWidget().layout().itemAt(self.centralWidget().layout().count()-1).layout()
        for widget in (self.progress,self.cancel_button,self.status_text):status.removeWidget(widget)
        status.addWidget(self.status_text,1);status.addWidget(self.cancel_button);status.addWidget(self.progress)
        grip=QW.QSizeGrip(self.centralWidget());status.addWidget(grip)
        self._shared_ui=True
        self.splitter.setSizes([230,900,300]);self.refresh_tree();self.update_title();self.scale_navigation()

    def project_menu(self,pos):
        menu=QW.QMenu(self.project_tree)
        menu.addAction(icon('folder'),'新建子项目…',lambda:self.invoke(self.new_subproject))
        menu.exec_(self.project_tree.viewport().mapToGlobal(pos))

    def check_key(self):return self.active_project+':shared'
    def figure_visible_ids(self,figure=None):
        figure=figure or self.figure_record()
        if figure is None:return None
        available={s.id for s in self.workspace_spectra()};hidden=set(figure.get('hidden',[]))
        return [sid for sid in figure['inputs'] if sid in available and sid not in hidden]
    def checked_ids(self):
        if not hasattr(self,'workspace_state'):return []
        ids=self.figure_visible_ids()
        if ids is not None:return ids
        available=[s.id for s in self.workspace_spectra()]
        stored=self.workspace_state.setdefault('checks',{}).get(self.check_key())
        return available if stored is None else [sid for sid in available if sid in stored]
    def figures(self):
        return [f for f in self.workspace_state['figures'] if f['project']==self.active_project and not f.get('archived')]
    def default_figures(self,group):
        ids=[s.id for s in group_spectra(self.project,group['id'])]
        return [self.make_figure(name+' · '+group['name'],ids,mode) for name,mode in [('堆叠预览','stack'),('单谱检查','single')]]
    def new_figure(self):
        original=self.figure_record();group=self.current_group()
        ids=list(original['inputs']) if original and self.document_mode=='graph' else [s.id for s in group_spectra(self.project,group['id'])] if group else []
        if not ids:raise ValueError('请先选择一个数据组或图件。')
        name,ok=QW.QInputDialog.getText(self,'保存图件','图件名称',text='新图件')
        if ok and name.strip():
            self.save_current_figure();figure=self.make_figure(name.strip(),ids,self.presentation.currentData());figure['view']=copy.deepcopy(self.current_view())
            if original:figure['hidden']=list(original.get('hidden',[]))
            self.mark_dirty('保存独立图件');self.open_figure(figure['id'])
    def tree_entries(self):
        iterator=QW.QTreeWidgetItemIterator(self.contents)
        while iterator.value():
            item=iterator.value();yield item;iterator+=1
    def remember_tree(self):
        if not getattr(self,'_tree_project',None):return
        self.workspace_state.setdefault('expanded',{})[self._tree_project]=[list(item.data(0,QC.Qt.UserRole)) for item in self.tree_entries() if item.childCount() and item.isExpanded()]
    def refresh_tree(self,select=None,checked=None):
        if not hasattr(self,'workspace_state'):return
        self.ensure_state()
        if checked is not None:
            figure=self.figure_record()
            if figure is not None:figure['hidden']=[sid for sid in figure['inputs'] if sid not in checked]
            else:self.workspace_state.setdefault('checks',{})[self.check_key()]=list(checked)
        if select:
            self.current_sid=select
            sp=next((s for s in self.project.spectra if s.id==select),None)
            if sp:self.active_group=sp.metadata.get('group_id')
        self._refreshing=True
        try:Workbench.refresh_tree(self,select=select,checked=self.checked_ids())
        finally:self._refreshing=False
        if not getattr(self,'_speake_ready',False):return
        if not getattr(self,'_skip_tree_memory',False):self.remember_tree()
        self._skip_tree_memory=False
        old=self.contents.currentItem();selection=old.data(0,QC.Qt.UserRole) if old else None
        self.project_tree.blockSignals(True);self.project_tree.clear()
        for project in self.workspace_state['projects']:
            item=QW.QTreeWidgetItem([project['name']]);item.setData(0,QC.Qt.UserRole,project['id']);item.setIcon(0,icon('folder','#ddc18a'));self.project_tree.addTopLevelItem(item)
            if project['id']==self.active_project:self.project_tree.setCurrentItem(item)
        self.project_tree.blockSignals(False);self.contents.blockSignals(True);self.contents.clear();self.contents_label.setText('项目内容');folder_items={}
        for folder in self.workspace_state['folders']:
            if folder.get('project')!=self.active_project or folder.get('archived'):continue
            item=QW.QTreeWidgetItem([folder['name'],'文件夹']);item.setData(0,QC.Qt.UserRole,('folder',folder['id']));item.setIcon(0,icon('folder','#ddc18a'));self.contents.addTopLevelItem(item);folder_items[folder['id']]=item
        for group in self.workspace_groups():
            item=QW.QTreeWidgetItem([group['name'],'数据组']);item.setData(0,QC.Qt.UserRole,('group',group['id']));item.setIcon(0,icon('table','#8cc5b1'));parent=folder_items.get(group.get('folder'))
            if parent is not None:parent.addChild(item)
            else:self.contents.addTopLevelItem(item)
            for spectrum in group_spectra(self.project,group['id']):
                child=QW.QTreeWidgetItem([spectrum.name,'数据']);child.setData(0,QC.Qt.UserRole,('spectrum',spectrum.id));child.setIcon(0,icon('table','#9bb9c9'));child.setToolTip(0,f'{len(spectrum.steps)} 个数据版本；原始备份 + 当前工作数据');item.addChild(child)
        self.figure_tabs.blockSignals(True)
        while self.figure_tabs.count():self.figure_tabs.removeTab(0)
        for figure in self.figures():
            image=icon('plot' if figure.get('presentation')!='single' else 'fit','#ddc18a');item=QW.QTreeWidgetItem([figure['name'],'图像']);item.setData(0,QC.Qt.UserRole,('figure',figure['id']));item.setIcon(0,image);self.contents.addTopLevelItem(item)
            item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable|QC.Qt.ItemIsTristate)
            hidden=set(figure.get('hidden',[]));available={sp.id:sp for sp in self.workspace_spectra()}
            for sid in figure['inputs']:
                if sid not in available:continue
                child=QW.QTreeWidgetItem([available[sid].name,'显示']);child.setData(0,QC.Qt.UserRole,('figure_input',figure['id'],sid));child.setFlags(child.flags()|QC.Qt.ItemIsUserCheckable);item.addChild(child);child.setCheckState(0,QC.Qt.Unchecked if sid in hidden else QC.Qt.Checked)
                child.setToolTip(0,'只控制本图件的曲线显示，不改变数据组或其他图件')
            index=self.figure_tabs.addTab(image,figure['name']);self.figure_tabs.setTabData(index,figure['id'])
            if figure['id']==self.active_figure:self.figure_tabs.setCurrentIndex(index)
        self.figure_tabs.blockSignals(False)
        expanded={tuple(key) for key in self.workspace_state.get('expanded',{}).get(self.active_project,[])}
        for item in self.tree_entries():
            key=item.data(0,QC.Qt.UserRole)
            if key:item.setExpanded(tuple(key) in expanded)
            if key==selection:self.contents.setCurrentItem(item)
            elif not selection and key==('figure',self.active_figure):self.contents.setCurrentItem(item)
        self._tree_project=self.active_project;self.contents.blockSignals(False);self.refresh_mask_list();self.update_sheet()
    def content_checked(self,item,col):
        if self.contents.signalsBlocked() or col!=0:return
        data=item.data(0,QC.Qt.UserRole)
        if not data or data[0] not in ('figure','figure_input'):return
        figure=next(f for f in self.figures() if f['id']==data[1])
        previous=list(figure.get('hidden',[]));hidden=set(previous)
        if data[0]=='figure_input':
            if item.checkState(0)==QC.Qt.Checked:hidden.discard(data[2])
            else:hidden.add(data[2])
        else:
            # Qt propagates a group check to children; read the resulting leaves.
            hidden={item.child(i).data(0,QC.Qt.UserRole)[2] for i in range(item.childCount()) if item.child(i).checkState(0)!=QC.Qt.Checked}
        figure['hidden']=[sid for sid in figure['inputs'] if sid in hidden];self.mark_dirty('调整图件曲线显隐')
        if previous!=figure['hidden']:
            self.command_past.append(dict(kind='visibility',figure=figure['id'],before=previous,after=list(figure['hidden']),label='调整图件曲线显隐'));self.command_future=[]
        if self.active_figure==figure['id']:self.scope_changed();self.draw(preserve=True)
    def content_clicked(self,item,col):
        data=item.data(0,QC.Qt.UserRole)
        if not data:return
        kind,key=data[:2]
        if kind in ('figure','figure_input'):
            if self.active_figure!=key or self.document_mode!='graph':self.open_figure(key)
            if kind=='figure_input':self.select_spectrum(data[2]);self.draw(preserve=True)
        elif kind=='group':self.active_group=key;members=group_spectra(self.project,key);self.current_sid=members[0].id if members else None;self.show_sheet()
        elif kind=='spectrum':self.select_spectrum(key);self.show_sheet()
    def remember_session(self):
        if not hasattr(self,'document_mode'):return
        self.remember_tree();self.workspace_state.setdefault('sessions',{})[self.active_project]=dict(figure=self.active_figure,mode=self.document_mode,group=self.active_group,spectrum=self.current_sid,version=getattr(self,'data_version','current'))
    def project_selected(self,item,col):
        self.save_current_figure();self.remember_session();self.active_project=item.data(0,QC.Qt.UserRole);self.workspace_state['active_project']=self.active_project
        self.active_figure=None;self.current_sid=None;self.active_group=None;self.restore_session();self.refresh_tree();self.refresh_tracks();self.scope_changed();self.draw()
    def restore_session(self):
        session=self.workspace_state.get('sessions',{}).get(self.active_project,{})
        self.data_version=session.get('version','current');self.version_choice.blockSignals(True);self.version_choice.setCurrentIndex(max(0,self.version_choice.findData(self.data_version)));self.version_choice.blockSignals(False)
        self.active_group=session.get('group');self.current_sid=session.get('spectrum')
        figure=next((f for f in self.figures() if f['id']==session.get('figure')),None) or next(iter(self.figures()),None)
        if figure:self.open_figure(figure['id'],save=False)
        if session.get('mode')=='table':self.active_group=session.get('group');self.current_sid=session.get('spectrum');self.show_sheet()
    def set_stage(self,stage,save=True):
        if stage not in STAGES:return
        if save:self.save_current_figure()
        self.stage=stage;self.workspace_state['stage']=stage;self.pre_nav.select(stage);self.post_nav.select(stage)
        for nav in (self.pre_nav,self.post_nav):
            if stage not in nav.buttons:nav.group.setExclusive(False);[b.setChecked(False) for b in nav.buttons.values()];nav.group.setExclusive(True)
        self.right_stack.setCurrentIndex(0 if stage=='raw' else 1)
        if stage!='raw':self.tabs.setCurrentIndex({'clean':0,'fit':1,'track':2,'plot':3}[stage])
        layout=self.phase_layouts[stage];self.display_panel.setParent(None);layout.insertWidget(max(0,layout.count()-1),self.display_panel);self.display_panel.show();self.pull_button.hide();self.preview={};self.stop_selectors();self.mode='browse';self.drag_state=None
        # Keep selected project, data, figure and display mode through tool changes.
        self.update_sheet();self.refresh_tracks();self.scope_changed();self.update_title();self.draw(preserve=True)
    def save_current_figure(self):
        figure=self.figure_record()
        if figure and self.document_mode=='graph':
            figure['style']=copy.deepcopy(self.project.style);figure['presentation']=self.presentation.currentData();figure['current_spectrum']=self.current_sid;figure['view']['limits']=[list(self.plot.ax.get_xlim()),list(self.plot.ax.get_ylim())]
            # Never replace inputs by the visible subset. Hidden data stay linked.
    def open_figure(self,identifier,save=True):
        if save:self.save_current_figure()
        figure=next(f for f in self.figures() if f['id']==identifier);self.active_figure=identifier;self.project.style.update(copy.deepcopy(figure['style']));self.load_style_controls()
        ids=self.figure_visible_ids(figure);self.current_sid=figure.get('current_spectrum') if figure.get('current_spectrum') in ids else next(iter(ids),None)
        if self.current_sid:self.active_group=self.project.spectrum(self.current_sid).metadata.get('group_id')
        for control,value in [(self.presentation,figure.get('presentation','stack')),(self.plot_kind,figure['view'].get('plot_kind','line'))]:control.blockSignals(True);control.setCurrentIndex(max(0,control.findData(value)));control.blockSignals(False)
        self.only_current.blockSignals(True);self.only_current.setChecked(figure.get('presentation')=='single');self.only_current.blockSignals(False)
        self.document_mode='graph';self.document_stack.setCurrentIndex(0);self.figure_tabs.hide();self.refresh_tree();self.sync_spacing();self.draw();self.aspect_host.fit(self.project.style['width']/self.project.style['height']);self.update_position()
    def spacing_changed(self,*args):
        if not getattr(self,'_shared_ui',False):return
        before=self.capture_view();view=self.current_view()
        if self.spacing_mode.currentData()=='free':view['free_offsets']=dict(self.offsets)
        view['spacing_mode']=self.spacing_mode.currentData();self.sync_spacing();self.commit_view(before,'切换堆叠间距方式',redraw=True)
    def auto_offset(self):
        import numpy as np
        spectra=self.display_spectra() or self.workspace_spectra()
        span=1.2 if self.norm_view.isChecked() else max([float(np.ptp(s.data.y[np.isfinite(s.data.y)])) for s in spectra if np.isfinite(s.data.y).any()] or [1.])*1.12
        before=self.capture_view();self.offset.blockSignals(True);self.offset.setValue(span);self.offset.blockSignals(False);self.project.style['offset']=span
        figure=self.figure_record();order=figure['inputs'] if figure else [s.id for s in spectra]
        self.current_view()['free_offsets']={sid:i*span for i,sid in enumerate(order)};self.commit_view(before,'自动分布堆叠曲线',redraw=True)
    def restore_view(self,state):
        super().restore_view(state);self.sync_spacing()
    def apply_command(self,command,side):
        if command['kind']=='visibility':
            figure=next((f for f in self.workspace_state['figures'] if f['id']==command['figure']),None)
            if figure:figure['hidden']=list(command[side]);self.refresh_tree();self.draw(preserve=True);self.mark_dirty('撤销 / 重做图件显隐')
            return
        return super().apply_command(command,side)
    def run_fit(self):
        if getattr(self,'data_version','current')=='raw':raise ValueError('当前为原始备份预览，请切回当前工作数据后拟合。')
        return super().run_fit()
    def sync_spacing(self):
        if not hasattr(self,'spacing_mode'):return
        mode=self.current_view().get('spacing_mode','free');self.spacing_mode.blockSignals(True);self.spacing_mode.setCurrentIndex(max(0,self.spacing_mode.findData(mode)));self.spacing_mode.blockSignals(False);self.offset.setEnabled(mode=='fixed')
    def version_changed(self,*args):
        self.data_version=self.version_choice.currentData();self.selected_object=None;self.update_sheet();self.draw()
    def display_step(self,sp):return sp.steps[0] if getattr(self,'data_version','current')=='raw' else sp.data
    def update_sheet(self):
        super().update_sheet()
        if not hasattr(self,'sheet_model'):return
        import numpy as np
        raw=self.stage=='raw' or getattr(self,'data_version','current')=='raw'
        for control in (self.column_formula,self.formula_button,self.formula_scope):control.setEnabled(not raw and bool(self.sheet_model.specs))
        missing=sum(int(np.isnan(self.display_step(s).y).sum()) for s in self.sheet_model.specs)
        self.sheet_note.setText(f'{self.sheet_model.rowCount()} 行；Y 空值 {missing}。'+('原始备份只读预览。' if getattr(self,'data_version','current')=='raw' else '当前工作数据；原始数据工具内只读，清洗中可编辑 Y。' if self.stage=='raw' else '当前工作数据；X 保留，空值不参与计算。'))
    def show_sheet(self):
        super().show_sheet();self.figure_tabs.hide()
    def update_title(self):
        name=self.path.name if self.path else '未命名项目';text='Speake 光谱分析工具 1.0.0 — '+name+(' *' if self.dirty else '');self.setWindowTitle(text)
        if hasattr(self,'caption'):self.caption.title.setText(text)
        if hasattr(self,'document_label'):self.document_label.setText(name)
    def collect_settings(self):
        self.remember_session();super().collect_settings()
    def reset_workspace(self):
        self._tree_project=None;self.data_version='current';self.version_choice.blockSignals(True);self.version_choice.setCurrentIndex(0);self.version_choice.blockSignals(False);super().reset_workspace();self._skip_tree_memory=True;self.restore_session();self.refresh_tree();self.dirty=False;self.update_title()
    def archive_content(self):
        item=self.contents.currentItem();data=item.data(0,QC.Qt.UserRole) if item else None
        if data and data[0]=='figure_input':item.setCheckState(0,QC.Qt.Unchecked);return
        return super().archive_content()
    def scale_navigation(self):
        if not getattr(self,'_shared_ui',False):return
        scale=max(.85,min(1.05,self.width()/1360));font=QG.QFont('Microsoft YaHei UI');font.setPointSizeF(10.5*scale)
        for nav in (self.pre_nav,self.post_nav):
            width=0
            for key,b in nav.buttons.items():
                bw=round((126 if key in ('raw','clean') else 88)*scale);b.setFixedWidth(bw);b.setMinimumHeight(round(36*scale));b.setFont(font);b.setIconSize(QC.QSize(round(21*scale),round(21*scale)));width+=bw
            nav.setFixedWidth(width)
        # The vertical plot toolbar must fit a short, high-DPI work area.
        toolbar=self.plot.toolbar;actions=[a for a in toolbar.actions() if a.isVisible() and not a.isSeparator()];separators=sum(a.isSeparator() for a in toolbar.actions())
        row=max(19,min(32,(self.document_stack.height()-separators*7-10)//max(1,len(actions))-2));size=max(13,min(22,row-6));primary=size+8;toolbar.setIconSize(QC.QSize(size,size));toolbar.setFixedWidth(primary+12)
        for action in actions:
            widget=toolbar.widgetForAction(action)
            if isinstance(widget,QW.QToolButton):
                widget.setFixedHeight(row);widget.setIconSize(toolbar.iconSize())
                if widget.property('drawingSplit') or widget.property('vectorTool'):
                    widget.setProperty('primaryWidth',primary);widget.setFixedWidth(primary+8)
                else:widget.setFixedWidth(primary)
    def resizeEvent(self,event):
        super().resizeEvent(event);self.scale_navigation()
        if getattr(self,'_shared_ui',False):QC.QTimer.singleShot(0,self.scale_navigation)
    def showEvent(self,event):
        super().showEvent(event)
        screen=self.screen() or QW.QApplication.primaryScreen();rect=screen.availableGeometry();self.setMinimumSize(min(920,rect.width()-24),min(560,rect.height()-64))
    def nativeEvent(self,eventType,message):
        import sys
        if sys.platform=='win32' and not self.isMaximized():
            import ctypes
            from ctypes import wintypes
            msg=wintypes.MSG.from_address(int(message))
            if msg.message==0x84: # WM_NCHITTEST: native resize at the frameless edges
                from .window_chrome import native_resize_hit
                x=ctypes.c_short(msg.lParam&0xffff).value;y=ctypes.c_short((msg.lParam>>16)&0xffff).value
                hit=native_resize_hit(int(self.winId()),x,y)
                if hit:return True,hit
        return super().nativeEvent(eventType,message)
    def pull_data(self,group_ids=None):
        # Compatibility for scripts: selecting existing data no longer duplicates it.
        if not isinstance(group_ids,list):return
        group=next((g for g in self.workspace_groups() if g['id'] in group_ids),None)
        if group:
            self.active_group=group['id'];figure=next((f for f in self.figures() if any(sid in f['inputs'] for sid in [s.id for s in group_spectra(self.project,group['id'])])),None)
            if figure:self.open_figure(figure['id'])
    def new_folder(self):
        name,ok=QW.QInputDialog.getText(self,'新建文件夹','名称')
        if ok and name.strip():
            from .core import uid
            self.workspace_state['folders'].append(dict(id=uid(),name=name.strip(),project=self.active_project,stage=self.stage));self.mark_dirty('新建共享文件夹');self.refresh_tree()
    def content_menu(self,pos):
        item=self.contents.itemAt(pos);data=item.data(0,QC.Qt.UserRole) if item else None;menu=QW.QMenu(self)
        if data and data[0] in ('group','spectrum','figure','folder'):
            menu.addAction('重命名…',lambda:self.invoke(self.rename_selected));menu.addAction('移除',lambda:self.invoke(self.archive_content))
            if data[0]=='group':
                sub=menu.addMenu('移入文件夹')
                for folder in self.workspace_state['folders']:
                    if folder['project']==self.active_project and not folder.get('archived'):sub.addAction(folder['name'],lambda checked=False,fid=folder['id'],gid=data[1]:self.move_group_folder(gid,fid))
                sub.addAction('项目根目录',lambda:self.move_group_folder(data[1],None))
        menu.addAction(icon('folder'),'新建文件夹…',self.new_folder);menu.addAction(icon('page'),'保存当前图件…',lambda:self.invoke(self.new_figure));menu.addAction(icon('undo'),'撤销',lambda:self.invoke(self.undo));menu.addAction(icon('redo'),'重做',lambda:self.invoke(self.redo));menu.exec_(self.contents.viewport().mapToGlobal(pos))
