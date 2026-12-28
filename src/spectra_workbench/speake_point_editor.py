"""Native independent point/guide drafts and the approved tracking point table."""
import copy
import numpy as np
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from .core import uid, json_ready, candidates
from .guided_peaks import sampled_path, point_path_distance, horizontal_distance, crossing_x
from .speake_widgets import icon
from .tracking_data import prepare_track, rebuild_guides, finite_point, result_rows
from .style_choices import StyleChoice


class MethodScope(QW.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.method = 'points'

    def paintEvent(self, event):
        p = QG.QPainter(self)
        p.setRenderHint(QG.QPainter.Antialiasing)
        w, h, mid, neck = self.width()-1., self.height()-1., self.width()/2., 46.
        path = QG.QPainterPath()
        path.moveTo(6, .5); path.lineTo(mid-6, .5)
        path.quadTo(mid, .5, mid, 6); path.lineTo(mid, neck-6)
        path.quadTo(mid, neck, mid+6, neck); path.lineTo(w-6, neck)
        path.quadTo(w, neck, w, neck+6); path.lineTo(w, h-6)
        path.quadTo(w, h, w-6, h); path.lineTo(6, h)
        path.quadTo(.5, h, .5, h-6); path.lineTo(.5, 6)
        path.quadTo(.5, .5, 6, .5)
        if self.method == 'guide':
            transform = QG.QTransform(); transform.translate(w, 0); transform.scale(-1, 1)
            path = transform.map(path)
        p.setBrush(QG.QColor('#454236' if self.method == 'points' else '#35453f'))
        p.setPen(QG.QPen(QG.QColor('#796e53' if self.method == 'points' else '#64796c'), 1))
        p.drawPath(path)


class PartialCheck(QW.QCheckBox):
    def paintEvent(self, event):
        if self.checkState() != QC.Qt.PartiallyChecked:
            return super().paintEvent(event)
        p = QG.QPainter(self); p.setRenderHint(QG.QPainter.Antialiasing)
        box = QC.QRectF((self.width()-15)/2, (self.height()-15)/2, 15, 15)
        p.setPen(QG.QPen(QG.QColor('#9b927d'), 1)); p.setBrush(QG.QColor('#353535'))
        p.drawRoundedRect(box, 3, 3); p.setPen(QC.Qt.NoPen); p.setBrush(QG.QColor('#ceb274'))
        p.drawRoundedRect(box.adjusted(3, 3, -3, -3), 2, 2)


class SwatchCell(QW.QWidget):
    def __init__(self, callback, image):
        super().__init__(); row=QW.QHBoxLayout(self); row.setContentsMargins(0,0,0,0)
        self.button=QW.QToolButton(); self.button.setFixedSize(28,26); self.button.setIconSize(QC.QSize(18,18)); self.button.setIcon(image); self.button.setToolTip('配色'); self.button.clicked.connect(callback)
        row.addStretch(); row.addWidget(self.button); row.addStretch()

    def setIcon(self, image):self.button.setIcon(image)


class PointEditorMixin:
    def __init__(self):
        self._draft_ready=False; self._draft_drag=None; self._point_table_sync=False
        super().__init__()

    @staticmethod
    def blank_draft():
        return dict(initial=[], result=None, points={}, point_order=[], view='initial', final=False, confirmed_view=None,
                    size=3., shape='o', kind='curve', line_width=.85, line_style='--', search='radius', value=12., selected=None)

    def editor(self, tr):
        prepare_track(tr)
        if 'editor' not in tr:
            drafts={key:self.blank_draft() for key in ('points','guide')}
            method=tr['method']; d=drafts[method]
            d.update(initial=tr['marks'] if method=='points' else tr['anchors'], points=tr['points'],
                     point_order=tr['point_order'], kind=tr['guide_kind'], search=tr['search_mode'], value=tr['search_radius'],result_table=tr.get('result_table'))
            if tr['points']:d['view']='result'
            tr['editor']=dict(active=method, drafts=drafts)
        for d in tr['editor']['drafts'].values():
            d.setdefault('line_width',.85);d.setdefault('line_style','--')
        return tr['editor']

    def draft(self, tr=None):
        tr=tr or self.current_track()
        return self.editor(tr)['drafts'][tr['method']] if tr else None

    def capture_draft(self, tr):
        e=self.editor(tr); d=e['drafts'][e['active']]
        d['initial']=tr['marks'] if e['active']=='points' else tr['anchors']
        for node in d['initial']:
            node.setdefault('id',uid()); node.setdefault('locked',False)
        d.update(points=tr['points'], point_order=tr['point_order'], kind=tr['guide_kind'], search=tr['search_mode'], value=tr['search_radius'])
        d['result_table']=tr.get('result_table')
        if d['view']=='result' and (d.get('result') is None or d.get('mirror_points')!=tr['points']):
            old={n.get('sid'):n for n in d.get('result') or []}; initial_locked={n.get('sid') for n in d['initial'] if n.get('locked')}; rows=[]
            order=[n['sid'] for n in d.get('result') or [] if n.get('sid') in self.track_order(tr)]
            order+= [sid for sid in self.track_order(tr) if sid not in order]
            for sid in order:
                point=tr['points'].get(sid,{})
                node=copy.deepcopy(old.get(sid,dict(id=uid(),sid=sid,locked=sid in initial_locked)))
                valid=finite_point(point)
                raw_y=point.get('y')
                node.update(x=float(point['x']) if valid else None, raw_y=float(raw_y) if valid and raw_y is not None else None,
                            step_id=point.get('step_id'), status=point.get('status'))
                rows.append(node)
            d['result']=rows
            d['mirror_points']=copy.deepcopy(tr['points'])
        return d

    def load_draft(self,tr,method):
        e=self.editor(tr); e['active']=method; d=e['drafts'][method]; tr['method']=method
        tr['marks']=d['initial'] if method=='points' else []
        tr['anchors']=d['initial'] if method=='guide' else []
        tr.update(points=d['points'],point_order=d['point_order'],guide_kind=d['kind'],search_mode=d['search'],search_radius=d['value'])
        if d.get('result_table'):tr['result_table']=d['result_table']
        else:tr.pop('result_table',None)
        rebuild_guides(tr,self.track_order(tr))

    def configure_tracking_panel(self):
        super().configure_tracking_panel()
        self.track_header.setTitle('追踪轨迹'); header=self.track_rows.header()
        header.setSectionResizeMode(2,QW.QHeaderView.Stretch); header.setDefaultAlignment(QC.Qt.AlignCenter)
        layout=self.track_flow.layout()
        def clear(row):
            while row.count():
                item=row.takeAt(0)
                if item.widget():item.widget().setParent(self._legacy_bin)
                elif item.layout():clear(item.layout())
        clear(layout); layout.setSpacing(10); layout.addWidget(self.track_state_label)
        label=QW.QLabel('① 初始峰位'); label.setStyleSheet('font-weight:600;color:#dfbf7e;'); layout.addWidget(label)
        self.method_scope=MethodScope(); self.method_scope.setObjectName('methodScope'); self.method_scope.setStyleSheet('QWidget#methodScope QLabel, QStackedWidget#methodOptions, QWidget#methodPointPage, QWidget#methodGuidePage, QWidget#pointUnits, QWidget#guideUnits {background:transparent;}'); self.mark_options.setObjectName('methodOptions'); scope=QW.QVBoxLayout(self.method_scope); scope.setContentsMargins(8,0,8,10); scope.setSpacing(10)
        row=QW.QHBoxLayout(); row.setSpacing(0)
        for button,method in ((self.point_mark_button,'points'),(self.guide_button,'guide')):
            button.clicked.disconnect(); button.clicked.connect(lambda checked=False,k=method:self.choose_method(k)); button.setMinimumHeight(35); row.addWidget(button)
        scope.addLayout(row); scope.addSpacing(2); scope.addWidget(self.mark_options)
        page=self.mark_options.widget(0); page.setObjectName('methodPointPage'); self.mark_options.widget(1).setObjectName('methodGuidePage'); form=page.layout()
        while form.count():
            item=form.takeAt(0)
            if item.widget():item.widget().setParent(self._legacy_bin)
        form.setVerticalSpacing(10)
        self.point_shape=StyleChoice([('圆点','o','o'),('圆圈','open','open'),('方形','s','s'),('菱形','D','D')]);self.point_shape.setAccessibleName('点样式');self.point_shape.currentIndexChanged.connect(self.draft_style_changed);form.addRow('点样式',self.point_shape)
        line=QW.QWidget();line.setObjectName('pointUnits');r=QW.QHBoxLayout(line);r.setContentsMargins(0,0,0,0);self.track_point_size.setMaximumWidth(84);self.track_point_size.setAlignment(QC.Qt.AlignCenter);r.addWidget(self.track_point_size);r.addWidget(QW.QLabel('pt'));r.addStretch();form.addRow('点大小',line)
        guide_form=self.mark_options.widget(1).layout()
        while guide_form.count():
            item=guide_form.takeAt(0)
            if item.widget():item.widget().setParent(self._legacy_bin)
        self.guide_kind=StyleChoice([('曲线','curve','curve'),('直线','straight','straight')]);self.guide_kind.setAccessibleName('连线方式');self.guide_kind.currentIndexChanged.connect(self.guide_kind_changed);guide_form.setVerticalSpacing(10);guide_form.addRow('连线方式',self.guide_kind)
        line=QW.QWidget();line.setObjectName('guideUnits');r=QW.QHBoxLayout(line);r.setContentsMargins(0,0,0,0);r.setSpacing(4)
        self.guide_line_width=QW.QDoubleSpinBox();self.guide_line_width.setRange(.1,10.);self.guide_line_width.setDecimals(2);self.guide_line_width.setSingleStep(.1);self.guide_line_width.setFixedWidth(56);self.guide_line_width.setAlignment(QC.Qt.AlignCenter);self.guide_line_width.setAccessibleName('引导线宽');r.addWidget(self.guide_line_width);r.addWidget(QW.QLabel('pt'))
        self.guide_line_style=StyleChoice([('实线','-','solid'),('虚线','--','dashed'),('点线',':','dotted'),('点划线','-.','dashdot')],sample_only=True);self.guide_line_style.setFixedWidth(84);self.guide_line_style.setAccessibleName('引导线线型');r.addWidget(self.guide_line_style);r.addStretch();guide_form.addRow('线宽 / 线型',line)
        self.guide_line_width.valueChanged.connect(self.guide_style_changed);self.guide_line_style.currentIndexChanged.connect(self.guide_style_changed)
        for options in (form,guide_form):
            for i in range(options.rowCount()):
                item=options.itemAt(i,QW.QFormLayout.LabelRole)
                if item and item.widget():item.widget().setFixedWidth(88)
        label=QW.QLabel('② 寻峰'); label.setStyleSheet('font-weight:600;color:#dfbf7e;'); scope.addWidget(label)
        row=QW.QHBoxLayout(); row.setSpacing(5); row.addWidget(QW.QLabel('搜索方式')); self.search_method.setFixedWidth(88); row.addWidget(self.search_method); self.search_value_label.setParent(self._legacy_bin); self.search_value_label.hide(); self.search_short_label=QW.QLabel('半径'); self.search_short_label.setBuddy(self.radius); row.addWidget(self.search_short_label); self.radius.setFixedWidth(68); self.radius.setAlignment(QC.Qt.AlignCenter); row.addWidget(self.radius); scope.addLayout(row); scope.addWidget(self.guide_find_button)
        label=QW.QLabel('③ 结果查看与保存'); label.setStyleSheet('font-weight:600;color:#dfbf7e;'); scope.addWidget(label)
        row=QW.QHBoxLayout(); self.point_table_caption=QW.QToolButton(); self.point_table_caption.setAutoRaise(True); self.point_table_caption.setPopupMode(QW.QToolButton.InstantPopup); menu=QW.QMenu(self.point_table_caption); self.initial_view_action=menu.addAction('初始点',lambda:self.show_draft_view('initial')); self.result_view_action=menu.addAction('寻峰结果',lambda:self.show_draft_view('result')); self.point_table_caption.setMenu(menu); row.addWidget(self.point_table_caption); row.addStretch(); self.point_count=QW.QLabel(); row.addWidget(self.point_count); scope.addLayout(row)
        self.point_table=QW.QTableWidget(0,4); self.point_table.setHorizontalHeaderLabels(['','峰序号','X','Y']); self.point_table.verticalHeader().hide(); self.point_table.setSelectionBehavior(QW.QAbstractItemView.SelectRows); self.point_table.setSelectionMode(QW.QAbstractItemView.ExtendedSelection); self.point_table.setAlternatingRowColors(True)
        h=self.point_table.horizontalHeader(); h.setMinimumSectionSize(24); h.setSectionResizeMode(0,QW.QHeaderView.Fixed); h.setSectionResizeMode(1,QW.QHeaderView.Fixed); self.point_table.setColumnWidth(0,30); self.point_table.setColumnWidth(1,64); h.setSectionResizeMode(2,QW.QHeaderView.Stretch); h.setSectionResizeMode(3,QW.QHeaderView.Stretch); self.point_table.verticalHeader().setDefaultSectionSize(32); self.point_table.setFixedHeight(196); scope.addWidget(self.point_table)
        self.all_point_lock=PartialCheck(h); self.all_point_lock.setTristate(True); self.all_point_lock.setGeometry(3,0,24,h.height()); self.all_point_lock.setToolTip('锁定全部点'); self.all_point_lock.clicked.connect(self.lock_all_points)
        self.point_table.itemChanged.connect(self.point_cell_changed); self.point_table.itemSelectionChanged.connect(self.point_row_selected); self.point_table.setContextMenuPolicy(QC.Qt.CustomContextMenu); self.point_table.customContextMenuRequested.connect(self.point_context_menu); self.point_table.installEventFilter(self); self.point_table.viewport().installEventFilter(self)
        row=QW.QHBoxLayout(); self.final_table=QW.QCheckBox('以此表为最终结果'); self.final_table.toggled.connect(self.final_table_changed); row.addWidget(self.final_table); row.addStretch(); self.add_point_button=QW.QToolButton(); self.add_point_button.setText('+'); self.add_point_button.setFixedSize(30,30); self.add_point_button.setToolTip('添加行'); self.add_point_button.clicked.connect(lambda:self.invoke(self.add_draft_row)); row.addWidget(self.add_point_button); scope.addLayout(row)
        row=QW.QHBoxLayout(); self.track_table_button.setText('保存为追踪结果…'); self.track_table_button.clicked.disconnect(); self.track_table_button.clicked.connect(lambda:self.invoke(self.save_trace_snapshot)); row.addWidget(self.track_table_button); row.addWidget(self.track_export_button); scope.addLayout(row); layout.addWidget(self.method_scope)
        for label in self.method_scope.findChildren(QW.QLabel):label.setStyleSheet(label.styleSheet()+';background:transparent;')
        for label in self.phase_layouts['track'].parentWidget().findChildren(QW.QLabel):
            if label.text() in ('标记符号','搜索半径（X 单位）'):label.hide()
        self.snap.hide(); self.track_symbol.hide(); self._draft_ready=True

    def refresh_track_rows(self):
        result=super().refresh_track_rows()
        if not getattr(self,'_draft_ready',False):return result
        for i in range(self.track_rows.topLevelItemCount()):
            item=self.track_rows.topLevelItem(i); old=self.track_rows.itemWidget(item,2)
            if old is not None and not isinstance(old,SwatchCell):
                key=item.data(1,QC.Qt.UserRole); cell=SwatchCell(lambda checked=False,k=key:self.invoke(lambda:self.choose_track_color(k)),old.icon()); self.track_rows.setItemWidget(item,2,cell)
                old.hide(); old.deleteLater()
        return result

    def sync_track_controls(self):
        result=super().sync_track_controls()
        if not getattr(self,'_draft_ready',False):return result
        tr=self.current_track(); d=self.capture_draft(tr) if tr else self.blank_draft(); method=tr['method'] if tr else 'points'; enabled=bool(tr and not tr.get('locked'))
        self.method_scope.method=method; self.method_scope.update()
        for b,key in ((self.point_mark_button,'points'),(self.guide_button,'guide')):
            b.blockSignals(True); b.setChecked(method==key); b.blockSignals(False); b.setEnabled(enabled)
            color='#514b3c' if key=='points' else '#3b5148'
            b.setStyleSheet('QPushButton {background:'+color+';border:0;border-radius:4px;font-weight:600;}' if key==method else '')
        self.track_point_size.blockSignals(True); self.track_point_size.setValue(d['size']); self.track_point_size.blockSignals(False)
        self.point_shape.blockSignals(True); self.point_shape.setCurrentIndex(max(0,self.point_shape.findData(d['shape']))); self.point_shape.blockSignals(False); self.point_shape.setEnabled(enabled)
        for widget,value in ((self.guide_line_width,d['line_width']),(self.guide_line_style,d['line_style'])):
            widget.blockSignals(True)
            if widget is self.guide_line_width:widget.setValue(value)
            else:widget.setCurrentIndex(max(0,widget.findData(value)))
            widget.blockSignals(False);widget.setEnabled(enabled)
        self.search_method.setEnabled(enabled); self.search_value_label.setText('搜索长度' if self.search_method.currentData()=='horizontal' else '搜索半径')
        self.search_short_label.setText('长度' if self.search_method.currentData()=='horizontal' else '半径'); self.radius.setAccessibleName(self.search_value_label.text()); self.radius.setToolTip(self.search_value_label.text())
        self.final_table.blockSignals(True); self.final_table.setChecked(bool(d['final'])); self.final_table.blockSignals(False)
        data=self.draft_rows(tr) if tr else []; self.final_table.setEnabled(bool(data)); self.add_point_button.setEnabled(enabled)
        self.track_table_button.setEnabled(bool(data)); self.track_export_button.setEnabled(bool(data))
        if self.tracking_enabled():self.plot.toolbar._actions['forward'].setEnabled(bool(self.command_future and self.command_future[-1]['kind']=='point_draft'))
        self.refresh_point_table()
        return result

    def draft_rows(self,tr=None):
        tr=tr or self.current_track()
        if not tr:return []
        d=self.draft(tr); return (d.get('result') or []) if d['view']=='result' else d['initial']

    def choose_method(self,method):
        tr=self.current_track()
        if not tr or tr.get('locked'):return
        self.capture_draft(tr)
        changed=tr['method']!=method
        if changed:self.load_draft(tr,method)
        if self.draft(tr)['view']=='result':self.set_mode('track' if changed or not self.tracking_enabled() else 'idle')
        else:self.set_mode('mark' if method=='points' else 'guide')

    def show_draft_view(self,view):
        tr=self.current_track()
        if not tr:return
        d=self.capture_draft(tr)
        if view=='result' and d.get('result') is None:return
        d['view']=view; d['final']=d.get('confirmed_view')==view
        if tr.get('locked'):self.set_mode('idle')
        else:self.set_mode('track' if view=='result' else 'mark' if tr['method']=='points' else 'guide')
        self.draw(preserve=True)

    def search_options_changed(self):
        result=super().search_options_changed()
        if getattr(self,'_draft_ready',False):
            self.search_value_label.setText('搜索长度' if self.search_method.currentData()=='horizontal' else '搜索半径'); self.search_short_label.setText('长度' if self.search_method.currentData()=='horizontal' else '半径'); self.radius.setAccessibleName(self.search_value_label.text()); self.radius.setToolTip(self.search_value_label.text())
        return result

    def set_mode(self,mode):
        if getattr(self,'_draft_ready',False) and mode in ('mark','guide'):
            tr=self.current_track(); method='points' if mode=='mark' else 'guide'
            if tr and not tr.get('locked'):
                self.capture_draft(tr)
                if tr['method']!=method:self.load_draft(tr,method)
                d=self.draft(tr); d['view']='initial'; d['final']=d.get('confirmed_view')=='initial'
        return super().set_mode(mode)

    def anchor_y(self,anchor,active=None):
        if anchor.get('raw_y') is not None:
            sp=next((s for s in self.visible if s.id==anchor.get('sid')),None)
            if sp:return float(self.transform(sp,anchor['raw_y']))
        return super().anchor_y(anchor,active)

    def locate_draft_node(self,x,y,node=None):
        self.prepare_transforms(); best=None
        owned=node.get('sid') if node and self.current_track() and self.draft()['view']=='result' else None
        spectra=[self.project.spectrum(owned)] if owned else self.visible
        for sp in spectra:
            xx=float(np.clip(x,sp.data.x[0],sp.data.x[-1])); yy=float(self.transform(sp,np.interp(xx,sp.data.x,sp.data.y)))
            a=self.plot.ax.transData.transform((x,y)); b=self.plot.ax.transData.transform((xx,yy)); distance=float(np.linalg.norm(a-b))
            if np.isfinite(distance) and (best is None or distance<best[0]):best=(distance,sp)
        if best is None:raise ValueError('当前图中没有可用曲线。')
        sp=best[1]; low,scale=self.scales.get(sp.id,(0.,1.)); node=node or dict(id=uid(),locked=False)
        node.update(sid=sp.id,x=float(x),raw_y=float((y-self.offsets.get(sp.id,0.))*scale+low),y=float(y),step_id=sp.data.id)
        return node

    def refresh_point_table(self):
        if not getattr(self,'_draft_ready',False):return
        tr=self.current_track(); d=self.draft(tr) if tr else self.blank_draft(); rows=self.draft_rows(tr) if tr else []; selected=d.get('selected'); scroll=self.point_table.verticalScrollBar().value(); self._point_table_sync=True
        self.point_table.blockSignals(True)
        for row in range(len(rows),self.point_table.rowCount()):
            old=self.point_table.cellWidget(row,0)
            if old:old.hide()
        self.point_table.setRowCount(len(rows))
        for row,node in enumerate(rows):
            lock=self.point_table.cellWidget(row,0)
            if lock is None:
                lock=QW.QToolButton(); lock.setIconSize(QC.QSize(15,15)); lock.setFixedSize(26,28); lock.clicked.connect(lambda checked=False,b=lock:self.invoke(lambda:self.lock_draft_point(b.property('pointId')))); self.point_table.setCellWidget(row,0,lock)
            lock.setProperty('pointId',node['id']); lock.setIcon(icon('lock' if node.get('locked') else 'unlock')); lock.setEnabled(not tr.get('locked'))
            for col,value in ((1,str(row+1)),(2,node.get('x')),(3,self.anchor_y(node) if node.get('x') is not None else None)):
                text='' if value is None else str(value) if col==1 else f'{value:.9g}'; item=QW.QTableWidgetItem(text); item.setData(QC.Qt.UserRole,node['id']); item.setTextAlignment(QC.Qt.AlignCenter)
                if col==1 or node.get('locked') or tr.get('locked'):item.setFlags(item.flags()&~QC.Qt.ItemIsEditable)
                if node.get('locked'):item.setForeground(QG.QColor('#a4a4a4'))
                self.point_table.setItem(row,col,item)
            if selected==node['id']:self.point_table.selectRow(row)
        locked=sum(bool(n.get('locked')) for n in rows); self.all_point_lock.blockSignals(True); self.all_point_lock.setCheckState(QC.Qt.Checked if rows and locked==len(rows) else QC.Qt.PartiallyChecked if locked else QC.Qt.Unchecked); self.all_point_lock.setEnabled(bool(tr and rows and not tr.get('locked'))); self.all_point_lock.blockSignals(False); self.all_point_lock.setGeometry(3,0,24,self.point_table.horizontalHeader().height())
        self.point_table.blockSignals(False); self.point_table.verticalScrollBar().setValue(scroll); self._point_table_sync=False
        self.point_table_caption.setText(('峰值点' if not tr or tr['method']=='points' else '引导线')+' · '+('寻峰结果' if d['view']=='result' else '初始点')); self.point_count.setText(str(len(rows))+' 个点')
        self.result_view_action.setEnabled(bool(tr and d.get('result') is not None))

    def point_row_selected(self):
        if self._point_table_sync or not self.current_track():return
        row=self.point_table.currentRow(); rows=self.draft_rows()
        self.draft()['selected']=rows[row]['id'] if 0<=row<len(rows) else None
        self.draw(preserve=True)

    def draft_snapshot(self,tr):
        self.capture_draft(tr)
        return copy.deepcopy({key:tr.get(key) for key in ('editor','points','point_order','anchors','guides','show_guides','marks','method','guide_kind','search_mode','search_radius')})

    def commit_draft(self,before,label,first=False):
        tr=self.current_track(); e=self.editor(tr)
        for d in e['drafts'].values():d['final']=False; d['confirmed_view']=None
        d=self.draft(tr)
        if first and len([v for v in e['drafts'].values() if v['initial'] or v.get('result')])==1:d['final']=True; d['confirmed_view']=d['view']
        self.load_draft(tr,tr['method'])
        if tr.get('result_table'):self.store_track_table(tr)
        after=self.draft_snapshot(tr)
        if before!=after:self.command_past.append(dict(kind='point_draft',track=tr['id'],before=before,after=after,label=label)); self.command_future=[]
        self._point_redo=[]; self.mark_dirty(label); self.refresh_results(); self.draw(preserve=True); self.sync_track_controls()

    def point_cell_changed(self,item):
        if self._point_table_sync or item.column()<2:return
        def change():
            tr=self.editable_track(); rows=self.draft_rows(); n=rows[item.row()]
            if n.get('locked'):return
            value=float(item.text())
            if not np.isfinite(value):raise ValueError('请输入有限坐标。')
            before=self.draft_snapshot(tr); x=value if item.column()==2 else n.get('x'); y=value if item.column()==3 else self.anchor_y(n) if n.get('x') is not None else np.nan
            if x is None:x=float(np.mean(self.plot.ax.get_xlim()))
            if not np.isfinite(y):y=float(np.mean(self.plot.ax.get_ylim()))
            self.locate_draft_node(x,y,n); self.sync_result_points(tr); self.commit_draft(before,'编辑峰位坐标')
        self.invoke(change)

    def lock_draft_point(self,key):
        tr=self.editable_track(); node=next(n for n in self.draft_rows() if n['id']==key); node['locked']=not node.get('locked')
        if self.draft()['view']=='result':
            for n in self.draft()['initial']:
                if n.get('sid')==node.get('sid'):n['locked']=node['locked']
        self.mark_dirty('锁定 / 解锁峰位点'); self.sync_track_controls(); self.draw(preserve=True)

    def lock_all_points(self,checked):
        tr=self.current_track()
        if not tr or tr.get('locked'):return
        for n in self.draft_rows():n['locked']=bool(checked)
        if self.draft()['view']=='result':
            for n in self.draft()['initial']:n['locked']=bool(checked)
        self.mark_dirty('锁定 / 解锁全部峰位点'); self.sync_track_controls(); self.draw(preserve=True)

    def final_table_changed(self,checked):
        tr=self.current_track()
        if not tr:return
        d=self.draft(tr); d['final']=bool(checked)
        d['confirmed_view']=d['view'] if checked else None
        if checked:
            other=self.editor(tr)['drafts']['guide' if tr['method']=='points' else 'points']; other['final']=False; other['confirmed_view']=None
        self.mark_dirty('确认最终追踪表')

    def draft_style_changed(self):
        tr=self.current_track()
        if tr and not tr.get('locked'):self.draft(tr)['shape']=self.point_shape.currentData(); self.mark_dirty('峰位点样式'); self.draw(preserve=True)

    def guide_style_changed(self):
        if not getattr(self,'_draft_ready',False):return
        tr=self.current_track()
        if tr and not tr.get('locked'):
            self.draft(tr).update(line_width=self.guide_line_width.value(),line_style=self.guide_line_style.currentData())
            self.mark_dirty('引导线显示样式');self.draw(preserve=True)

    def track_size_changed(self,value):
        if getattr(self,'_draft_ready',False) and self.current_track():self.draft()['size']=float(value)
        return super().track_size_changed(value)

    def sync_result_points(self,tr):
        d=self.draft(tr)
        if d['view']!='result':return
        points={}
        for n in d.get('result') or []:
            if n.get('x') is not None:points[n['sid']]=dict(x=n['x'],y=n.get('raw_y',0.),step_id=n.get('step_id'),status='人工确认')
        d['points']=points; d['mirror_points']=copy.deepcopy(points); tr['points']=points; d['point_order']=[sid for sid in self.track_order(tr) if sid in points]; tr['point_order']=d['point_order']
        if tr.get('result_table'):self.store_track_table(tr)

    def add_draft_row(self,above=False):
        tr=self.editable_track(); rows=self.draft_rows(); d=self.draft(tr); before=self.draft_snapshot(tr); at=next((i for i,n in enumerate(rows) if n['id']==d['selected']),len(rows)) if above else len(rows)
        valid=[(i,n) for i,n in enumerate(rows) if n.get('x') is not None]
        left=next((n for i,n in reversed(valid) if i<at),None); right=next((n for i,n in valid if i>=at),None)
        if left and right:x=(left['x']+right['x'])/2; y=(self.anchor_y(left)+self.anchor_y(right))/2
        elif left:x=left['x']+max(1.,np.ptp(self.plot.ax.get_xlim())*.015); y=self.anchor_y(left)
        elif right:x=right['x']-max(1.,np.ptp(self.plot.ax.get_xlim())*.015); y=self.anchor_y(right)
        else:x=float(np.mean(self.plot.ax.get_xlim())); y=float(np.mean(self.plot.ax.get_ylim()))
        node=self.locate_draft_node(x,y); first=not any(v['initial'] or v.get('result') for v in self.editor(tr)['drafts'].values()); rows.insert(at,node); d['selected']=node['id']; self.sync_result_points(tr); self.commit_draft(before,'添加峰位点',first)

    def delete_draft_row(self):
        tr=self.editable_track(); d=self.draft(tr); rows=self.draft_rows(); selected=d.get('selected'); fallback=next((i for i in range(len(rows)-1,-1,-1) if rows[i].get('x') is not None),-1); index=next((i for i,n in enumerate(rows) if n['id']==selected),fallback)
        if index<0 or rows[index].get('locked'):return
        before=self.draft_snapshot(tr); rows.pop(index); d['selected']=None
        if d['view']=='result' and not any(n.get('x') is not None for n in rows):d['view']='initial'; d['initial']=[]; d['points']={}; d['point_order']=[]; tr['points']={}
        self.sync_result_points(tr); self.commit_draft(before,'删除峰位点')

    def move_draft_row(self,delta):
        tr=self.editable_track(); rows=self.draft_rows(); index=next((i for i,n in enumerate(rows) if n['id']==self.draft()['selected']),-1); other=index+delta
        if index<0 or not 0<=other<len(rows):return
        before=self.draft_snapshot(tr); rows[index],rows[other]=rows[other],rows[index]; self.commit_draft(before,'调整峰位点顺序')

    def point_context_menu(self,pos):
        if not self.current_track() or self.current_track().get('locked'):return
        menu=QW.QMenu(self.point_table)
        for label,fn in [('添加行',lambda:self.add_draft_row(True)),('删除峰',self.delete_draft_row),('上移',lambda:self.move_draft_row(-1)),('下移',lambda:self.move_draft_row(1))]:menu.addAction(label,lambda checked=False,f=fn:self.invoke(f))
        menu.exec_(self.point_table.viewport().mapToGlobal(pos))

    def canvas_click(self,event):
        if not getattr(self,'_draft_ready',False) or self.stage!='track' or self.mode not in ('guide','mark','track','browse'):
            return super().canvas_click(event)
        tr=self.current_track()
        if not tr or event.button!=1 or event.inaxes is not self.plot.ax or event.xdata is None:return
        self.capture_draft(tr); d=self.draft(tr); rows=self.draft_rows(tr); pixel=np.array([event.x,event.y]); threshold=10*self.plot.canvas.device_pixel_ratio/self.page_view.factor
        hits=[]
        for node in rows:
            if node.get('x') is None:continue
            distance=np.linalg.norm(self.plot.ax.transData.transform((node['x'],self.anchor_y(node)))-pixel)
            if distance<threshold:hits.append((distance,node))
        self.plot.canvas.setFocus()
        if hits:
            node=min(hits,key=lambda v:v[0])[1]; d['selected']=node['id']; self.refresh_point_table()
            if not tr.get('locked') and not node.get('locked'):
                self._draft_drag=dict(kind='node',id=node['id'],start=(event.xdata,event.ydata),before=self.draft_snapshot(tr))
            self.draw(preserve=True); return
        if tr.get('locked') or self.mode=='browse' or not self.tracking_enabled():return
        if self.mode=='guide' and len(rows)>1:
            path=sampled_path([(n['x'],self.anchor_y(n)) for n in rows if n.get('x') is not None],d['kind'])
            if len(path)>1 and point_path_distance(pixel,self.plot.ax.transData.transform(path))<8*self.plot.canvas.device_pixel_ratio/self.page_view.factor:
                self._draft_drag=dict(kind='line',start=(event.xdata,event.ydata),before=self.draft_snapshot(tr)); return
        if self.mode=='track':
            sp=self.nearest_spectrum(event)
            if sp:self.manual_track(sp,event.xdata)
            return
        before=self.draft_snapshot(tr); first=not any(v['initial'] or v.get('result') for v in self.editor(tr)['drafts'].values()); node=self.locate_draft_node(event.xdata,event.ydata)
        d['view']='initial'; d['initial'].append(node); d['selected']=node['id']; self.commit_draft(before,'添加初始峰位点' if tr['method']=='points' else '添加引导节点',first)

    def canvas_motion(self,event):
        if not self._draft_drag:return super().canvas_motion(event)
        tr=self.current_track()
        if not tr or tr.get('locked') or event.inaxes is not self.plot.ax or event.xdata is None:return
        drag=self._draft_drag; rows=self.draft_rows(tr)
        if drag['kind']=='node':
            n=next((n for n in rows if n['id']==drag['id']),None)
            if n and not n.get('locked'):self.locate_draft_node(event.xdata,event.ydata,n)
        else:
            before=drag['before']['editor']['drafts'][tr['method']]; originals=before['initial'] if before['view']=='initial' else before['result']; byid={n['id']:n for n in originals}; dx=event.xdata-drag['start'][0]; dy=event.ydata-drag['start'][1]
            for n in rows:
                if n.get('locked') or n.get('x') is None:continue
                old=byid[n['id']]; self.locate_draft_node(old['x']+dx,self.anchor_y(old)+dy,n)
        drag['changed']=True; self.sync_result_points(tr); self.draw(preserve=True)

    def canvas_release(self,event):
        if not self._draft_drag:return super().canvas_release(event)
        drag=self._draft_drag; self._draft_drag=None
        if drag.get('changed'):self.commit_draft(drag['before'],'移动峰位点 / 引导线')

    def eventFilter(self,obj,event):
        if getattr(self,'_draft_ready',False) and event.type()==QC.QEvent.KeyPress:
            canvas=obj in (self.plot.canvas,self.page_view,self.page_view.viewport(),self.point_table,self.point_table.viewport())
            if canvas and self.stage=='track' and event.key()==QC.Qt.Key_Escape:
                if self._draft_drag:self.current_track().update(self._draft_drag['before'])
                self._draft_drag=None; self.set_mode('idle'); return True
            if canvas and self.stage=='track' and event.key()==QC.Qt.Key_Delete:
                tr=self.current_track()
                if tr and not tr.get('locked'):
                    if obj in (self.point_table,self.point_table.viewport()):self.delete_draft_row()
                    elif self.tracking_enabled():self.rewind_tracking_point()
                return True
        return super().eventFilter(obj,event)

    def manual_track(self,sp,x):
        result=super().manual_track(sp,x)
        if getattr(self,'_draft_ready',False):self.draft()['view']='result'; self.capture_draft(self.current_track()); self.draw(preserve=True)
        return result

    def track_nodes(self,tr):
        if not getattr(self,'_draft_ready',False):return super().track_nodes(tr)
        return [(n['x'],self.anchor_y(n)) for n in self.draft(tr)['initial'] if n.get('x') is not None]

    def find_along_guide(self):
        if not getattr(self,'_draft_ready',False):return super().find_along_guide()
        tr=self.editable_track()
        if self.stage!='track' or self.document_mode!='graph':return
        d=self.capture_draft(tr); marks=d['initial']
        if not marks:return
        before=self.draft_snapshot(tr); self.prepare_transforms(); method=tr['method']; radius=float(self.radius.value()); mode=self.search_method.currentData(); path=sampled_path(self.track_nodes(tr),d['kind']); scale=self.plot.ax.transData.transform((1.,1.))-self.plot.ax.transData.transform((0.,0.)); y_scale=abs(scale[1]/scale[0]); points={}
        locked={n['sid']:n for n in (d.get('result') or []) if n.get('locked')}
        for n in marks:
            if n.get('locked'):locked[n['sid']]=n
        for sp in self.visible:
            sid=sp.id
            if sid not in tr['order']:continue
            self.ensure_spectrum_editable(sp)
            if sid in locked:
                n=locked[sid]; points[sid]=dict(x=n.get('x'),y=n.get('raw_y'),step_id=n.get('step_id',sp.data.id),status='人工确认' if n.get('x') is not None else '待审核缺失'); continue
            rough=[n for n in marks if n.get('sid')==sid]
            if method=='points' and not rough:continue
            endpoint=sid in (marks[0]['sid'],marks[-1]['sid']); choices=[]
            for peak in candidates(sp.data.x,sp.data.y,self.prominence.value()):
                p=(peak['x'],float(self.transform(sp,peak['y'])))
                if method=='points' and mode=='horizontal':
                    distance=min(abs(p[0]-n['x']) for n in rough); limit=radius/2.
                elif method=='points' or endpoint:
                    nodes=rough if method=='points' else [n for n in (marks[0],marks[-1]) if n['sid']==sid]
                    distance=min(point_path_distance(p,[(n['x'],self.anchor_y(n))],y_scale) for n in nodes); limit=radius
                elif mode=='horizontal':distance=horizontal_distance(p,path); limit=radius/2.
                else:distance=point_path_distance(p,path,y_scale); limit=radius
                if distance<=limit:choices.append((distance,peak))
            best=min(choices,key=lambda v:v[0])[1] if choices else None
            if best is None and mode=='horizontal' and (method=='points' or not endpoint):
                predictions=[n['x'] for n in rough] if method=='points' else crossing_x(path,sp.data.x,self.transform(sp,sp.data.y)); fallback=[]
                for center in predictions:
                    indices=np.flatnonzero((abs(sp.data.x-center)<=radius/2.)&np.isfinite(sp.data.y))
                    if len(indices):
                        j=int(indices[np.argmax(sp.data.y[indices])]); fallback.append(dict(x=float(sp.data.x[j]),y=float(sp.data.y[j]),horizontal_fallback=True))
                if fallback:best=min(fallback,key=lambda p:min(abs(p['x']-x) for x in predictions))
            points[sid]=dict(**best,status='寻峰结果',step_id=sp.data.id,from_guide=method=='guide') if best else dict(x=None,y=None,status='待审核缺失',step_id=sp.data.id)
        tr['points']=points; tr['point_order']=[sid for sid in self.track_order(tr) if finite_point(points.get(sid,{}))]; tr['search_mode']=mode; tr['search_radius']=radius; d.update(points=points,point_order=tr['point_order'],view='result',search=mode,value=radius); self.capture_draft(tr)
        self.store_track_table(tr,name=(self.figure_record() or {}).get('name',tr['name'])); self.refresh_tree(); self.set_mode('track'); self.commit_draft(before,'寻峰')
        if any(finite_point(p) for p in points.values()) and sum(bool(v['initial'] or v.get('result')) for v in self.editor(tr)['drafts'].values())==1:d['final']=True; d['confirmed_view']='result'; self.sync_track_controls()
        return points

    def render_peak_tracks(self,ax,interactive=False):
        if not getattr(self,'_draft_ready',False):return super().render_peak_tracks(ax,interactive)
        if self.stage=='raw':return
        self._track_geometry=[]; self._guide_xy=[]; active={s.id for s in self.visible}
        for tr in self.project.tracks:
            if not tr.get('visible',True) or not active.intersection(tr.get('order',[])):continue
            d=self.capture_draft(tr); nodes=self.draft_rows(tr); locked=tr.get('locked'); alpha=.28 if locked else 1.; size=d['size']*(.8 if locked else 1.); xy=[]
            for i,n in enumerate(nodes):
                if n.get('x') is None or n.get('sid') not in active:xy.append((np.nan,np.nan)); continue
                if d['view']=='result' and n.get('step_id')!=self.project.spectrum(n['sid']).data.id:xy.append((np.nan,np.nan)); continue
                x=n['x']; y=self.anchor_y(n)
                if not np.isfinite(y):xy.append((np.nan,np.nan)); continue
                xy.append((x,y)); color='#8b9097' if n.get('locked') and not locked else self.track_color(tr,i,len(nodes)); shape=d['shape']; marker='o' if shape=='open' else shape
                line,=ax.plot([x],[y],marker=marker,linestyle='',ms=size,color=color,mfc='white' if shape=='open' else color,mec=color,alpha=alpha,zorder=10)
                line.set_gid(('track-point:' if d['view']=='result' else 'mark_point:' if tr['method']=='points' else 'guide_point:')+tr['id']+':'+n['sid'])
                if not locked:self.render_track_number(ax,tr,i+1,x,y,size)
                if tr is self.current_track() and not locked:
                    self._track_geometry.append(dict(kind='draft',id=n['id'],sid=n['sid'],x=x,y=y))
                    if interactive and d.get('selected')==n['id']:ax.plot(x,y,'o',ms=size+4,mfc='none',mec='#c29a4e',mew=1,zorder=15)
            if tr.get('connect',True) and len(xy)>1:
                if d['view']=='initial' and all(np.isfinite(p).all() for p in xy):path=sampled_path(xy,d['kind'] if tr['method']=='guide' else 'straight')
                else:path=np.asarray(xy,float)
                line,=ax.plot(path[:,0],path[:,1],linestyle=d['line_style'] if tr['method']=='guide' else '--',color=self.track_color(tr),lw=d['line_width'] if tr['method']=='guide' else .85,alpha=alpha,zorder=7); line.set_gid(('track-line:' if d['view']=='result' else 'track-guide:')+tr['id'])
                if tr is self.current_track() and tr['method']=='guide':self._guide_xy=path.tolist()

    def rewind_tracking_point(self):
        if not getattr(self,'_draft_ready',False):return super().rewind_tracking_point()
        tr=self.current_track()
        if not tr or tr.get('locked') or not self.tracking_enabled():return
        if self.command_past and self.command_past[-1]['kind']=='point_draft' and self.command_past[-1]['track']==tr['id']:
            cmd=self.command_past.pop(); self.command_future.append(cmd); self.apply_command(cmd,'before')
        else:self.delete_draft_row()

    def undo(self):
        if getattr(self,'_draft_ready',False) and self.command_past and self.command_past[-1]['kind']=='point_draft':
            key=self.command_past[-1]['track']; tr=next((t for t in self.project.tracks if t['id']==key),None)
            if tr and tr.get('locked'):self.status_text.setText('请先解锁轨迹再修改峰位。'); return
        return super().undo()

    def redo(self):
        if getattr(self,'_draft_ready',False) and self.command_future and self.command_future[-1]['kind']=='point_draft':
            tr=self.current_track()
            if not tr or tr.get('locked'):return
            cmd=self.command_future.pop(); self.command_past.append(cmd); self.apply_command(cmd,'after'); return
        return super().redo()

    def apply_command(self,command,side):
        if command['kind']=='point_draft':
            tr=next((t for t in self.project.tracks if t['id']==command['track']),None)
            if tr:
                tr.update(copy.deepcopy(command[side])); self.load_draft(tr,tr['method']); self.mark_dirty('撤销 / 重做峰位编辑'); self.refresh_results(); self.draw(preserve=True)
            return
        return super().apply_command(command,side)

    def refresh_ordered_tracks(self,*args,**kwargs):
        result=super().refresh_ordered_tracks(*args,**kwargs)
        for tr in self.project.tracks:
            if 'editor' not in tr:continue
            rank={sid:i for i,sid in enumerate(self.track_order(tr))}
            for d in self.editor(tr)['drafts'].values():
                if d.get('result'):d['result'].sort(key=lambda n:rank.get(n.get('sid'),len(rank)))
            for method,d in self.editor(tr)['drafts'].items():
                if method!=tr['method'] and d.get('result_table'):
                    proxy=dict(tr,method=method,points=d['points'],point_order=d['point_order'],result_table=d['result_table']); self.store_track_table(proxy)
        self.draw(preserve=True); return result

    def export_current_track(self):
        if not getattr(self,'_draft_ready',False):return super().export_current_track()
        tr=self.current_track()
        if not tr:raise ValueError('请先选择轨迹。')
        rows,columns=self.current_draft_table(tr); path,_=QW.QFileDialog.getSaveFileName(self,'导出追踪表',tr['name']+'.csv','CSV (*.csv)')
        if path:
            import pandas as pd
            pd.DataFrame(rows,columns=columns).to_csv(path,index=False,encoding='utf-8-sig',na_rep='')

    def current_draft_table(self,tr):
        d=self.capture_draft(tr)
        if d['view']=='result':
            rows=[]
            for n in d.get('result') or []:
                sp=self.project.spectrum(n['sid']); value=n.get('x') if n.get('step_id')==sp.data.id else None
                rows.append([sp.name,value])
            return rows,['谱线名称',self.x_result_label()]
        return [[i+1,n.get('x'),self.anchor_y(n)] for i,n in enumerate(d['initial'])],['峰序号','X','Y']

    def store_track_table(self,tr,*args,**kwargs):
        table=super().store_track_table(tr,*args,**kwargs)
        if getattr(self,'_draft_ready',False):
            self.draft(tr)['result_table']=table['id']; table['metadata']['method']=tr['method']
        return table

    def open_result_table(self,identifier):
        if getattr(self,'_draft_ready',False):
            table=next((t for t in self.project.tables if t['id']==identifier),None)
            tr=next((t for t in self.project.tracks if table and t['id']==table.get('source',{}).get('track')),None)
            method=table.get('metadata',{}).get('method') if table else None
            if tr and method in ('points','guide'):
                self.capture_draft(tr); self.load_draft(tr,method)
                self.track_combo.blockSignals(True); self.track_combo.setCurrentIndex(self.track_combo.findData(tr['id'])); self.track_combo.blockSignals(False)
        return super().open_result_table(identifier)

    def edit_track_result(self,item):
        tr=self.current_track(); before=copy.deepcopy(tr['points']) if tr else None
        result=super().edit_track_result(item)
        if tr and before!=tr['points'] and getattr(self,'_draft_ready',False):
            for d in self.editor(tr)['drafts'].values():d['final']=False; d['confirmed_view']=None
            self.capture_draft(tr)
        return result

    def save_trace_snapshot(self):
        tr=self.current_track()
        if not tr:raise ValueError('请先选择轨迹。')
        rows,columns=self.current_draft_table(tr); name,ok=QW.QInputDialog.getText(self,'保存追踪结果','名称',text=(self.figure_record() or {}).get('name',tr['name'])+' · '+tr['name'])
        if not ok or not name.strip():return
        table=dict(id=uid(),name=name.strip(),columns=columns,rows=json_ready(rows),source=dict(kind='speake_track_snapshot',track_snapshot=tr['id']),roles={},metadata=dict(speake_project=self.active_project,artifact_kind='track',method=tr['method'],initial_coordinates=self.draft(tr)['view']=='initial',final=self.draft(tr)['final'],draft=copy.deepcopy(self.draft(tr))))
        self.project.tables.append(table); self.workspace_state.setdefault('documents',[]).append(dict(id=uid(),project=self.active_project,name=table['name'],kind='track',kind_label='追踪数据',table=table['id'])); self.mark_dirty('保存独立追踪结果'); self.refresh_tree(); self.open_result_table(table['id']); return table
