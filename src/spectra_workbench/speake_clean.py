import copy
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from .widgets import button,note,spin
from .speake_widgets import Segments,icon
from .speake_data import pipeline,append_operation,update_mask,segment_plan,factors,index_ranges
from .core import uid
from .dataio import numbers

class CleanMixin:
    def make_speake_clean(self):
        panel,layout=self.panel();self.clean_nav=Segments([('screen','点/区域',None),('stitch','强度校正',None),('other','其他信息',None)]);layout.addWidget(self.clean_nav)
        self.clean_pages=QW.QStackedWidget();layout.addWidget(self.clean_pages)
        page=QW.QWidget();pl=QW.QVBoxLayout(page);pl.setContentsMargins(0,3,0,0);self.screen_nav=Segments([('point','单点屏蔽','point'),('area','区域屏蔽','polygon')]);pl.addWidget(self.screen_nav)
        self.point_tools=QW.QWidget();l=QW.QVBoxLayout(self.point_tools);l.setContentsMargins(0,0,0,0);l.addWidget(button('点击数据点置空',self.point_mode,True));pl.addWidget(self.point_tools)
        self.area_tools=QW.QWidget();grid=QW.QGridLayout(self.area_tools);grid.setContentsMargins(0,0,0,0)
        for i,(key,text) in enumerate([('rect','矩形'),('square','正方形'),('circle','圆形'),('ellipse','椭圆'),('polygon','多边形'),('lasso','自由圈选')]):
            b=QW.QToolButton();b.setIcon(icon(key));b.setText(text);b.setToolButtonStyle(QC.Qt.ToolButtonTextBesideIcon);b.setMinimumHeight(31);b.clicked.connect(lambda checked,k=key:self.set_mode('screen_'+k));grid.addWidget(b,i//2,i%2)
        pl.addWidget(self.area_tools);pl.addWidget(note('直接在图中画封闭区域。圈内所选谱的 Y 置空，X 和行数保留；堆叠、单谱、叠合均可。多边形点首点或双击闭合，Esc 退出。'))
        self.mask_list=QW.QTreeWidget();self.mask_list.setHeaderLabels(['屏蔽区域','点数']);self.mask_list.setMinimumHeight(110);self.mask_list.setMaximumHeight(220);self.mask_list.setRootIsDecorated(False);self.mask_list.itemChanged.connect(self.mask_item_changed);self.mask_list.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.mask_list.customContextMenuRequested.connect(self.mask_context);pl.addWidget(self.mask_list)
        row=QW.QHBoxLayout();row.addWidget(button('移除所选区域',self.remove_region));row.addWidget(button('撤销',self.undo));pl.addLayout(row);self.clean_pages.addWidget(page)
        page=QW.QWidget();pl=QW.QVBoxLayout(page);pl.setContentsMargins(0,3,0,0);pl.addWidget(QW.QLabel('各段末尾 X'));self.breaks.setPlaceholderText('例如 798, 998');pl.addWidget(self.breaks);pl.addWidget(button('在主图点击接缝',lambda:self.set_mode('seam')))
        self.stitch_centers=QW.QLineEdit();self.stitch_centers.setPlaceholderText('留空为各段中点；也可逐段填写');pl.addWidget(QW.QLabel('可信中心 X（可选）'));pl.addWidget(self.stitch_centers)
        self.limit_factors=QW.QCheckBox('乘法因子限制在 0–1');self.limit_factors.setChecked(True);pl.addWidget(self.limit_factors)
        form=QW.QFormLayout();form.addRow('接缝参考点数',self.edge_points);pl.addLayout(form);pl.addWidget(note('中心因子为 1；左右用二次函数平滑过渡到各自边缘倍率。拼接定位取相邻末尾和开头 X 的中点。'))
        pl.addWidget(button('预览拼谱校正',self.preview_stitch,True));pl.addWidget(button('应用预览到工作数据',self.apply_preview))
        self.factor_figure=Figure(figsize=(3,1.7),layout='constrained',facecolor='white');self.factor_canvas=FigureCanvasQTAgg(self.factor_figure);self.factor_canvas.setMinimumHeight(140);pl.addWidget(self.factor_canvas);self.stitch_report=note('');pl.addWidget(self.stitch_report);self.clean_pages.addWidget(page)
        page=QW.QWidget();pl=QW.QVBoxLayout(page);pl.setContentsMargins(0,3,0,0);pl.addWidget(QW.QLabel('其他清洗'));pl.addWidget(self.clean_kind);form=QW.QFormLayout()
        for name,w in [('平滑窗口',self.window),('基线 λ',self.lam),('基线 p',self.asym),('重采样点数',self.resample_n)]:form.addRow(name,w)
        pl.addLayout(form);pl.addWidget(button('预览所选处理',self.preview_clean));pl.addWidget(button('应用预览',self.apply_preview,True));pl.addWidget(button('裁切 X 范围…',self.crop_data));pl.addWidget(button('检查数据质量',self.inspect_quality));self.data_info=note('');pl.addWidget(self.data_info);self.clean_pages.addWidget(page)
        layout.addWidget(button('放弃预览 / 退出绘制',self.discard_preview));layout.addStretch()
        self.clean_nav.changed.connect(lambda key:self.clean_pages.setCurrentIndex({'screen':0,'stitch':1,'other':2}[key]));self.clean_nav.select('screen');self.screen_nav.changed.connect(self.screen_page);self.screen_nav.select('point');self.screen_page('point');return panel
    def screen_page(self,key):self.point_tools.setVisible(key=='point');self.area_tools.setVisible(key=='area');self.set_mode('browse')
    def point_mode(self):
        self.set_plot_kind('both');self.show_graph();self.set_mode('point')
    def screen_regions(self):
        records={}
        for sp in self.workspace_spectra():
            for op in pipeline(sp)['ops']:
                if op['kind']!='mask':continue
                row=records.setdefault(op['id'],dict(op,count=0,spectra=[]));row['count']+=sum(b-a+1 for a,b in op['ranges']);row['spectra'].append(sp.id)
        return list(records.values())
    def refresh_mask_list(self):
        if not hasattr(self,'mask_list'):return
        self.mask_list.blockSignals(True);self.mask_list.clear()
        for r in self.screen_regions():
            item=QW.QTreeWidgetItem([r.get('name','区域屏蔽'),str(r['count'])]);item.setData(0,QC.Qt.UserRole,r['id']);item.setFlags(item.flags()|QC.Qt.ItemIsUserCheckable);item.setCheckState(0,QC.Qt.Checked if r.get('active',True) else QC.Qt.Unchecked);self.mask_list.addTopLevelItem(item)
        self.mask_list.blockSignals(False)
        sp=self.current(False)
        if sp and hasattr(self,'data_info'):self.data_info.setText(f'{len(sp.data.x)} 行；有效 Y {np.isfinite(sp.data.y).sum()}；空值 {np.isnan(sp.data.y).sum()}。原始数据与处理步骤分别保存。')
        self.refresh_factor_plot()
    def mask_item_changed(self,item,col):self.change_region(item.data(0,QC.Qt.UserRole),item.checkState(0)==QC.Qt.Checked)
    def change_region(self,identifier,active=None,remove=False):
        affected=[s for s in self.workspace_spectra() if any(op.get('id')==identifier for op in pipeline(s)['ops'])];before=self.data_snapshot(affected)
        for sp in affected:update_mask(sp,identifier,active,remove)
        self.commit_data(before,'移除屏蔽区域' if remove else '切换屏蔽区域')
    def remove_region(self):
        item=self.mask_list.currentItem()
        if item:self.change_region(item.data(0,QC.Qt.UserRole),remove=True)
    def mask_context(self,pos):
        item=self.mask_list.itemAt(pos)
        if not item:return
        identifier=item.data(0,QC.Qt.UserRole);menu=QW.QMenu(self);menu.addAction('释放 / 启用区域',lambda:self.change_region(identifier,item.checkState(0)!=QC.Qt.Checked));menu.addAction('移除区域并恢复 Y',lambda:self.change_region(identifier,remove=True));menu.addAction('撤销',self.undo);menu.exec_(self.mask_list.viewport().mapToGlobal(pos))
    def apply_data_ops(self,operations,label):
        if self.stage=='raw' or getattr(self,'data_version','current')=='raw':raise ValueError('原始备份只读；请在清洗区选择“当前工作数据”后处理同一数据组。')
        from .speake_data import evaluate_pipeline
        prepared=[]
        for sid,op in operations.items():
            sp=self.project.spectrum(sid);pipe=pipeline(sp);pipe['ops'].append(copy.deepcopy(op));x,y=evaluate_pipeline(sp,pipe);prepared.append((sp,x,y,pipe))
        before=self.data_snapshot([r[0] for r in prepared])
        for sp,x,y,pipe in prepared:sp.add(x,y,label,dict(speake_pipeline=pipe))
        self.commit_data(before,label)
    def preview_stitch(self):
        breaks=numbers(self.breaks.text());centers=numbers(self.stitch_centers.text());limited=self.limit_factors.isChecked();edge=self.edge_points.value()
        def compute(job):
            sid,parent,x,y=job;plan=segment_plan(x,y,breaks,centers,limited,edge);op=dict(kind='stitch',plan=plan)
            return dict(x=x,y=y*factors(x,plan),parent=parent,label='拼谱二次校正',params=dict(operation=op))
        self.prepare_preview(compute,'拼谱二次校正')
    def refresh_factor_plot(self):
        if not hasattr(self,'factor_figure'):return
        self.factor_figure.clear();ax=self.factor_figure.add_subplot(111);self.stitch_report.setText('中心固定 1；请先预览。')
        result=next((r for r in self.preview.values() if r.get('params',{}).get('operation',{}).get('kind')=='stitch'),None)
        if result:
            plan=result['params']['operation']['plan'];x=result['x'];ax.plot(x,factors(x,plan),color='#9a7944',lw=1.3)
            for s in plan['segments']:ax.plot(s['c'],1,'o',ms=3,color='#9a7944')
            self.stitch_report.setText('接缝参考差值（校正前 → 后）：\n'+'\n'.join(f'X={j["x"]:.7g}：{j["before"]:.6g} → {j["after"]:.6g}' for j in plan['junctions']))
        ax.set(xlabel='X',ylabel='Factor');ax.tick_params(labelsize=8);self.factor_canvas.draw_idle()
    def preview_clean(self):
        from .speake_data import evaluate_pipeline,runs
        kind=self.clean_kind.currentIndex();ops=[dict(kind='normalize',mode=m) for m in ('max','minmax','area')]+[dict(kind='smooth',window=self.window.value()),dict(kind='baseline',lam=self.lam.value(),asymmetry=self.asym.value())]
        if kind<5:
            op=ops[kind]
            def compute(job):
                sid,parent,x,y=job;sp=self.project.spectrum(sid);pipe=pipeline(sp);pipe['ops'].append(op);xx,yy=evaluate_pipeline(sp,pipe);return dict(x=xx,y=yy,parent=parent,label=self.clean_kind.itemText(kind),params=dict(operation=op))
        else:
            n=self.resample_n.value()
            def compute(job):
                sid,parent,x,y=job;xx=np.linspace(x[0],x[-1],n);yy=np.full(n,np.nan)
                for a,b in runs(np.isfinite(y)):
                    if b-a<2:continue
                    inside=(xx>=x[a])&(xx<=x[b-1]);yy[inside]=np.interp(xx[inside],x[a:b],y[a:b])
                return dict(x=xx,y=yy,parent=parent,label='等间距重采样',params=dict(count=n,preserve_missing_intervals=True))
        self.prepare_preview(compute,self.clean_kind.currentText())
    def preview_noise(self):
        operations={sid:dict(kind='mask',id=uid(),name='噪点屏蔽',ranges=index_ranges(mask),active=True) for sid,mask in self.noise_masks.items() if mask.any()};self.apply_data_ops(operations,'噪点 Y 置空')
    def apply_preview(self):
        if self.stage=='raw' or getattr(self,'data_version','current')=='raw':raise ValueError('原始备份只读，请切回当前工作数据后应用。')
        if not self.preview:raise ValueError('请先生成预览。')
        for sid,r in self.preview.items():
            if self.project.spectrum(sid).data.id!=r['parent']:raise ValueError('数据版本已改变，请重新预览。')
        operations={sid:r['params']['operation'] for sid,r in self.preview.items() if 'operation' in r['params']}
        remaining={sid:r for sid,r in self.preview.items() if 'operation' not in r['params']}
        if operations:self.apply_data_ops(operations,'应用清洗预览')
        if remaining:
            before=self.data_snapshot([self.project.spectrum(sid) for sid in remaining])
            for sid,r in remaining.items():self.project.spectrum(sid).add(r['x'],r['y'],r['label'],r['params'])
            self.commit_data(before,'应用重采样')
        self.preview={};self.noise_masks={};self.set_mode('browse');self.refresh_mask_list();self.draw()
    def crop_data(self):
        if self.stage=='raw' or getattr(self,'data_version','current')=='raw':raise ValueError('原始备份只读，请切回当前工作数据后裁切。')
        text,ok=QW.QInputDialog.getText(self,'裁切工作数据','X 下限, 上限')
        if not ok:return
        values=numbers(text)
        if len(values)!=2 or values[0]>=values[1]:raise ValueError('请输入递增的两个 X 值。')
        spectra=self.require_targets();prepared=[]
        for sp in spectra:
            mask=(sp.data.x>=values[0])&(sp.data.x<=values[1])
            if mask.sum()<3:raise ValueError('裁切结果至少保留三行 X。')
            prepared.append((sp,sp.data.x[mask],sp.data.y[mask]))
        before=self.data_snapshot(spectra)
        for sp,x,y in prepared:sp.add(x,y,'裁切 X 范围',dict(bounds=values))
        self.commit_data(before,'裁切 X 范围')
