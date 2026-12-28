"""Confirmed tracking workflow, sparse result documents and left-only folding."""
import copy
import re
from pathlib import Path
import numpy as np
from matplotlib import colormaps
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from .core import uid, now, json_ready, candidates
from .guided_peaks import sampled_path, point_path_distance, horizontal_distance
from .widgets import fill_table
from .speake_widgets import icon
from .tracking_data import (prepare_track, ordered_track_ids, rebuild_guides,
                            add_anchor, record_point, finite_point, rewind_point,
                            result_rows, track_snapshot)


class CompactNumber(QW.QDoubleSpinBox):
    def textFromValue(self, value):return f'{value:g}'


class ProjectPanelStack(QW.QStackedWidget):
    def minimumSizeHint(self):return QC.QSize(28, 0)


class TrackingWorkbenchMixin:
    def __init__(self):
        self._tracking_ready=False;self._tracking_armed=False;self._track_pick=None
        self._point_redo=[];self._tracking_drag=None;self._track_result_rows=[]
        super().__init__()
        if self.stage=='track':self.set_mode('idle')

    def build_ui(self):
        super().build_ui()
        self.configure_tracking_panel();self.configure_left_fold()
        self._tracking_ready=True;self.refresh_tracks();self.sync_track_controls()
        pointer=self.operative_actions['browse'];pointer.triggered.disconnect()
        pointer.triggered.connect(lambda checked=False:self.set_mode('idle' if self.mode=='browse' else 'browse'))
        self.track_rows.installEventFilter(self);self.track_rows.viewport().installEventFilter(self)

    def configure_left_fold(self):
        left=self.splitter.widget(0);sizes=self.splitter.sizes()
        stack=ProjectPanelStack();self.splitter.replaceWidget(0,stack);stack.addWidget(left)
        rail=QW.QWidget();layout=QW.QVBoxLayout(rail);layout.setContentsMargins(1,2,1,2)
        self.left_restore=QW.QToolButton();self.left_restore.setText('›');self.left_restore.setToolTip('展开项目栏');self.left_restore.setFixedSize(26,28);self.left_restore.clicked.connect(lambda:self.fold_left(False));layout.addWidget(self.left_restore);layout.addStretch();stack.addWidget(rail)
        self.left_panel_stack=stack;self._left_width=self.workspace_state.get('left_width',sizes[0] or 240)
        self.left_fold=QW.QToolButton();self.left_fold.setText('‹');self.left_fold.setToolTip('收起项目栏');self.left_fold.setFixedSize(26,28);self.left_fold.clicked.connect(lambda:self.fold_left(True));self.left_split.widget(0).layout().itemAt(0).layout().addWidget(self.left_fold)
        self.fold_left(bool(self.workspace_state.get('left_collapsed',False)),save=False)

    def fold_left(self,collapsed,save=True):
        sizes=self.splitter.sizes();stack=self.left_panel_stack
        stack.show()
        if collapsed:
            if stack.currentIndex()==0:self._left_width=max(165,sizes[0])
            stack.setCurrentIndex(1);stack.setMinimumWidth(28);stack.setMaximumWidth(28)
            self.splitter.setSizes([28,sizes[1]+max(0,sizes[0]-28),sizes[2]])
        else:
            stack.setMaximumWidth(16777215);stack.setMinimumWidth(165);stack.setCurrentIndex(0)
            self.splitter.setSizes([self._left_width,max(300,sum(sizes)-self._left_width-sizes[2]),sizes[2]])
        self.workspace_state['left_collapsed']=bool(collapsed)
        self.workspace_state['left_width']=self._left_width
        if save:self.mark_dirty('收起 / 展开项目栏')

    def configure_tracking_panel(self):
        layout=self.phase_layouts['track']
        while layout.count():
            item=layout.takeAt(0)
            if item.widget():item.widget().setParent(self._legacy_bin)
        self.track_header=QW.QGroupBox('追踪');box=QW.QVBoxLayout(self.track_header);box.setContentsMargins(8,8,8,8)
        self.track_rows.setParent(self.track_header);self.track_rows.setHeaderLabels(['','轨迹','配色']);self.track_rows.setColumnCount(3);self.track_rows.setRootIsDecorated(False);self.track_rows.setMinimumHeight(90);self.track_rows.setMaximumHeight(130)
        header=self.track_rows.header();header.setStretchLastSection(False)
        for col in range(3):header.setSectionResizeMode(col,QW.QHeaderView.Fixed)
        self.track_rows.setColumnWidth(0,30);self.track_rows.setColumnWidth(1,110);self.track_rows.setColumnWidth(2,56)
        self.track_rows.setStyleSheet('QHeaderView::section {font-weight:600;} QTreeWidget {outline:0;}')
        self.track_rows.headerItem().setIcon(0,icon('lock'))
        try:self.track_rows.itemClicked.disconnect()
        except TypeError:pass
        self.track_rows.itemClicked.connect(lambda item,col:self.activate_track(item.data(1,QC.Qt.UserRole)))
        box.addWidget(self.track_rows);row=QW.QHBoxLayout();self.connect_tracks.setParent(self.track_header);self.connect_tracks.setText('连接辅助线');row.addWidget(self.connect_tracks);row.addStretch();self.add_track_button.setParent(self.track_header);self.add_track_button.setText('+');self.add_track_button.setFixedSize(30,30);row.addWidget(self.add_track_button);box.addLayout(row);layout.addWidget(self.track_header)
        self.track_flow=QW.QGroupBox('引导线与寻峰');pl=QW.QVBoxLayout(self.track_flow);pl.setSpacing(12)
        self.track_state_label=QW.QLabel();self.track_state_label.setMinimumHeight(36);self.track_state_label.setWordWrap(True);pl.addWidget(self.track_state_label)
        def title(label):
            w=QW.QLabel(label);w.setStyleSheet('font-weight:600;color:#dfbf7e;');pl.addWidget(w)
        title('① 标记峰位')
        row=QW.QHBoxLayout();self.point_mark_button=QW.QPushButton('建立峰值点');self.point_mark_button.setCheckable(True);self.point_mark_button.clicked.connect(lambda:self.invoke(lambda:self.set_mode('mark')))
        self.guide_button=QW.QPushButton('建立引导线');self.guide_button.setCheckable(True);self.guide_button.clicked.connect(lambda:self.invoke(self.create_guide));row.addWidget(self.point_mark_button);row.addWidget(self.guide_button);pl.addLayout(row)
        self.mark_options=QW.QStackedWidget();self.mark_options.setSizePolicy(QW.QSizePolicy.Expanding,QW.QSizePolicy.Fixed)
        point_page=QW.QWidget();form=QW.QFormLayout(point_page);form.setContentsMargins(0,0,0,0)
        self.track_point_size=CompactNumber();self.track_point_size.setRange(1,12);self.track_point_size.setDecimals(1);self.track_point_size.setValue(float(self.project.settings.get('tracking',{}).get('marker_size',3)));self.track_point_size.valueChanged.connect(self.track_size_changed);form.addRow('点大小 / pt',self.track_point_size);self.mark_options.addWidget(point_page)
        guide_page=QW.QWidget();form=QW.QFormLayout(guide_page);form.setContentsMargins(0,0,0,0);self.guide_kind=QW.QComboBox();self.guide_kind.addItem('曲线','curve');self.guide_kind.addItem('直线','straight');self.guide_kind.currentIndexChanged.connect(self.guide_kind_changed);form.addRow('连线方式',self.guide_kind);self.mark_options.addWidget(guide_page);pl.addWidget(self.mark_options)
        title('② 寻峰')
        form=QW.QFormLayout();self.search_method=QW.QComboBox();self.search_method.addItem('搜索半径','radius');self.search_method.addItem('横向搜索','horizontal');self.search_method.currentIndexChanged.connect(self.search_options_changed);form.addRow('搜索方式',self.search_method)
        old=self.radius;self.radius=CompactNumber();self.radius.setRange(.000001,1e9);self.radius.setDecimals(6);self.radius.setValue(12);old.setParent(self._legacy_bin);self.radius.valueChanged.connect(self.search_options_changed);self.search_value_label=QW.QLabel('搜索半径');form.addRow(self.search_value_label,self.radius);pl.addLayout(form)
        self.guide_find_button=QW.QPushButton('寻峰');self.guide_find_button.setObjectName('primaryButton');self.guide_find_button.setMinimumHeight(36);self.guide_find_button.clicked.connect(lambda:self.invoke(self.find_along_guide));pl.addWidget(self.guide_find_button)
        title('③ 结果查看与保存')
        row=QW.QHBoxLayout();self.track_table_button=QW.QPushButton('峰位序列表');self.track_table_button.clicked.connect(lambda:self.invoke(lambda:self.save_result_table('track')));row.addWidget(self.track_table_button);self.track_export_button=QW.QPushButton('导出 CSV…');self.track_export_button.clicked.connect(lambda:self.invoke(self.export_current_track));row.addWidget(self.track_export_button);pl.addLayout(row);layout.addWidget(self.track_flow);layout.addStretch()
        self.snap.setChecked(True);self.track_symbol.setCurrentText('o');self.track_gray.hide();self.guide_visible.hide();self.participants_box.setParent(self._legacy_bin);self.phase_layouts[self.stage].insertWidget(0,self.participants_box);self.participants_box.show()
        self.participants.setMaximumHeight(166)
        self.result_model.itemChanged.connect(self.edit_track_result)

    def guide_kind_changed(self):
        tr=self.current_track()
        if tr and not tr.get('locked'):
            tr['guide_kind']=self.guide_kind.currentData();self.mark_dirty('引导连线方式');self.draw(preserve=True)

    def search_options_changed(self):
        tr=self.current_track()
        horizontal=self.search_method.currentData()=='horizontal'
        self.search_value_label.setText('左右距离' if horizontal else '搜索半径')
        if tr and not tr.get('locked'):
            tr['search_mode']=self.search_method.currentData();tr['search_radius']=self.radius.value();self.mark_dirty('寻峰参数')

    def track_order(self,tr):
        figure=self.figure_record() if hasattr(self,'workspace_state') else None
        return ordered_track_ids(tr,tr.get('display_order') or (figure['inputs'] if figure else None))

    def tracking_enabled(self):
        tr=self.current_track()
        return bool(self._tracking_armed and self.stage=='track' and self.document_mode=='graph' and tr and not tr.get('locked') and self.mode in ('track','guide','mark') and not self.busy)

    def activate_track(self,identifier):
        tr=next((t for t in self.project.tracks if t['id']==identifier),None)
        if not tr:return
        self.track_combo.blockSignals(True);self.track_combo.setCurrentIndex(self.track_combo.findData(identifier));self.track_combo.blockSignals(False)
        self._tracking_armed=not tr.get('locked');self._track_pick=None;self._tracking_drag=None
        self.track_changed();self.set_mode('track' if self._tracking_armed else 'idle')
        self.plot.canvas.setFocus()

    def create_track(self,name):
        targets=self.display_spectra()
        if not targets:raise ValueError('请先选择参与追踪的曲线。')
        available={s.id for s in self.workspace_spectra()};previous=next((t for t in reversed(self.project.tracks) if available.intersection(t['order'])),None)
        if previous and not previous.get('locked'):self.set_track_lock(previous,True)
        colors=self.project.style['colors'];tr=prepare_track(dict(id=uid(),name=name,order=[s.id for s in targets],points={},anchors=[],guides={},visible=True,locked=False,connect=True,color=colors[len(self.project.tracks)%len(colors)],created=now(),speake_project=self.active_project))
        self.project.tracks.append(tr);self._tracking_armed=True;self._point_redo=[];self.mark_dirty('新建轨迹',track=tr['id']);self.refresh_tracks(tr['id']);self._tracking_armed=True;self.mode='idle';self.set_mode('guide');return tr

    def new_track(self):
        n=1;names={t['name'] for t in self.project.tracks}
        while f'轨迹 {n}' in names:n+=1
        return self.create_track(f'轨迹 {n}')

    def refresh_track_rows(self):
        if not getattr(self,'_tracking_ready',False):return super().refresh_track_rows()
        self.track_rows.blockSignals(True)
        existing={self.track_rows.topLevelItem(i).data(1,QC.Qt.UserRole):self.track_rows.topLevelItem(i) for i in range(self.track_rows.topLevelItemCount())}
        ids=[self.track_combo.itemData(i) for i in range(self.track_combo.count())]
        if set(existing)!=set(ids):self.track_rows.clear();existing={}
        for identifier in ids:
            tr=prepare_track(next(t for t in self.project.tracks if t['id']==identifier));item=existing.get(identifier)
            if item is None:
                item=QW.QTreeWidgetItem(['',tr['name'],'']);item.setData(0,QC.Qt.UserRole,identifier);item.setData(1,QC.Qt.UserRole,identifier);self.track_rows.addTopLevelItem(item)
                lock=QW.QToolButton();lock.setFixedSize(26,26);lock.setIconSize(QC.QSize(17,17));lock.clicked.connect(lambda checked=False,tid=identifier:self.invoke(lambda:self.toggle_track_lock(tid)));self.track_rows.setItemWidget(item,0,lock)
                color=QW.QToolButton();color.setFixedSize(28,26);color.setIconSize(QC.QSize(18,18));color.setToolTip('配色');color.clicked.connect(lambda checked=False,tid=identifier:self.invoke(lambda:self.choose_track_color(tid)));self.track_rows.setItemWidget(item,2,color)
            item.setText(1,tr['name']);font=item.font(1);font.setBold(True);item.setFont(1,font);item.setForeground(1,QG.QColor('#a5a5a5' if tr.get('locked') else '#ededed'))
            lock=self.track_rows.itemWidget(item,0);lock.setIcon(icon('lock' if tr.get('locked') else 'unlock'));lock.setToolTip('解锁' if tr.get('locked') else '锁定')
            pix=QG.QPixmap(18,18);pix.fill(QC.Qt.transparent);p=QG.QPainter(pix)
            if tr['color_mode']=='gradient':gradient=QG.QLinearGradient(1,0,17,0);[gradient.setColorAt(i/2,QG.QColor(self.track_color(tr,i,3))) for i in range(3)];p.setBrush(gradient)
            else:p.setBrush(QG.QColor(self.track_color(tr)))
            p.setPen(QG.QColor('#999'));p.drawRect(1,1,15,15);p.end();self.track_rows.itemWidget(item,2).setIcon(QG.QIcon(pix))
            if identifier==self.track_combo.currentData():self.track_rows.setCurrentItem(item)
        self.track_rows.blockSignals(False)

    def track_color(self,tr,i=0,total=1):
        if tr.get('color_mode','auto')=='auto' and tr.get('locked'):return '#8b9097'
        if tr.get('color_mode')=='gradient':
            from matplotlib.colors import to_hex
            return to_hex(colormaps.get_cmap(tr.get('color_ramp','viridis'))(i/max(1,total-1)))
        return tr.get('color','#3b87d4')

    def choose_track_color(self,identifier):
        tr=next(t for t in self.project.tracks if t['id']==identifier)
        dialog=QW.QDialog(self);dialog.setWindowTitle('轨迹配色');layout=QW.QFormLayout(dialog)
        mode=QW.QComboBox();mode.addItems(['默认','单色','渐变色谱']);mode.setCurrentIndex(['auto','single','gradient'].index(tr.get('color_mode','auto')))
        color=QW.QPushButton();color.setFixedSize(46,28);selected=QG.QColor(tr.get('color','#3b87d4'))
        def show_color():color.setStyleSheet('background:'+selected.name()+';')
        def select_color():
            nonlocal selected
            result=QW.QColorDialog.getColor(selected,dialog)
            if result.isValid():selected=result;show_color();mode.setCurrentIndex(1)
        color.clicked.connect(select_color);show_color();ramp=QW.QComboBox();ramp.addItems(['viridis','plasma','coolwarm']);ramp.setCurrentText(tr.get('color_ramp','viridis'));layout.addRow('模式',mode);layout.addRow('颜色',color);layout.addRow('色谱',ramp)
        buttons=QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel);buttons.button(QW.QDialogButtonBox.Ok).setText('确定');buttons.button(QW.QDialogButtonBox.Cancel).setText('取消');buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addRow(buttons)
        if dialog.exec_()==QW.QDialog.Accepted:tr.update(color_mode=['auto','single','gradient'][mode.currentIndex()],color=selected.name(),color_ramp=ramp.currentText());self.mark_dirty('轨迹配色');self.refresh_track_rows();self.draw(preserve=True)

    def set_track_lock(self,tr,locked):
        prepare_track(tr);tr['locked']=bool(locked)
        if locked:
            tr['color_mode']='auto'
            for sid,p in tr['points'].items():
                sp=next((s for s in self.project.spectra if s.id==sid),None)
                if sp and finite_point(p) and p.get('step_id')==sp.data.id:p['status']='已确认'
            self.store_track_table(tr)
        if tr is self.current_track():self._tracking_armed=not locked;self._track_pick=None;self._tracking_drag=None

    def toggle_track_lock(self,identifier):
        tr=next(t for t in self.project.tracks if t['id']==identifier);self.set_track_lock(tr,not tr.get('locked'))
        self.mark_dirty('锁定 / 释放轨迹',track=identifier,locked=tr['locked']);self.refresh_tracks(identifier);self._tracking_armed=not tr['locked'];self.set_mode('idle' if tr['locked'] else 'track');self.refresh_tree()

    def track_changed(self,*args):
        super().track_changed(*args)
        if getattr(self,'_tracking_ready',False):self.refresh_track_rows();self.sync_track_controls()

    def track_options_changed(self,*args):
        if not getattr(self,'_tracking_ready',False):return super().track_options_changed(*args)
        tr=self.current_track()
        if tr:tr['connect']=self.connect_tracks.isChecked();self.mark_dirty('连接辅助线');self.draw(preserve=True)

    def sync_track_controls(self):
        if not getattr(self,'_tracking_ready',False):return
        size=float(self.project.settings.get('tracking',{}).get('marker_size',3))
        self.track_point_size.blockSignals(True);self.track_point_size.setValue(size);self.track_point_size.blockSignals(False)
        tr=self.current_track();enabled=bool(tr and not tr.get('locked'));method=prepare_track(tr)['method'] if tr else 'guide';empty=bool(tr and not tr.get('points') and not tr.get('anchors') and not tr.get('marks'))
        label='选择未锁定轨迹' if not tr else tr['name']+' · '+('已锁定' if tr.get('locked') else '新建追踪中' if empty else '标记中' if self.mode in ('guide','mark') else '寻峰结果' if tr.get('points') else '编辑中')
        ink=QG.QColor(self.track_color(tr)).lighter(150).name() if tr else '#dfbf7e'
        self.track_state_label.setText(label);self.track_state_label.setStyleSheet('QLabel {padding:7px;border:1px solid #686050;border-radius:4px;background:#454138;color:'+ink+';}')
        for control,checked in ((self.guide_button,self.mode=='guide'),(self.point_mark_button,self.mode=='mark')):
            control.blockSignals(True);control.setChecked(checked and self.tracking_enabled());control.blockSignals(False);control.setEnabled(enabled)
        self.mark_options.setCurrentIndex(0 if method=='points' else 1);self.mark_options.setEnabled(enabled)
        self.guide_kind.blockSignals(True);self.guide_kind.setCurrentIndex(self.guide_kind.findData(tr['guide_kind'] if tr else 'curve'));self.guide_kind.blockSignals(False)
        self.search_method.blockSignals(True);self.search_method.setCurrentIndex(self.search_method.findData(tr['search_mode'] if tr and method=='guide' else 'radius'));self.search_method.blockSignals(False)
        self.search_method.setEnabled(enabled and method=='guide');self.radius.setEnabled(enabled)
        self.radius.blockSignals(True);self.radius.setValue(tr['search_radius'] if tr else 12);self.radius.blockSignals(False)
        self.search_value_label.setText('左右距离' if self.search_method.currentData()=='horizontal' else '搜索半径')
        self.guide_find_button.setEnabled(enabled and bool(tr.get('marks') if method=='points' else tr.get('anchors')) and self.document_mode=='graph')
        for control in (self.track_table_button,self.track_export_button):control.setEnabled(bool(tr and tr.get('result_table')))
        if self.tracking_enabled():
            self.plot.toolbar._actions['back'].setEnabled(bool(tr.get('anchors') or tr.get('marks')) or any(finite_point(p) for p in tr['points'].values()));self.plot.toolbar._actions['forward'].setEnabled(bool(self._point_redo and self._point_redo[-1]['track']==tr['id']))

    def track_size_changed(self,value):
        self.project.settings.setdefault('tracking',{})['marker_size']=float(value);self.mark_dirty('轨迹点大小');self.draw(preserve=True)

    def set_stage(self,*args,**kwargs):
        result=super().set_stage(*args,**kwargs)
        if getattr(self,'_tracking_ready',False):
            self._tracking_armed=False
            self.display_panel.setVisible(self.stage!='track')
            if self.stage=='track':self.set_mode('idle')
            else:self.sync_track_controls()
        return result

    def set_mode(self,mode):
        if not getattr(self,'_tracking_ready',False):return super().set_mode(mode)
        if mode in ('track','guide','mark'):
            tr=self.current_track()
            if self.stage!='track' or not tr or tr.get('locked'):mode='idle'
            else:self._tracking_armed=True
        else:self._tracking_armed=False
        if mode==self.mode and mode in ('guide','mark'):mode='idle';self._tracking_armed=False
        tr=self.current_track()
        if tr and mode in ('guide','mark'):tr['method']='points' if mode=='mark' else 'guide'
        self._tracking_drag=None;self._track_pick=None
        if mode in ('idle','track'):self.mode='__switching__'
        result=super().set_mode(mode);self.sync_track_controls()
        if mode=='idle':self.status_text.setText('未启用操作')
        elif mode=='browse':self.status_text.setText('普通鼠标')
        return result

    def create_guide(self):
        if not self.current_track() or self.current_track().get('locked'):return
        self.set_mode('guide')

    def manual_track(self,sp,x):
        tr=self.editable_track();prepare_track(tr)
        # The established finite-data snap engine is retained.
        result=super().manual_track(sp,x);record_point(tr,sp.id);self._point_redo=[];self.track_science_changed('人工设定峰位');return result

    def find_along_guide(self):
        tr=prepare_track(self.editable_track())
        if self.stage!='track' or self.document_mode!='graph':return
        self.prepare_transforms();active={sp.id:sp for sp in self.visible};radius=float(self.radius.value());method=tr['method'];nodes=self.track_nodes(tr);path=sampled_path(nodes,tr['guide_kind'])
        marks=tr['marks'] if method=='points' else tr['anchors']
        if not marks:return
        # Circular distance uses the plotted aspect, expressed in X units.
        # Canvas magnification never changes this scientific search distance.
        ax=self.plot.ax;scale=ax.transData.transform((1.,1.))-ax.transData.transform((0.,0.));y_scale=abs(scale[1]/scale[0])
        tr['search_radius']=radius;tr['search_mode']=self.search_method.currentData();points={}
        for sid in self.track_order(tr):
            sp=active.get(sid)
            if sp is None:continue
            self.ensure_spectrum_editable(sp)
            rough=[m for m in marks if m['sid']==sid]
            if method=='points' and not rough:continue
            peaks=candidates(sp.data.x,sp.data.y,self.prominence.value());choices=[]
            for peak in peaks:
                point=(peak['x'],float(self.transform(sp,peak['y'])))
                if method=='points':
                    distance=min(point_path_distance(point,[(m['x'],self.anchor_y(m,active))],y_scale) for m in rough)
                elif sid in (marks[0]['sid'],marks[-1]['sid']):
                    endpoints=[m for m in (marks[0],marks[-1]) if m['sid']==sid]
                    distance=min(point_path_distance(point,[(m['x'],self.anchor_y(m,active))],y_scale) for m in endpoints)
                elif tr['search_mode']=='horizontal':distance=horizontal_distance(point,path)
                else:distance=point_path_distance(point,path,y_scale)
                if distance<=radius:choices.append((distance,peak))
            best=min(choices,key=lambda pair:pair[0])[1] if choices else None
            points[sid]=dict(**best,status='寻峰结果',step_id=sp.data.id,from_guide=method=='guide') if best else dict(x=None,y=None,status='待审核缺失',step_id=sp.data.id)
        tr['points']=points;tr['point_order']=[sid for sid in self.track_order(tr) if finite_point(points.get(sid,{}))];tr['result_figure']=(self.figure_record() or {}).get('id');self._point_redo=[]
        self.store_track_table(tr,name=(self.figure_record() or {}).get('name',tr['name']));self.refresh_tree();self.set_mode('track');self.track_science_changed('寻峰');return points

    def anchor_y(self,anchor,active=None):
        if anchor.get('y') is not None:return float(anchor['y'])
        sp=(active or {s.id:s for s in self.visible}).get(anchor['sid'])
        return float(self.transform(sp,np.interp(anchor['x'],sp.data.x,sp.data.y))) if sp else np.nan

    def track_nodes(self,tr):
        return [(a['x'],self.anchor_y(a)) for a in tr['anchors'] if a['sid'] in {s.id for s in self.visible}]

    def rewind_tracking_point(self):
        if not self.tracking_enabled():return
        tr=prepare_track(self.current_track());before=track_snapshot(tr)
        if self.mode=='mark' and tr['marks']:
            removed=tr['marks'].pop()['sid'];tr['points']={};tr['point_order']=[]
        else:removed=rewind_point(tr,self.mode=='guide',self.track_order(tr))
        if removed is None:return
        if self.mode=='track' and not tr['points']:tr['marks']=[]
        self._point_redo.append(dict(track=tr['id'],state=before,mode=self.mode));self._point_redo=self._point_redo[-40:]
        if not tr['points'] and not tr['anchors'] and not tr['marks']:self.mode='mark' if tr['method']=='points' else 'guide'
        self._track_pick=None;self.track_science_changed('回退最近一个追踪点')

    def undo(self):
        if getattr(self,'_tracking_ready',False) and self.tracking_enabled():return self.rewind_tracking_point()
        return super().undo()

    def redo(self):
        if getattr(self,'_tracking_ready',False) and self.tracking_enabled():
            tr=self.current_track()
            if self._point_redo and self._point_redo[-1]['track']==tr['id']:
                item=self._point_redo.pop();tr.update(copy.deepcopy(item['state']));self.mode=item['mode'];self.track_science_changed('重做追踪点')
            return
        return super().redo()

    def track_science_changed(self,label):
        tr=self.current_track()
        if tr:
            tr['display_order']=self.track_order(tr)
            if tr.get('result_table'):self.store_track_table(tr)
        self.mark_dirty(label);self.refresh_results();self.draw(preserve=True);self.sync_track_controls()

    def render_peak_tracks(self,ax,interactive=False):
        if getattr(self,'stage',None)=='raw':return
        active={s.id:s for s in self.visible};size=float(self.project.settings.get('tracking',{}).get('marker_size',3));self._track_geometry=[]
        for tr in self.project.tracks:
            prepare_track(tr)
            if not tr.get('visible',True):continue
            order=self.track_order(tr);xs=[];ys=[];locked=bool(tr.get('locked'));alpha=.28 if locked else 1.;marker_size=size*.8 if locked else size
            for i,sid in enumerate(order):
                sp=active.get(sid);point=tr['points'].get(sid,{})
                if sp is None or not finite_point(point) or point.get('step_id')!=sp.data.id:xs.append(np.nan);ys.append(np.nan);continue
                x=float(point['x']);y=float(self.transform(sp,np.interp(x,sp.data.x,sp.data.y)));xs.append(x);ys.append(y)
                if not np.isfinite(y):continue
                line,=ax.plot([x],[y],'o',ms=marker_size,color=self.track_color(tr,i,len(order)),alpha=alpha,zorder=10);line.set_gid('track-point:'+tr['id']+':'+sid)
                if not locked and not (tr is self.current_track() and self.mode=='mark' and tr['marks']):
                    self.render_track_number(ax,tr,i+1,x,y,size)
                if tr is self.current_track() and self.tracking_enabled():self._track_geometry.append(dict(kind='point',sid=sid,x=x,y=y))
            if tr.get('connect',True) and sum(np.isfinite(x) for x in xs)>1:
                line,=ax.plot(xs,ys,'--',color=self.track_color(tr),alpha=alpha,lw=.85,zorder=7);line.set_gid('track-line:'+tr['id'])
            if tr is not self.current_track() and not locked:continue
            if locked and any(finite_point(p) for p in tr['points'].values()):continue
            if tr['method']=='points' and (self.mode=='mark' or not tr.get('points')):
                rough=tr['marks'];kind='mark_point'
            elif tr.get('show_guides'):
                rough=tr['anchors'];kind='guide_point'
            else:continue
            nodes=[]
            for i,a in enumerate(rough):
                if a['sid'] not in active:continue
                x,y=a['x'],self.anchor_y(a,active);nodes.append((x,y))
                line,=ax.plot([x],[y],'o',ms=marker_size,mfc=self.track_color(tr) if locked else 'white',mec=self.track_color(tr),alpha=alpha,zorder=12);line.set_gid(kind+':'+tr['id']+':'+a['sid'])
                if not locked:self.render_track_number(ax,tr,i+1,x,y,size)
                if self.tracking_enabled():self._track_geometry.append(dict(kind=kind,sid=a['sid'],x=x,y=y))
            if len(nodes)>1 and (kind=='guide_point' or tr.get('connect',True)):
                path=sampled_path(nodes,tr['guide_kind'] if kind=='guide_point' else 'straight');line,=ax.plot(path[:,0],path[:,1],'--',color=self.track_color(tr),alpha=alpha,lw=1,zorder=11);line.set_gid('track-guide:'+tr['id'])
                if self.mode=='guide':self._guide_xy=path.tolist()
        pick=self._track_pick
        if pick and self.tracking_enabled():
            node=next((n for n in self._track_geometry if n['kind']==pick[0] and n['sid']==pick[1]),None)
            if node:ax.plot(node['x'],node['y'],'o',ms=size+4,mfc='none',mec='#c29a4e',mew=1,zorder=15)

    def render_track_number(self,ax,tr,number,x,y,size):
        text=ax.annotate(str(number),(x,y),xytext=(size+2,size+2),textcoords='offset points',fontsize=max(9,size+6),color=self.track_color(tr),zorder=13,annotation_clip=True)
        text.set_gid('track-number:'+tr['id']+':'+str(number))

    def draw(self,preserve=False):
        self._guide_xy=[];result=super().draw(preserve)
        if getattr(self,'_tracking_ready',False):self.sync_track_controls()
        return result

    def canvas_click(self,event):
        if self.mode=='idle':return
        if not getattr(self,'_tracking_ready',False) or self.mode not in ('track','guide','mark'):return super().canvas_click(event)
        if not self.tracking_enabled() or event.button!=1 or event.inaxes is not self.plot.ax or event.xdata is None:return
        tr=self.current_track();self.plot.canvas.setFocus();pixel=np.array([event.x,event.y]);hits=[]
        for node in self._track_geometry:
            wanted='guide_point' if self.mode=='guide' else 'mark_point' if self.mode=='mark' else 'point'
            if node['kind']!=wanted:continue
            distance=np.linalg.norm(self.plot.ax.transData.transform((node['x'],node['y']))-pixel)
            if distance<10*self.plot.canvas.device_pixel_ratio/self.page_view.factor:hits.append((distance,node))
        if hits:
            node=min(hits,key=lambda n:n[0])[1];self._track_pick=(node['kind'],node['sid']);self._tracking_drag=dict(kind=node['kind'],sid=node['sid'],start=event.xdata,before=track_snapshot(tr),start_y=event.ydata);self.draw(preserve=True);return
        if self.mode=='guide':
            xy=self.plot.ax.transData.transform(self._guide_xy) if self._guide_xy else []
            for a,b in zip(xy,xy[1:]):
                d=b-a;t=np.clip(np.dot(pixel-a,d)/max(np.dot(d,d),1e-9),0,1)
                if np.linalg.norm(pixel-(a+t*d))<8*self.plot.canvas.device_pixel_ratio/self.page_view.factor:self._tracking_drag=dict(kind='guide_line',start=event.xdata,start_y=event.ydata,before=track_snapshot(tr));return
        sp=self.nearest_spectrum(event)
        if sp is None or sp.id not in tr['order']:return
        y=float(self.transform(sp,np.interp(event.xdata,sp.data.x,sp.data.y)))
        if abs(self.plot.ax.transData.transform((event.xdata,y))[1]-event.y)>16*self.plot.canvas.device_pixel_ratio/self.page_view.factor:return
        self.ensure_spectrum_editable(sp);self.select_spectrum(sp.id)
        if self.mode=='guide':add_anchor(tr,sp.id,event.xdata,self.track_order(tr));self._track_pick=('guide_point',sp.id);self._point_redo=[];self.track_science_changed('添加引导点')
        elif self.mode=='mark':
            tr['marks']=[m for m in tr['marks'] if m['sid']!=sp.id]+[dict(sid=sp.id,x=float(event.xdata))];self._track_pick=('mark_point',sp.id);self._point_redo=[];self.track_science_changed('标记粗略峰值点')
        else:self.manual_track(sp,event.xdata);self._track_pick=('point',sp.id)

    def canvas_motion(self,event):
        if not self._tracking_drag:return super().canvas_motion(event)
        if not self.tracking_enabled() or event.inaxes is not self.plot.ax or event.xdata is None:return
        tr=self.current_track();d=self._tracking_drag
        if d['kind']=='point':
            sp=self.project.spectrum(d['sid']);i=int(np.argmin(abs(sp.data.x-event.xdata)))
            if not np.isfinite(sp.data.y[i]):return
            tr['points'][sp.id]=dict(x=float(sp.data.x[i]),y=float(sp.data.y[i]),status='人工确认',step_id=sp.data.id)
        elif d['kind']=='mark_point':
            sp=self.project.spectrum(d['sid']);tr['marks']=[dict(m,x=float(event.xdata)) if m['sid']==sp.id else m for m in tr['marks']]
        else:
            original=d['before']['anchors'];delta=event.xdata-d['start']
            tr['anchors']=[dict(a,x=float(event.xdata) if d['kind']=='guide_point' and a['sid']==d['sid'] else a['x']+delta if d['kind']=='guide_line' else a['x']) for a in original];rebuild_guides(tr,self.track_order(tr))
        d['changed']=True;self.draw(preserve=True)

    def canvas_release(self,event):
        if not self._tracking_drag:return super().canvas_release(event)
        drag=self._tracking_drag;self._tracking_drag=None
        if drag.get('changed'):self._point_redo=[];self.track_science_changed('移动追踪点 / 引导线')

    def eventFilter(self,obj,event):
        if getattr(self,'_tracking_ready',False) and event.type()==QC.QEvent.KeyPress:
            canvas=obj in (self.plot.canvas,self.page_view,self.page_view.viewport(),self.track_rows,self.track_rows.viewport())
            if canvas and event.key()==QC.Qt.Key_Escape:
                if self._tracking_drag:self.current_track().update(self._tracking_drag['before'])
                self._tracking_drag=None;self.set_mode('idle');return True
            if canvas and self.stage=='track' and event.key()==QC.Qt.Key_Delete:
                self.rewind_tracking_point();return True
        return super().eventFilter(obj,event)

    def scroll_zoom(self,event):
        # Wheel navigation never resizes scientific plots or changes their axes.
        return

    def reset_workspace(self):
        result=super().reset_workspace()
        if getattr(self,'_tracking_ready',False):
            self._tracking_armed=False;self._tracking_drag=None;self._point_redo=[]
            self._left_width=self.workspace_state.get('left_width',self._left_width)
            self.fold_left(bool(self.workspace_state.get('left_collapsed',False)),save=False)
            self.sync_track_controls()
            if self.stage=='track':self.set_mode('idle')
        return result

    def x_result_label(self):
        label=self.project.style.get('xlabel','')
        return '拉曼位移' if 'raman' in label.lower() or '拉曼' in label else re.sub(r'[$\\]','',label) or '峰位 X'

    def store_track_table(self,tr,name=None,open_table=False):
        prepare_track(tr);tr['display_order']=self.track_order(tr);rows,ids=result_rows(self.project,tr,tr['display_order'])
        groups={g['id']:g for g in self.project.groups};member=next((s for s in self.project.spectra if s.id in tr['order']),None)
        owner=tr.get('speake_project') or (groups.get(member.metadata.get('group_id'),{}).get('speake_project') if member else None) or self.active_project
        table=next((t for t in self.project.tables if t['id']==tr.get('result_table')),None)
        if table is None:
            table=dict(id=uid(),name=name or tr['name']+' · 峰位序列',columns=[],rows=[],source=dict(kind='speake_track',track=tr['id']),metadata={},roles={});self.project.tables.append(table);tr['result_table']=table['id']
            self.workspace_state.setdefault('documents',[]).append(dict(id=uid(),project=owner,name=table['name'],kind='track',kind_label='追踪数据',table=table['id']))
        if name:
            table['name']=name
            for document in self.workspace_state.get('documents',[]):
                if document['table']==table['id']:document['name']=name
        table.update(columns=['谱线名称',self.x_result_label()],rows=json_ready(rows));table['metadata'].update(speake_project=owner,artifact_kind='track',track_id=tr['id'],spectrum_ids=ids,source_versions={sid:self.project.spectrum(sid).data.id for sid in ids},missing_value=None)
        if open_table:self.mark_dirty('保存追踪结果表');self.refresh_tree();self.open_result_table(table['id'])
        return table

    def save_result_table(self,kind,name=None):
        if kind!='track':return super().save_result_table(kind,name)
        tr=self.current_track()
        if tr is None:raise ValueError('请先选择轨迹。')
        return self.store_track_table(tr,name,True)

    def export_current_track(self):
        tr=self.current_track()
        if not tr:raise ValueError('请先选择轨迹。')
        path,_=QW.QFileDialog.getSaveFileName(self,'导出峰位序列',tr['name']+'.csv','CSV (*.csv)')
        if path:
            import pandas as pd
            table=self.store_track_table(tr);pd.DataFrame(table['rows'],columns=table['columns']).to_csv(path,index=False,encoding='utf-8-sig',na_rep='');self.mark_dirty('记录追踪结果表');self.refresh_tree()

    def refresh_results(self):
        result=super().refresh_results()
        if getattr(self,'_tracking_ready',False):
            tr=self.current_track();rows,ids=result_rows(self.project,tr,self.track_order(tr)) if tr else ([],[]);self._track_result_rows=ids;self.track_results.setColumnCount(2);self.track_results.setHorizontalHeaderLabels(['谱线名称',self.x_result_label()]);fill_table(self.track_results,rows)
        return result

    def track_row_selected(self,row,col):
        if getattr(self,'_tracking_ready',False):
            if row<len(self._track_result_rows):self.select_spectrum(self._track_result_rows[row])
        else:return super().track_row_selected(row,col)

    def move_curves(self,delta):
        result=super().move_curves(delta)
        if result and getattr(self,'_tracking_ready',False):self.refresh_ordered_tracks()
        return result

    def apply_command(self,command,side):
        result=super().apply_command(command,side)
        if command['kind']=='shared_curve_order' and getattr(self,'_tracking_ready',False):self.refresh_ordered_tracks(command.get('project'))
        return result

    def refresh_ordered_tracks(self,project_id=None):
        groups={g['id'] for g in self.project.groups if g.get('speake_project')==(project_id or self.active_project)}
        canonical=[s.id for s in self.project.spectra if s.metadata.get('group_id') in groups];available=set(canonical)
        for tr in self.project.tracks:
            if not available.intersection(tr['order']):continue
            tr['display_order']=ordered_track_ids(tr,canonical)
            if tr.get('anchors'):rebuild_guides(tr,self.track_order(tr))
            if tr.get('result_table'):self.store_track_table(tr)
        self.refresh_results()
        if self.document_mode=='result_table' and self.result_document:self.open_result_table(self.result_document)
        self.draw(preserve=True)

    def open_result_table(self,identifier):
        self.result_model.blockSignals(True)
        try:
            result=super().open_result_table(identifier)
            table=next(t for t in self.project.tables if t['id']==identifier)
            tr=next((t for t in self.project.tracks if t['id']==table.get('source',{}).get('track')),None)
            if tr:
                self.result_table.setEditTriggers(QW.QAbstractItemView.DoubleClicked|QW.QAbstractItemView.EditKeyPressed)
                for row in range(self.result_model.rowCount()):
                    self.result_model.item(row,0).setEditable(False);self.result_model.item(row,1).setEditable(not tr.get('locked'))
            else:self.result_table.setEditTriggers(QW.QAbstractItemView.NoEditTriggers)
        finally:self.result_model.blockSignals(False)
        return result

    def edit_track_result(self,item):
        if getattr(self,'document_mode',None)!='result_table' or item.column()!=1:return
        table=next((t for t in self.project.tables if t['id']==self.result_document),None)
        if not table or table.get('source',{}).get('kind')!='speake_track':return
        tr=next(t for t in self.project.tracks if t['id']==table['source']['track'])
        def update():
            if tr.get('locked'):raise ValueError('请先解锁此轨迹。')
            sid=table['metadata']['spectrum_ids'][item.row()];sp=self.project.spectrum(sid);value=item.text().strip()
            if not value:tr['points'].pop(sid,None)
            else:
                x=float(value)
                if not np.isfinite(x) or not sp.data.x[0]<=x<=sp.data.x[-1]:raise ValueError('峰位必须在该谱的有效 X 范围内。')
                y=float(np.interp(x,sp.data.x,sp.data.y))
                if not np.isfinite(y):raise ValueError('该位置的数据已置空。')
                tr['points'][sid]=dict(x=x,y=y,status='人工确认',step_id=sp.data.id);record_point(tr,sid)
            self.store_track_table(tr);self.mark_dirty('编辑追踪结果峰位');self.refresh_results()
        try:update()
        except (ValueError,TypeError) as error:self.status_text.setText(str(error))
        # Do not reset the model from inside an item's change signal: Qt is
        # still using that native item on its stack. Canonicalise it in place.
        value=table['rows'][item.row()][1]
        self.result_model.blockSignals(True)
        try:item.setText('' if value is None else f'{value:.9g}')
        finally:self.result_model.blockSignals(False)
