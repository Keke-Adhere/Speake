"""Hierarchical curve selection, coordinate alignment and reproducible sums."""
import copy
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from PyQt5 import QtCore as QC,QtWidgets as QW
from .raw_sum_dialog_base import RawSumDialog as BaseSumDialog
from .raw_curve_sources import CurveScanWorker,CurveColumnsDialog,read_curve_frame,curve_xy
from .analysis_selection import RecordSelection
from .dioptas_data import FOLDER_FILTER_MODES,normalize_folder_filter
from .raw_sum import align_and_sum
from .core import Spectrum,now
from .shared_data import table_record
from .widgets import button,note,spin,fill_table


class RawSumDialog(BaseSumDialog):
    def __init__(self,project,parent=None):
        self.external_entries=copy.deepcopy(project.settings.get('raw_sum_entries',[]));self.column_rule=copy.deepcopy(project.settings.get('raw_sum_columns',{'x':'X','ys':['Y']}));self.worker=None;self.pending_sources={};self.candidates=[];self.full_candidates=[];self.crop_bounds=None
        super().__init__(project,parent);self.setWindowTitle('原始数据加和 · 层级选择 / X 对齐 / 裁切');self.resize(1370,900)
        try:self.tree.itemChanged.disconnect(self.invalidate)
        except TypeError:pass
        self.selector.changed.connect(self.invalidate)
        left=self.mode.parent().layout();settings=project.settings.get('raw_sum_alignment',{})
        box=QW.QGroupBox('Dioptas 曲线文件夹');form=QW.QVBoxLayout(box)
        self.root_path=QW.QLineEdit(settings.get('root',r'F:\NanoMax data\MaxIV all data in whole'));form.addWidget(note('母文件夹 → 子项目 → 拟合文件夹 → curves → CSV'));form.addWidget(self.root_path)
        form.addWidget(button('选择母文件夹…',self.choose_root));self.curves_name=QW.QLineEdit(settings.get('curves_name','curves'));row=QW.QFormLayout();row.addRow('曲线子文件夹名',self.curves_name);form.addLayout(row)
        self.folder_mode=QW.QComboBox()
        for key,label in FOLDER_FILTER_MODES:self.folder_mode.addItem(label,key)
        rule=settings.get('folder_filter',{});self.folder_mode.setCurrentIndex(max(0,self.folder_mode.findData(rule.get('mode','all'))));form.addWidget(self.folder_mode)
        self.folder_pattern=QW.QLineEdit(rule.get('pattern',''));self.folder_pattern.setPlaceholderText('前缀 / 后缀 / 通配符 / 完整名称正则');self.folder_exclude=QW.QLineEdit(rule.get('exclude',''));self.folder_exclude.setPlaceholderText('排除通配符，例如 *-O');form.addWidget(self.folder_pattern);form.addWidget(self.folder_exclude)
        self.scan_button=button('扫描曲线清单（不读取全部数据）',self.scan,True);self.cancel_scan_button=button('取消扫描',self.cancel_scan);self.cancel_scan_button.setEnabled(False);form.addWidget(self.scan_button);form.addWidget(self.cancel_scan_button)
        self.columns_button=button('选示例 CSV / 设置 X、Y 列…',self.choose_columns);form.addWidget(self.columns_button);self.column_note=note('');form.addWidget(self.column_note);left.insertWidget(0,box)
        self.folder_mode.currentIndexChanged.connect(self.folder_controls);self.folder_controls();self.update_column_note()
        options=QW.QGroupBox('加和范围与 X 清理');ol=QW.QFormLayout(options);self.scope_mode=QW.QComboBox()
        for key,label in [('all','所选数据一起加和'),('sub','每个母项目 / 子项目分别加和'),('group','每个母项目分别加和'),('folder','每个拟合文件夹分别加和')]:self.scope_mode.addItem(label,key)
        self.x_range_mode=QW.QComboBox()
        for key,label in [('union','最大范围：X 并集，缺位补 0'),('intersection','公共 X 点：每条曲线都有才加'),('overlap','公共 X 区间：缺位补 0'),('range','自定 X 范围：缺位补 0')]:self.x_range_mode.addItem(label,key)
        self.xmin=spin(settings.get('xmin',0),-1e15,1e15,8);self.xmax=spin(settings.get('xmax',20),-1e15,1e15,8)
        self.grid_mode=QW.QComboBox();self.grid_mode.addItem('精确 X / 舍入后匹配，空缺补 0','exact');self.grid_mode.addItem('统一等步长网格：线性插值，范围外补 0','linear');self.grid_step=spin(settings.get('grid_step',.01),1e-10,1e10,10)
        self.round_x=QW.QCheckBox('清理 X 小数位（默认启用）');self.round_x.setChecked(settings.get('round_x',True));self.decimals=QW.QSpinBox();self.decimals.setRange(0,15);self.decimals.setValue(settings.get('decimals',4));self.decimals.setToolTip('先按此位数舍入 X，再进行对齐判断。默认4位；可选3、5等，也可直接输入0～15。')
        self.duplicate=QW.QComboBox()
        for key,label in [('error','舍入重合点：停止并提示'),('mean','舍入重合点：同一曲线内取均值'),('sum','舍入重合点：同一曲线内相加')]:self.duplicate.addItem(label,key)
        for key,widget in [('scope',self.scope_mode),('range_mode',self.x_range_mode),('grid_mode',self.grid_mode),('duplicate',self.duplicate)]:widget.setCurrentIndex(max(0,widget.findData(settings.get(key,widget.itemData(0)))))
        for label,widget in [('统计范围',self.scope_mode),('X 范围方式',self.x_range_mode),('X 下限',self.xmin),('X 上限',self.xmax),('对齐方法',self.grid_mode),('统一网格步长',self.grid_step),('',self.round_x),('保留小数位',self.decimals),('重合点处理',self.duplicate)]:ol.addRow(label,widget)
        ol.addRow(note('不同采样间隔不只是小数位差异。默认不插值；选择统一网格才会线性插值。不同 Y 列分别加和，不混加。'))
        left.insertWidget(left.indexOf(self.commit_button)-1,options)
        for widget in (self.scope_mode,self.x_range_mode,self.grid_mode,self.duplicate):widget.currentIndexChanged.connect(self.alignment_changed)
        for widget in (self.xmin,self.xmax,self.grid_step,self.decimals):widget.valueChanged.connect(self.alignment_changed)
        self.round_x.toggled.connect(self.alignment_changed);self.alignment_controls()
        right=self.plot_view.parent().layout();self.result_choice=QW.QComboBox();right.insertWidget(0,self.result_choice);self.result_choice.currentIndexChanged.connect(self.render_result)
        crop=QW.QGroupBox('计算结果再裁切');cl=QW.QGridLayout(crop);self.crop_min=spin(0,-1e15,1e15,8);self.crop_max=spin(20,-1e15,1e15,8);cl.addWidget(self.crop_min,0,0);cl.addWidget(self.crop_max,0,1);cl.addWidget(button('裁切所有结果',self.crop_results),1,0);cl.addWidget(button('恢复完整结果',self.reset_crop),1,1);right.insertWidget(1,crop)
        left.setSizeConstraint(QW.QLayout.SetMinimumSize)
        area=self.findChild(QW.QScrollArea,'rawSumControls');area.setMaximumWidth(540)
        self.findChild(QW.QSplitter).setSizes([390,980])
        self.report.setText('先选择数据或扫描 curves 清单，再确认 X/Y 列、范围和精度；计算后可继续裁切。')
    def populate(self,selected=None):
        restore_selection=selected is not None;records=[];self.entries_by_id={};self.spectra_by_id={}
        for sp in self.project.active_spectra():
            key='sp:'+sp.id;self.spectra_by_id[key]=sp;records.append(dict(record_id=key,group=self.project.group_name(sp),project='项目内曲线',folder='原始曲线',source=sp.name,peak='Y'))
        for entry in self.external_entries:
            self.entries_by_id[entry['id']]=entry;records.append(dict(entry,record_id=entry['id'],peak='CSV 数据列'))
        old=self.selector if hasattr(self,'selector') else self.tree;layout=old.parent().layout();self.selector=RecordSelection(records,self,record_label='曲线 / CSV',operation_label='加和');layout.replaceWidget(old,self.selector);old.hide();old.deleteLater();self.tree=self.selector.tree;self.nodes=self.selector.leaves
        if selected is None:selected=[key for key,sp in self.spectra_by_id.items() if 'raw_sum' not in sp.metadata]+list(self.entries_by_id)
        selected=[value if value.startswith(('sp:','csv:')) else 'sp:'+value for value in selected];self.selector.set_checked(selected)
        if restore_selection and self.project.settings.get('raw_sum_selection'):self.selector.restore(self.project.settings['raw_sum_selection'])
        self.selector.changed.connect(self.invalidate)
    def check_all(self,checked):self.selector.set_checked(self.selector.visible_ids if checked else [])
    def invalidate(self,*args):
        super().invalidate(*args);self.candidates=[];self.full_candidates=[];self.crop_bounds=None
        if hasattr(self,'result_choice'):self.result_choice.blockSignals(True);self.result_choice.clear();self.result_choice.blockSignals(False)
    def selected_inputs(self):return [(sp,sp.steps[0] if self.mode.currentData()=='original' else sp.data) for key,sp in self.spectra_by_id.items() if key in self.selector.selected_ids()]
    def folder_controls(self,*args):self.folder_pattern.setEnabled(self.folder_mode.currentData() in ('prefix','suffix','glob','regex'))
    def folder_rule(self):return normalize_folder_filter(dict(mode=self.folder_mode.currentData(),pattern=self.folder_pattern.text(),exclude=self.folder_exclude.text()))
    def choose_root(self):
        path=QW.QFileDialog.getExistingDirectory(self,'选择曲线数据母文件夹',self.root_path.text())
        if path:self.root_path.setText(path)
    def scan(self):
        if self.worker and self.worker.isRunning():return
        self.worker=CurveScanWorker(self.root_path.text(),self.folder_rule(),self.curves_name.text().strip());self.scan_button.setEnabled(False);self.cancel_scan_button.setEnabled(True)
        self.worker.progress.connect(lambda i,n,name:self.report.setText(f'扫描 {i}/{n}：{name}'));self.worker.done.connect(self.scanned);self.worker.start()
    def cancel_scan(self):
        if self.worker:self.worker.requestInterruption()
    def scanned(self,entries,error):
        self.scan_button.setEnabled(True);self.cancel_scan_button.setEnabled(False)
        if error:self.report.setText(error);return
        root=str(Path(self.root_path.text()).absolute()).casefold();self.external_entries=[e for e in self.external_entries if str(Path(e['root']).absolute()).casefold()!=root]+entries
        self.populate();self.invalidate();self.save_options();self.report.setText(f'找到 {len(entries)} 个 curves CSV。清单尚未读入全部数值；勾选后计算，保存结果时将参与数据内嵌到项目。')
        if entries:
            try:
                frame=read_curve_frame(Path(entries[0]['path']).read_bytes())
                if self.column_rule['x'] not in frame or any(y not in frame for y in self.column_rule['ys']):self.column_rule={'x':'X' if 'X' in frame else str(frame.columns[0]),'ys':['Y' if 'Y' in frame else str(frame.columns[1])]}
                self.update_column_note()
            except Exception as error:self.report.setText('清单已扫描；示例读取失败：'+str(error))
    def update_column_note(self):self.column_note.setText('当前列：X='+str(self.column_rule['x'])+'；Y='+', '.join(self.column_rule['ys']))
    def choose_columns(self,path=None):
        if path is None:
            path,_=QW.QFileDialog.getOpenFileName(self,'选择代表性 CSV',self.root_path.text(),'CSV (*.csv)')
        if not path:return
        frame=read_curve_frame(Path(path).read_bytes());dialog=CurveColumnsDialog(frame,self.column_rule,self)
        if dialog.exec_()==QW.QDialog.Accepted:self.column_rule=dialog.selection();self.project.settings['raw_sum_columns']=copy.deepcopy(self.column_rule);self.update_column_note();self.invalidate()
    def alignment_controls(self):
        manual=self.x_range_mode.currentData()=='range';self.xmin.setEnabled(manual);self.xmax.setEnabled(manual);self.grid_step.setEnabled(self.grid_mode.currentData()=='linear');self.decimals.setEnabled(self.round_x.isChecked());self.duplicate.setEnabled(self.round_x.isChecked())
    def alignment_changed(self,*args):self.alignment_controls();self.invalidate()
    def save_options(self):
        self.changed=True
        self.project.settings['raw_sum_selection']=self.selector.options()
        self.project.settings['raw_sum_entries']=copy.deepcopy(self.external_entries);self.project.settings['raw_sum_columns']=copy.deepcopy(self.column_rule)
        self.project.settings['raw_sum_alignment']=dict(root=self.root_path.text(),curves_name=self.curves_name.text(),folder_filter=self.folder_rule(),scope=self.scope_mode.currentData(),range_mode=self.x_range_mode.currentData(),grid_mode=self.grid_mode.currentData(),grid_step=self.grid_step.value(),round_x=self.round_x.isChecked(),decimals=self.decimals.value(),duplicate=self.duplicate.currentData(),xmin=self.xmin.value(),xmax=self.xmax.value())
        self.project.settings['raw_sum_options']=dict(selected=list(self.selector.checked_ids()),mode=self.mode.currentData(),name=self.result_name.text(),group=self.group_name.text())
    def compute(self):
        self.selector.change_timer.stop();items=[];self.pending_sources={};selected=self.selector.selected_ids()
        for sp,step in self.selected_inputs():items.append(dict(x=step.x,y=step.y,name=sp.name,group=self.project.group_name(sp),project='项目内曲线',folder='原始曲线',field='Y',origin=dict(spectrum_id=sp.id,step_id=step.id)))
        for key,entry in self.entries_by_id.items():
            if key not in selected:continue
            source_key=entry.get('source_key');data=self.project.sources[source_key] if source_key in self.project.sources else Path(entry['path']).read_bytes();digest=hashlib.sha256(data).hexdigest();source_key='raw_curve_'+digest+'.csv';self.pending_sources[source_key]=data;frame=read_curve_frame(data)
            for y_column in self.column_rule['ys']:
                try:x,y,skipped=curve_xy(frame,self.column_rule['x'],y_column)
                except ValueError as error:raise ValueError(entry['path']+'：'+str(error)) from error
                items.append(dict(x=x,y=y,name=entry['folder']+'/'+entry['source']+' / '+y_column,group=entry['group'],project=entry['project'],folder=entry['folder'],field=y_column,origin=dict(source_key=source_key,sha256=digest,path=entry['path'],entry_id=key,x_column=self.column_rule['x'],y_column=y_column,skipped_blank_pairs=skipped)))
        scope=self.scope_mode.currentData();buckets={}
        for item in items:
            key=(item['field'],) if scope=='all' else (item['group'],item['field']) if scope=='group' else (item['group'],item['project'],item['field']) if scope=='sub' else (item['group'],item['project'],item['folder'],item['field'])
            buckets.setdefault(key,[]).append(item)
        if not buckets:raise ValueError('请在树中勾选需要加和的数据。')
        results=[]
        for key,values in buckets.items():
            try:result=align_and_sum([(r['x'],r['y']) for r in values],mode=self.x_range_mode.currentData(),bounds=(self.xmin.value(),self.xmax.value()) if self.x_range_mode.currentData()=='range' else None,decimals=self.decimals.value() if self.round_x.isChecked() else None,duplicate=self.duplicate.currentData(),grid_mode=self.grid_mode.currentData(),grid_step=self.grid_step.value() if self.grid_mode.currentData()=='linear' else None,allow_single=True)
            except ValueError as error:raise ValueError(' / '.join(key)+'：'+str(error)) from error
            result.update(label=' / '.join(key),inputs=values);results.append(result)
        self.candidates=results;self.full_candidates=copy.deepcopy(results);self.crop_bounds=None;self.candidate=results[0];self.inputs=[r['origin'] for result in results for r in result['inputs']]
        self.result_choice.blockSignals(True);self.result_choice.clear()
        for result in results:self.result_choice.addItem(result['label'])
        self.result_choice.blockSignals(False);self.render_result();self.commit_button.setEnabled(True);self.save_options()
        self.crop_min.setValue(min(r['x'][0] for r in results));self.crop_max.setValue(max(r['x'][-1] for r in results));return self.candidate
    def render_result(self,*args):
        if not self.candidates:return
        result=self.candidates[max(0,self.result_choice.currentIndex())];self.candidate=result;self.frame=pd.DataFrame({'X':result['x'],**{str(i+1)+'_'+item['name']:result['aligned'][i] for i,item in enumerate(result['inputs'])},'加和Y':result['y']})
        self.preview.setColumnCount(len(self.frame.columns));self.preview.setHorizontalHeaderLabels(self.frame.columns.tolist());fill_table(self.preview,self.frame.head(500).values.tolist());self.plot.toolbar.update();ax=self.plot.ax;ax.clear();ax.set_axis_on()
        for i,item in enumerate(result['inputs']):ax.plot(result['x'],result['aligned'][i],color=self.project.style['colors'][i%len(self.project.style['colors'])],alpha=.55,lw=.8,label=item['name'])
        ax.plot(result['x'],result['y'],color='#20252B',lw=1.5,label='加和结果');ax.set(xlabel='X',ylabel='Y / 加和 Y');ax.legend(fontsize=7);ax.tick_params(direction='in',top=True,right=True);self.plot.canvas.draw_idle()
        self.report.setText(f'共 {len(self.candidates)} 组结果；当前 {len(result["inputs"])} 条曲线、{len(result["x"])} 个 X，缺位补0共 {int((~result["present"]).sum())} 格。表格预览前500行，导出和保存为全量。')
    def crop_results(self):
        if not self.full_candidates:raise ValueError('请先计算。')
        low,high=self.crop_min.value(),self.crop_max.value()
        if low>=high:raise ValueError('裁切下限必须小于上限。')
        results=copy.deepcopy(self.full_candidates)
        for result in results:
            mask=(result['x']>=low)&(result['x']<=high)
            if mask.sum()<3:raise ValueError(result['label']+'：裁切后不足三个点。')
            for field in ('x','y'):result[field]=result[field][mask]
            for field in ('aligned','present'):result[field]=result[field][:,mask]
        self.candidates=results;self.crop_bounds=(low,high);self.render_result();self.commit_button.setEnabled(True)
    def reset_crop(self):
        if self.full_candidates:self.candidates=copy.deepcopy(self.full_candidates);self.crop_bounds=None;self.render_result();self.commit_button.setEnabled(True)
    def commit_result(self):
        if self.candidate is None:raise ValueError('请先计算并检查结果。')
        for result in self.candidates:
            for item in result['inputs']:
                origin=item['origin']
                if origin.get('spectrum_id'):
                    sp=self.project.spectrum(origin['spectrum_id']);step=sp.steps[0] if self.mode.currentData()=='original' else sp.data
                    if step.id!=origin['step_id']:self.invalidate();raise ValueError('输入步骤已变化，请重新计算。')
        base=self.result_name.text().strip();group_name=self.group_name.text().strip()
        if not base or not group_name:raise ValueError('请填写曲线名和结果组名。')
        output=[];tables=[]
        for full,current in zip(self.full_candidates,self.candidates):
            name=base if len(self.candidates)==1 else base+' / '+full['label']
            if any(sp.name==name and self.project.group_name(sp)==group_name for sp in self.project.active_spectra()):raise ValueError('结果组中已有同名曲线，请修改名称。')
            params={key:copy.deepcopy(full[key]) for key in ('alignment','range_mode','bounds','decimals','duplicate','grid_step','cleaning')};params.update(fill_value=0,source_mode=self.mode.currentData(),inputs=[dict(item['origin'],name=item['name'],group=item['group'],project=item['project'],folder=item['folder'],field=item['field']) for item in full['inputs']],created=now())
            result=Spectrum.create(name,full['x'],full['y'],dict(raw_sum=params));result.data.label='原始数据加和';result.data.params=copy.deepcopy(params)
            if self.crop_bounds:result.add(current['x'],current['y'],'加和结果 X 范围裁切',dict(bounds=self.crop_bounds))
            output.append(result);frame=pd.DataFrame({'X':full['x'],**{str(i+1)+'_'+r['name']:full['aligned'][i] for i,r in enumerate(full['inputs'])},'加和Y':full['y']});tables.append(table_record(name+' / 对齐贡献表',frame,dict(kind='raw_sum',result_spectrum_id=result.id,parameters=params)))
        group=next((g for g in self.project.groups if not g.get('archived') and g['name']==group_name),None) or self.project.add_group(group_name)
        for result in output:result.metadata['group_id']=group['id'];self.project.spectra.append(result)
        self.project.tables.extend(tables);self.project.sources.update(self.pending_sources)
        for entry in self.external_entries:
            origin=next((item for item in self.inputs if item.get('entry_id')==entry['id']),None)
            if origin:entry['source_key']=origin['source_key']
        self.save_options();self.project.record('原始数据加和与可选裁切',result_ids=[r.id for r in output],crop=self.crop_bounds,parameters=[r.metadata['raw_sum'] for r in output]);self.changed=True;self.commit_button.setEnabled(False);self.committed.emit(output[0] if len(output)==1 else output)
        self.report.setText(f'已添加 {len(output)} 条结果曲线，保存原始来源、对齐贡献表和完整加和 / 裁切步骤。通用曲线可从项目数据直接选择。');return output[0] if len(output)==1 else output
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():self.cancel_scan();self.report.setText('正在取消扫描，请稍后关闭。');event.ignore();return
        super().closeEvent(event)
    def done(self,result):
        if self.worker and self.worker.isRunning():self.cancel_scan();self.report.setText('正在取消扫描，请稍后关闭。');return
        if hasattr(self,'scope_mode'):
            try:self.save_options()
            except ValueError:pass
        super().done(result)
