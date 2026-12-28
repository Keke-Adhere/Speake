from __future__ import annotations
import copy
import json
from datetime import datetime
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC, QtWidgets as QW
from .core import (quality,stitch,normalize,smooth,baseline_als,candidates,suggest_peak,fit_peaks,uid,now)
from .dataio import numbers,export_project
from .widgets import PeakEditor,BatchWorker,AnalysisDialog,PlotWidget,button,note,fill_table

class OperationsMixin:
    def change_view_mode(self,index):
        self.only_current.setChecked(index==1)
        self.drag_state=None
        if hasattr(self,'status_text'):
            self.update_fit_selection();self.view_changed()

    def spectrum_editable(self,sp):
        if self.only_current.isChecked():
            current=self.current(False);return bool(current and current.id==sp.id)
        return sp.id in self.checked_ids()

    def ensure_spectrum_editable(self,sp):
        if not self.spectrum_editable(sp):raise ValueError('此谱未选中，已锁定。请在堆叠列表勾选，或切换单谱模式后操作当前图。')

    def fit_targets(self,current_only=False):
        spectra=[self.current()] if current_only or self.only_current.isChecked() else self.targets()
        return [sp for sp in spectra if self.spectrum_editable(sp)]

    def peak_selected(self,peak):
        tid=peak.get('track_id')
        if not tid:return self.fit_unassigned
        track=next((t for t in self.project.tracks if t['id']==tid),None)
        return (self.fit_track_ids is None or tid in self.fit_track_ids) and not (track and track.get('locked'))

    def update_fit_selection(self):
        if not hasattr(self,'fit_selection_note'):return
        count=len(self.fit_targets()) if self.current(False) else 0
        names='全部未锁定轨迹' if self.fit_track_ids is None else f'{len(self.fit_track_ids)} 条已选轨迹'
        self.fit_selection_note.setText(('单谱：当前图' if self.only_current.isChecked() else '堆叠：作用范围 ∩ 勾选谱')+f'，{count} 条谱\n{names}'+(' + 未关联峰' if self.fit_unassigned else '')+'；其余峰固定。')

    def select_fit_items(self):
        from .fit_selection import FitSelectionDialog
        dialog=FitSelectionDialog(self)
        if dialog.exec_()!=QW.QDialog.Accepted:return
        spectra,self.fit_track_ids,self.fit_unassigned=dialog.values()
        self.refresh_tree(checked=spectra);self.scope.setCurrentIndex(1);self.update_fit_selection()
        self.mark_dirty('选择拟合谱与峰轨迹',spectra=spectra,tracks=self.fit_track_ids,unassigned=self.fit_unassigned);self.draw()

    def fit_current_next(self):
        if not self.only_current.isChecked():raise ValueError('请先切换“单谱模式”，再使用拟合当前并下一张。')
        self.run_fit(current_only=True,advance=True)

    def require_targets(self):
        targets=self.targets()
        if not targets:raise ValueError('当前作用范围为空，请选择谱或勾选数据。')
        return targets

    def inspect_quality(self):
        for sp in self.require_targets():
            q=quality(sp.data.x,sp.data.y)
            self.log_message(f'{self.project.group_name(sp)} / {sp.name}：{q["points"]} 点；强度 {q["ymin"]:.5g}～{q["ymax"]:.5g}；负值 {q["negative"]}；噪声估计 {q["noise"]:.4g}；候选跳变 X：'+', '.join(f'{v:g}' for v in q['jump_x'][:30]))
        self.log_message('跳变仅是检查线索，真实尖峰也可能触发。请结合原始谱判断。');self.results.setCurrentWidget(self.log)

    def start_jobs(self,jobs,function,callback):
        if self.busy:raise ValueError('已有批处理正在执行。')
        self.busy=True;self.splitter.setEnabled(False);self.mainbar.setEnabled(False);self.cancel_button.setEnabled(True);self.progress.setValue(0)
        self.worker=BatchWorker(jobs,function);self.worker.progress.connect(lambda v,label:self.progress.setValue(v))
        def finished(results,errors,cancelled):
            try:callback(results,errors,cancelled)
            except Exception as e:self.error(e)
            finally:
                self.busy=False;self.splitter.setEnabled(True);self.mainbar.setEnabled(True);self.cancel_button.setEnabled(False)
        self.worker.completed.connect(finished);self.worker.start()

    def cancel_worker(self):
        if self.worker:self.worker.requestInterruption();self.status_text.setText('将在当前谱计算完成后停止。')

    def prepare_preview(self,function,label):
        jobs=[(s.id,s.data.id,s.data.x.copy(),s.data.y.copy()) for s in self.require_targets()]
        def completed(results,errors,cancelled):
            if errors or cancelled:
                self.preview={};self.log_message('预览未应用：'+('已取消。' if cancelled else '\n'.join(self.project.spectrum(sid).name+'：'+e for sid,e in errors)))
                self.results.setCurrentWidget(self.log);self.draw();return
            self.preview={sid:result for sid,result in results}
            self.log_message(f'{label}：已生成 {len(results)} 条预览。橙色为结果，请点击“应用预览”保存步骤。')
            self.draw(preserve=True)
        self.start_jobs(jobs,function,completed)

    def preview_stitch(self):
        breaks=numbers(self.breaks.text());edge=self.edge_points.value();outer='sample' if self.outer.currentIndex() else 'unchanged'
        def compute(job):
            sid,step,x,y=job;out,params=stitch(x,y,breaks,edge,outer)
            return dict(x=x,y=out,label='拼谱强度矫正',params=params,parent=step)
        self.prepare_preview(compute,'拼谱矫正')

    def preview_noise(self):
        masks={k:v.copy() for k,v in self.noise_masks.items()}
        if not any(m.any() for m in masks.values()):raise ValueError('请先用套索圈选噪点。')
        def compute(job):
            sid,step,x,y=job;mask=masks.get(sid,np.zeros(len(x),bool))
            if len(mask)!=len(x):raise ValueError('数据已改变，请重新圈选。')
            if len(x)-mask.sum()<3:raise ValueError('删除后至少需要 3 个数据点。')
            return dict(x=x[~mask],y=y[~mask],label='手动圈选去噪点',params=dict(removed_indices=np.flatnonzero(mask).tolist(),removed_x=x[mask].tolist(),removed_y=y[mask].tolist()),parent=step)
        self.prepare_preview(compute,'删除噪点')

    def preview_clean(self):
        kind=self.clean_kind.currentIndex();label=self.clean_kind.currentText();window=self.window.value();lam=self.lam.value();asym=self.asym.value();n=self.resample_n.value()
        def compute(job):
            sid,step,x,y=job;params={}
            if kind<3:out=normalize(x,y,['max','minmax','area'][kind]);params['mode']=['max','minmax','area'][kind]
            elif kind==3:out=smooth(x,y,window);params.update(window=window,order=2)
            elif kind==4:
                if not np.allclose(np.diff(x),np.median(np.diff(x)),rtol=.02,atol=1e-12):raise ValueError('ALS 以等间距采样为基础，请先重采样。')
                base=baseline_als(y,lam,asym);out=y-base;params.update(lam=lam,asymmetry=asym,baseline=base.tolist())
            else:
                xx=np.linspace(x[0],x[-1],n);out=np.interp(xx,x,y);x=xx;params.update(count=n,method='linear')
            return dict(x=x,y=out,label=label,params=params,parent=step)
        self.prepare_preview(compute,label)

    def apply_preview(self):
        if not self.preview:raise ValueError('请先生成处理预览。')
        for sid,result in self.preview.items():
            if self.project.spectrum(sid).data.id!=result['parent']:raise ValueError('数据版本已改变，请重新预览。')
        ids=[]
        for sid,r in self.preview.items():
            sp=self.project.spectrum(sid)
            if r['label']=='手动圈选去噪点' and not r['params']['removed_indices']:continue
            sp.add(r['x'],r['y'],r['label'],r['params']);ids.append(sid)
        self.mark_dirty('应用批量清洗',spectra=ids,operations=[dict(spectrum=sid,label=r['label'],params=r['params']) for sid,r in self.preview.items()])
        self.preview={};self.noise_masks={};self.set_mode('browse');self.refresh_tree();self.draw()
        self.log_message(f'已写入 {len(ids)} 条新步骤；旧拟合和轨迹保留，并标记需要复核。')

    def discard_preview(self):
        self.preview={};self.noise_masks={};self.set_mode('browse');self.draw()
    def undo(self):
        sp=self.current();sp.undo();self.preview={};self.noise_masks={};self.mark_dirty('撤销',spectrum=sp.id,step=sp.data.id);self.refresh_tree();self.draw()
    def redo(self):
        sp=self.current();sp.redo();self.preview={};self.noise_masks={};self.mark_dirty('重做',spectrum=sp.id,step=sp.data.id);self.refresh_tree();self.draw()
    def restore_step(self,row,col=0):
        try:
            sp=self.current();step=sp.steps[row];sp.add(step.x,step.y,'恢复历史步骤',dict(restored_from=step.id));self.mark_dirty('恢复历史步骤',spectrum=sp.id,restored=step.id)
            self.preview={};self.noise_masks={};self.refresh_tree();self.draw()
        except Exception as e:self.error(e)

    def get_range(self):
        values=numbers(self.fit_range.text())
        if not values:return None,None
        if len(values)!=2 or values[0]>=values[1]:raise ValueError('拟合范围格式为 xmin, xmax，且 xmin < xmax。')
        return values
    def initial_peaks(self,sp=None):
        sp=sp or self.current(False)
        return sp.metadata.get('initial_peaks',[]) if sp else []
    def store_peaks(self,sp,peaks):
        self.ensure_spectrum_editable(sp)
        protected={p['id']:p for p in self.initial_peaks(sp) if not self.peak_selected(p)}
        supplied={p['id']:p for p in peaks}
        if any(supplied.get(key)!=value for key,value in protected.items()):raise ValueError('未选中或已锁定的轨迹峰不能修改或删除，请先调整拟合选择 / 释放轨迹。')
        if any(not self.peak_selected(p) and p.get('id') not in protected for p in peaks):raise ValueError('此类峰未选中，请先调整拟合轨迹选择。')
        sp.metadata['initial_peaks']=copy.deepcopy(peaks);sp.metadata['initial_step']=sp.data.id
        sp.metadata.pop('track_seed_empty',None)
        self.mark_dirty('设置拟合初值',spectrum=sp.id,peaks=peaks)
        self.update_peak_summary();self.draw(preserve=True)
    def make_peak(self,sp,center,height=None,width=None,track_id=None):
        x,y=sp.data.x,sp.data.y;span=np.ptp(x);dx=np.median(np.diff(x));base=float(np.percentile(y,10))
        center=float(np.clip(center,x[0],x[-1]))
        return dict(id=uid(),track_id=track_id,center=center,height=float(max(np.interp(center,x,y)-base,np.ptp(y)*.05) if height is None else height),
                    width=float(max(dx,span/35) if width is None else max(dx*.1,width)),min=float(x[0]),max=float(x[-1]),wmin=float(dx*.1),wmax=float(span),eta=.5,
                    lock_center=False,lock_width=False,lock_height=False)
    def auto_peaks(self):
        sp=self.current();self.ensure_spectrum_editable(sp);a,b=self.get_range();found=candidates(sp.data.x,sp.data.y,self.prominence.value(),a,b)
        found=sorted(sorted(found,key=lambda p:p['prominence'],reverse=True)[:self.max_peaks.value()],key=lambda p:p['x'])
        if not found:raise ValueError('未找到满足阈值的峰，请降低阈值或手动添峰。')
        if not self.fit_unassigned:raise ValueError('请先勾选“未关联轨迹的手动 / 自动初始峰”。')
        peaks=[copy.deepcopy(p) for p in self.initial_peaks(sp) if not self.peak_selected(p)]+[self.make_peak(sp,p['x'],width=p['width']) for p in found];self.store_peaks(sp,peaks);self.set_mode('peak')
    def edit_peaks(self):
        sp=self.current();self.ensure_spectrum_editable(sp);peaks=self.initial_peaks(sp)
        if not peaks:raise ValueError('请先自动寻峰或点击添加峰。')
        dialog=PeakEditor(peaks,self)
        if dialog.exec_()==QW.QDialog.Accepted:
            # Preserve identities even when rows are removed.
            values=dialog.values()
            for row in values:
                if not row.get('id'):row['id']=uid()
            self.store_peaks(sp,values)
    def clear_peaks(self):self.store_peaks(self.current(),[copy.deepcopy(p) for p in self.initial_peaks() if not self.peak_selected(p)])
    def update_peak_summary(self):
        if not hasattr(self,'peak_summary'):return
        p=self.initial_peaks();self.peak_summary.setText(f'当前谱：{len(p)} 个初始峰\n'+', '.join(f'{r["center"]:.5g}' for r in p))
    def copy_peaks(self):
        source=self.current();peaks=[p for p in self.initial_peaks(source) if self.peak_selected(p)]
        if not peaks:raise ValueError('当前谱没有初值。')
        targets=self.fit_targets()
        if not targets:raise ValueError('没有可编辑的拟合谱。请勾选谱，或切换单谱模式。')
        for sp in targets:
            if any(p['center']<sp.data.x[0] or p['center']>sp.data.x[-1] for p in peaks):raise ValueError(f'{sp.name} 不覆盖所有初始峰位。')
        for sp in targets:
            retained=[copy.deepcopy(p) for p in self.initial_peaks(sp) if not self.peak_selected(p)]
            sp.metadata['initial_peaks']=retained+copy.deepcopy(peaks);sp.metadata['initial_step']=sp.data.id;sp.metadata.pop('track_seed_empty',None)
        self.mark_dirty('复制统一初值',source=source.id,targets=[s.id for s in targets]);self.draw()
    def peaks_from_tracks(self):
        targets=self.fit_targets();count=0;missing=0;updates=[]
        for sp in targets:
            selected_ids={tr['id'] for tr in self.project.tracks if not tr.get('locked') and (self.fit_track_ids is None or tr['id'] in self.fit_track_ids)}
            peaks=[copy.deepcopy(p) for p in self.initial_peaks(sp) if p.get('track_id') not in selected_ids]
            for tr in self.project.tracks:
                if tr['id'] not in selected_ids:continue
                p=tr['points'].get(sp.id)
                if p and p.get('x') is not None and p.get('step_id')==sp.data.id:
                    peaks.append(self.make_peak(sp,p['x'],width=p.get('width'),track_id=tr['id']))
                elif p and p.get('status') in ('确认缺失','已结束') and p.get('step_id')==sp.data.id:missing+=1
            empty=bool(not peaks and any(tr['points'].get(sp.id,{}).get('status') in ('确认缺失','已结束') and tr['points'].get(sp.id,{}).get('step_id')==sp.data.id for tr in self.project.tracks if tr['id'] in selected_ids))
            updates.append((sp,peaks,empty))
            if peaks:count+=1
        if not count:raise ValueError('范围内没有有效轨迹点，请先追踪峰位。')
        for sp,peaks,empty in updates:sp.metadata.update(initial_peaks=peaks,initial_step=sp.data.id,track_seed_empty=empty)
        self.mark_dirty('按轨迹生成各谱初值',count=count,missing=missing);self.update_peak_summary();self.set_mode('peak');self.draw()
    def run_fit(self,current_only=False,advance=False):
        targets=self.fit_targets(current_only);a,b=self.get_range()
        if not targets:raise ValueError('没有选中的拟合谱。请勾选谱或切换单谱模式。')
        from .baseline import prepare_subtraction,apply_subtraction
        from .fit_workflow import carry_initials
        subtract=self.subtract_baseline.isChecked()
        model=self.model.currentText();background=-1 if subtract else self.background.currentIndex()-1;locks={k:w.isChecked() for k,w in [('center',self.lock_center),('width',self.lock_width),('height',self.lock_height)]}
        jobs=[];originals={};skipped=[];sequence=self.fit_sequence.currentIndex()==1
        for sp in targets:
            peaks=copy.deepcopy(self.initial_peaks(sp))
            if not peaks and sp.metadata.get('track_seed_empty'):
                skipped.append(sp.name+'（轨迹已确认缺失）');continue
            if not peaks:raise ValueError(f'{sp.name} 尚无拟合初值。请自动寻峰、复制初值或从轨迹生成。')
            selected=[self.peak_selected(p) for p in peaks]
            if not any(selected):skipped.append(sp.name+'（没有选中的可拟合峰）');continue
            originals[sp.id]=copy.deepcopy(peaks)
            for p,active in zip(peaks,selected):
                if not active:
                    for key in ('center','width','height','eta'):p['lock_'+key]=True
                for key,locked in locks.items():
                    if locked:p['lock_'+key]=True
            prepared=prepare_subtraction(sp) if subtract else None
            xx,yy=(prepared['x'],prepared['y']) if prepared else (sp.data.x.copy(),sp.data.y.copy())
            jobs.append((sp.id,sp.data.id,xx,yy,peaks,prepared,sp.metadata.get('group_id'),selected))
        if not jobs:raise ValueError('没有可拟合的峰：请检查轨迹选择、锁定和缺失状态。')
        carry=dict(group=None,rows=[],fit_id=None)
        def compute(job):
            sid,step,x,y,peaks,prepared,group,selected=job
            if group!=carry['group']:carry.update(group=group,rows=[],fit_id=None)
            previous_id=carry['fit_id'] if sequence else None
            if sequence and carry['rows']:peaks=carry_initials(peaks,carry['rows'])
            result=fit_peaks(x,y,peaks,model,background,a,b);result.update(spectrum_id=sid,step_id=step)
            result['selection']=dict(active_peaks=selected,sequential=sequence,previous_fit_id=previous_id)
            next_rows=copy.deepcopy(peaks)
            for row,value in zip(next_rows,result['peaks']):
                row.update(center=value['center'],height=value['height'],width=value['fwhm'])
                if value['eta'] is not None:row['eta']=value['eta']
            carry.update(rows=next_rows,fit_id=result['id'])
            if prepared:
                base=np.interp(result['x'],prepared['x'],prepared['baseline'])
                result['manual_baseline']=base.tolist();result['input_before_subtraction']=(np.array(result['y'])+base).tolist()
                result['total_fit_on_input']=(np.array(result['fitted'])+base).tolist()
                result['baseline_config']=copy.deepcopy(prepared['config'])
                result['_baseline_transaction']=prepared
            return result
        def completed(results,errors,cancelled):
            for sid,result in results:
                sp=self.project.spectrum(sid);prepared=result.pop('_baseline_transaction',None)
                if sp.data.id!=result['step_id']:
                    errors.append((sid,'数据版本已改变，本次结果未写入。'));continue
                if prepared:result['step_id']=apply_subtraction(sp,prepared)
                self.project.fits.append(result)
                rows=copy.deepcopy(originals[sid])
                for row,p,active in zip(rows,result['peaks'],result['selection']['active_peaks']):
                    if not active:continue
                    row.update(center=p['center'],height=p['height'],width=p['fwhm'])
                    if p['eta'] is not None:row['eta']=p['eta']
                    tid=row.get('track_id')
                    if tid:
                        tr=next((t for t in self.project.tracks if t['id']==tid),None)
                        if tr and not tr.get('locked',False):
                            tr['points'][sid]=dict(x=p['center'],y=float(np.interp(p['center'],result['x'],result['fitted'])),width=p['fwhm'],status='拟合待审核',step_id=sp.data.id,fit_id=result['id'])
                sp.metadata['initial_peaks']=rows;sp.metadata['initial_step']=sp.data.id
                for warning in result['warnings']:self.log_message(sp.name+'：'+warning)
            self.mark_dirty('批量拟合',success=[r['id'] for _,r in results],errors=errors,cancelled=cancelled)
            self.refresh_tree();self.refresh_results();self.results.setCurrentIndex(0);self.draw()
            self.log_message(f'拟合完成 {len(results)} 条，失败 {len(errors)} 条'+('（已取消后续）' if cancelled else ''))
            for sid,error in errors:self.log_message(self.project.spectrum(sid).name+'：'+error)
            for message in skipped:self.log_message('跳过：'+message)
            if advance and results and not errors and not cancelled:
                current=self.project.spectrum(results[-1][0]);members=[s for s in self.project.active_spectra() if s.metadata.get('group_id')==current.metadata.get('group_id')];index=members.index(current)
                if index+1<len(members):self.select_spectrum(members[index+1].id)
                else:self.log_message('已到当前组最后一张，停止前进。')
        self.start_jobs(jobs,compute,completed)

    def current_track(self):
        tid=self.track_combo.currentData()
        return next((t for t in self.project.tracks if t['id']==tid),None)
    def refresh_tracks(self,select=None):
        old=select or self.track_combo.currentData();self.track_combo.blockSignals(True);self.track_combo.clear()
        for tr in self.project.tracks:self.track_combo.addItem(tr['name'],tr['id'])
        idx=self.track_combo.findData(old)
        if idx>=0:self.track_combo.setCurrentIndex(idx)
        self.track_combo.blockSignals(False);self.track_changed()
    def new_track(self):
        targets=self.require_targets()
        if len(targets)<2:raise ValueError('请将作用范围设为当前组或勾选的谱，并至少包含两条谱。')
        name,ok=QW.QInputDialog.getText(self,'新建峰轨迹','名称',text=f'峰轨迹 {len(self.project.tracks)+1}')
        if ok and name.strip():
            tr=dict(id=uid(),name=name.strip(),order=[s.id for s in targets],points={},visible=True,connect=False,symbol=['^','o','s','D','v','P','X','*'][len(self.project.tracks)%8],created=now())
            self.project.tracks.append(tr);self.mark_dirty('新建峰轨迹',track=tr);self.refresh_tracks(tr['id']);self.select_spectrum(targets[0].id);self.set_mode('track')
    def track_changed(self,*args):
        if not hasattr(self,'track_visible'):return
        tr=self.current_track()
        for w in (self.track_visible,self.connect_tracks,self.track_symbol,self.track_locked,self.track_gray,self.guide_visible):w.blockSignals(True)
        if tr:
            self.track_visible.setChecked(tr.get('visible',True));self.connect_tracks.setChecked(tr.get('connect',False));self.track_symbol.setCurrentText(tr.get('symbol','^'))
            self.track_locked.setChecked(tr.get('locked',False));self.track_gray.setChecked(tr.get('gray',False));self.guide_visible.setChecked(tr.get('show_guides',False))
        for w in (self.track_visible,self.connect_tracks,self.track_symbol,self.track_locked,self.track_gray,self.guide_visible):w.blockSignals(False)
        if hasattr(self,'history'):self.refresh_results();self.draw(preserve=True)
    def track_options_changed(self,*args):
        tr=self.current_track()
        if tr:
            tr.update(visible=self.track_visible.isChecked(),connect=self.connect_tracks.isChecked(),symbol=self.track_symbol.currentText(),locked=self.track_locked.isChecked(),gray=self.track_gray.isChecked(),show_guides=self.guide_visible.isChecked())
            self.mark_dirty('设置轨迹状态',track_id=tr['id'],visible=tr['visible'],connect=tr['connect'],symbol=tr['symbol'],locked=tr['locked'],gray=tr['gray'],show_guides=tr['show_guides']);self.draw(preserve=True)
    def editable_track(self):
        tr=self.current_track()
        if not tr:raise ValueError('请先新建或选择峰轨迹。')
        if tr.get('locked'):raise ValueError('此轨迹已锁定。请先取消“锁定轨迹”再修改。')
        return tr
    def manual_track(self,sp,x):
        tr=self.editable_track()
        self.ensure_spectrum_editable(sp)
        if not tr:raise ValueError('请先新建峰轨迹。')
        if sp.id not in tr['order']:raise ValueError('该谱不在此轨迹范围内，请切换轨迹或新建跨组轨迹。')
        if self.snap.isChecked():
            peaks=candidates(sp.data.x,sp.data.y,self.prominence.value(),x-self.radius.value(),x+self.radius.value())
            entry=min(peaks,key=lambda p:abs(p['x']-x)) if peaks else None
        else:entry=None
        if entry is None:
            i=int(np.argmin(abs(sp.data.x-x)))
            if not np.isfinite(sp.data.y[i]):raise ValueError('该点 Y 已置空，请选择未屏蔽的有效点。')
            entry=dict(x=float(sp.data.x[i]),y=float(sp.data.y[i]))
        tr['points'][sp.id]=dict(**entry,status='人工确认',step_id=sp.data.id,confidence=None)
        self.mark_dirty('人工设定峰位',track=tr['id'],spectrum=sp.id,point=tr['points'][sp.id])
        self.refresh_results();self.results.setCurrentIndex(1);self.draw(preserve=True)
    def predict_track(self):
        tr=self.editable_track();sp=self.current()
        if not tr or sp.id not in tr['order']:raise ValueError('请先新建轨迹并选择其中一条谱。')
        order=tr['order'];start=order.index(sp.id);previous=[]
        active={s.id for s in self.project.active_spectra()}
        for i,sid in enumerate(order):
            if sid not in active:continue
            s=self.project.spectrum(sid);p=tr['points'].get(sid)
            valid=bool(p and p.get('x') is not None and p.get('step_id')==s.data.id)
            protected=bool(p and p.get('status') in ('人工确认','已确认','确认缺失','已结束') and p.get('step_id')==s.data.id)
            if i<start or protected or not self.spectrum_editable(s):
                if valid:previous.append((i,p))
                continue
            if not previous:continue
            prediction=previous[-1][1]['x']
            if len(previous)>1:
                delta=(previous[-1][1]['x']-previous[-2][1]['x'])/(previous[-1][0]-previous[-2][0])
                prediction+=float(np.clip(delta*(i-previous[-1][0]),-self.radius.value(),self.radius.value()))
            entry=suggest_peak(s.data.x,s.data.y,prediction,self.radius.value(),previous[-1][1],self.prominence.value())
            entry['step_id']=s.data.id;tr['points'][sid]=entry
            if entry['x'] is not None:previous.append((i,entry))
        if not previous:raise ValueError('请先在起始谱中点击一个峰作为追踪起点。')
        self.mark_dirty('自动建议峰位',track=tr['id'],radius=self.radius.value(),points=tr['points']);self.refresh_results();self.draw()
    def accept_track(self):
        tr=self.editable_track();sp=self.current();p=tr['points'].get(sp.id) if tr else None
        self.ensure_spectrum_editable(sp)
        if not p:raise ValueError('当前谱没有峰位建议，请先预测或点击设定。')
        if p.get('step_id')!=sp.data.id:raise ValueError('此谱数据已改变，请重新设定或预测峰位。')
        p['status']='已确认' if p.get('x') is not None else '确认缺失'
        self.mark_dirty('审核峰位',track=tr['id'],spectrum=sp.id,point=p);self.refresh_results();self.navigate_track(1);self.draw(preserve=True)
    def mark_missing(self):
        tr=self.editable_track();sp=self.current()
        self.ensure_spectrum_editable(sp)
        if not tr or sp.id not in tr['order']:raise ValueError('当前谱不在轨迹内。')
        tr['points'][sp.id]=dict(x=None,y=None,status='确认缺失',step_id=sp.data.id)
        self.mark_dirty('确认峰缺失',track=tr['id'],spectrum=sp.id);self.refresh_results();self.navigate_track(1);self.draw(preserve=True)
    def navigate_track(self,delta):
        tr=self.current_track();sp=self.current(False)
        if not tr:return
        active={s.id for s in self.project.active_spectra()};order=[sid for sid in tr['order'] if sid in active]
        if not order:return
        idx=order.index(sp.id) if sp and sp.id in order else 0;idx=max(0,min(len(order)-1,idx+delta));self.select_spectrum(order[idx])
    def end_track(self):
        tr=self.editable_track();sp=self.current()
        if not tr or sp.id not in tr['order']:raise ValueError('请选择轨迹内的谱。')
        for sid in tr['order'][tr['order'].index(sp.id)+1:]:
            if not self.spectrum_editable(self.project.spectrum(sid)):continue
            tr['points'][sid]=dict(x=None,y=None,status='已结束',step_id=self.project.spectrum(sid).data.id)
        self.mark_dirty('结束后续轨迹',track=tr['id'],after=sp.id);self.refresh_results();self.draw()
    def track_row_selected(self,row,col):
        tr=self.current_track()
        if tr:
            active={s.id for s in self.project.active_spectra()};order=[sid for sid in tr['order'] if sid in active]
            if row<len(order):self.select_spectrum(order[row])
    def refresh_results(self):
        if not hasattr(self,'history'):return
        sp=self.current(False)
        fill_table(self.history,[[i,t.label,t.created[:19], '当前' if sp and i==sp.current else ''] for i,t in enumerate(sp.steps)] if sp else [])
        active={s.id for s in self.project.active_spectra()};rows=[]
        latest={}
        for f in self.project.fits:latest[f['spectrum_id']]=f
        for sid,f in latest.items():
            if sid not in active:continue
            s=self.project.spectrum(sid)
            for p in f['peaks']:rows.append([self.project.group_name(s)+' / '+s.name,p['peak'],p['center'],p['center_se'],p['fwhm'],p['height'],p['area'],'需复核' if f['step_id']!=s.data.id else '有效'])
        fill_table(self.fit_results,rows);tr=self.current_track();rows=[]
        if tr:
            for sid in tr['order']:
                if sid not in active:continue
                s=self.project.spectrum(sid);p=tr['points'].get(sid,{})
                rows.append([self.project.group_name(s)+' / '+s.name,s.metadata.get('sequence_value'),p.get('x'),p.get('status','未追踪'),p.get('confidence'),'需复核' if p and p.get('step_id')!=s.data.id else '当前'])
        fill_table(self.track_results,rows);self.update_peak_summary()
    def export_data(self):
        if not self.project.active_spectra() and not self.project.analyses and not self.project.tables and not self.project.dioptas:raise ValueError('项目中暂无数据。')
        dest=QW.QFileDialog.getExistingDirectory(self,'选择导出父目录')
        if not dest:return
        folder=Path(dest)/('谱析导出_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uid()[:4])
        from .metadata import ExportDialog
        dialog=ExportDialog(self.project,self)
        if dialog.exec_()!=QW.QDialog.Accepted:return
        export_project(self.project,folder,**dialog.options())
        self.log_message('已导出：'+str(folder));QW.QMessageBox.information(self,'导出完成','数据、各步结果、拟合参数、峰轨迹分列表已保存到：\n'+str(folder))
    def analysis(self,mode):
        before=(len(self.project.analyses),len(self.project.tables));dialog=AnalysisDialog(self.project,mode,self);dialog.exec_()
        if (len(self.project.analyses),len(self.project.tables))!=before:self.mark_dirty();self.log_message('曲线分析结果已保存到项目，可统一导出。')
    def fit_statistics(self):
        from .analysis_dialog import ResultAnalysisDialog
        from .result_analysis import fit_records
        dialog=ResultAnalysisDialog(fit_records(self.project,self.require_targets()),self.project,'光谱拟合结果',self.project.settings.get('sequence_label','实验条件'),self)
        dialog.committed.connect(lambda:self.mark_dirty('保存拟合结果统计与趋势'));dialog.exec_()
    def track_trends(self):
        from .analysis_dialog import ResultAnalysisDialog
        from .result_analysis import track_records
        dialog=ResultAnalysisDialog(track_records(self.project,self.require_targets()),self.project,'已确认峰位轨迹',self.project.settings.get('sequence_label','实验条件'),self,tracks_only=True)
        dialog.committed.connect(lambda:self.mark_dirty('保存峰位分段趋势'));dialog.exec_()
    def edit_manual_baseline(self):
        from .baseline_dialog import BaselineDialog
        dialog=BaselineDialog(self.require_targets(),self.project,self)
        if dialog.exec_()==QW.QDialog.Accepted:
            self.mark_dirty();self.log_message('已保存各谱的手工背底设置；勾选“拟合前减去手工背底”后拟合，或选择仅扣除。')
    def subtract_baseline_only(self):
        from .baseline import prepare_subtraction,apply_subtraction
        targets=self.require_targets();prepared=[(sp,prepare_subtraction(sp)) for sp in targets]
        for sp,value in prepared:apply_subtraction(sp,value)
        self.mark_dirty('手工扣除背底',spectra=[s.id for s,_ in prepared],source_versions=[v['params']['baseline_source_step'] for _,v in prepared])
        self.refresh_tree();self.draw();self.log_message('已保存扣除背底的新步骤；重复使用同一设置不会再次扣除。')
    def restore_manual_baseline(self):
        from .baseline import BASELINE_STEP,source_for_baseline
        sp=self.current()
        if sp.data.label!=BASELINE_STEP:raise ValueError('当前步骤不是手工背底扣除结果；如后续已处理，请用历史步骤恢复。')
        source=source_for_baseline(sp);sp.add(source.x,source.y,'还原手工背底扣除前数据',dict(restored_from=source.id))
        if sp.metadata.get('manual_baseline'):sp.metadata['manual_baseline']['source_step']=sp.data.id
        self.mark_dirty('还原手工背底',spectrum=sp.id,source=source.id);self.refresh_tree();self.draw()
    def fit_diagnostic(self):
        sp=self.current();fits=[f for f in self.project.fits if f['spectrum_id']==sp.id and f['step_id']==sp.data.id]
        if not fits:raise ValueError('当前谱没有对应数据版本的拟合结果。')
        from .ui_layout import AdaptiveDialog,plot_scroll
        f=fits[-1];dlg=AdaptiveDialog(self);dlg.setWindowTitle('拟合诊断 · '+sp.name);dlg.resize(950,720);lay=QW.QVBoxLayout(dlg);plot=PlotWidget();plot.canvas.setMinimumHeight(420);plot.setMinimumHeight(470);lay.addWidget(plot_scroll(plot),1)
        plot.figure.clear();ax=plot.figure.add_subplot(211);res=plot.figure.add_subplot(212,sharex=ax)
        ax.plot(f['x'],f['y'],'.',ms=2,label='Data',color='#5D7187');ax.plot(f['x'],f['fitted'],color='#C74D47',label='Fit');ax.plot(f['x'],f['baseline'],'--',color='#26364A',label='Baseline')
        for i,c in enumerate(f['components']):ax.plot(f['x'],np.array(c)+np.array(f['baseline']),alpha=.8,label=f'Peak {i+1}')
        ax.legend(fontsize=8);res.plot(f['x'],f['residual'],color='#2A8D91');res.axhline(0,color='gray',lw=.7);res.set(xlabel=self.project.style['xlabel'],ylabel='Residual')
        lay.addWidget(note(f'RMSE={f["rmse"]:.6g}；R²={f["r2"]}；'+'；'.join(f['warnings'])))
        lay.addWidget(button('导出诊断图…',lambda:self.save_plot(plot.figure,'拟合诊断')));plot.canvas.draw();dlg.exec_()
    def load_demo(self):
        if not self.maybe_save():return
        from .demo import make_demo
        self.project=make_demo();self.path=None;self.reset_workspace();self.mark_dirty('载入合成示例');self.log_message('当前是合成演示数据，不是实验测量。两组数据用于验证清洗、跨组对比和轨迹导出。')
    def show_help(self):
        path=Path(__file__).resolve().parents[3]/'使用说明.html'
        if getattr(__import__('sys'),'frozen',False):path=Path(__import__('sys').executable).parent/'使用说明.html'
        if path.exists():
            dlg=QW.QDialog(self);dlg.setWindowTitle('谱析 1.0.0 使用说明');dlg.resize(940,760);lay=QW.QVBoxLayout(dlg);view=QW.QTextBrowser();view.setHtml(path.read_text(encoding='utf-8'));view.setOpenExternalLinks(True);lay.addWidget(view);dlg.exec_()
        else:QW.QMessageBox.information(self,'快速开始','导入数据 → 新建/追加/替换组 → 选择作用范围 → 清洗预览并应用 → 建立峰轨迹或拟合初值 → 保存完整项目 / 导出。\n所有步骤保留；双击历史步骤可恢复。')

    def batch_metadata(self):
        from .metadata import MetadataDialog
        targets=self.require_targets();dialog=MetadataDialog(targets,self.project,self)
        if dialog.exec_()==QW.QDialog.Accepted:
            self.mark_dirty();self.refresh_tree();self.draw();self.log_message('批量实验条件与显示标签已更新。')

    def create_guide(self):
        tr=self.editable_track()
        if not tr.get('guides'):
            known=[(i,p['x']) for i,sid in enumerate(tr['order']) if (p:=tr['points'].get(sid)) and p.get('x') is not None]
            sp=self.current();center=float((sp.data.x[0]+sp.data.x[-1])/2)
            tr['guides']={sid:float(np.interp(i,[k[0] for k in known],[k[1] for k in known])) if known else center for i,sid in enumerate(tr['order'])}
        tr['show_guides']=True;self.mark_dirty('建立引导线',track=tr['id'],guides=tr['guides']);self.track_changed();self.set_mode('guide')

    def find_along_guide(self):
        tr=self.editable_track()
        if not tr.get('guides'):raise ValueError('请先建立引导线并拖到目标峰附近。')
        active={s.id for s in self.project.active_spectra()};count=0
        for sid in tr['order']:
            if sid not in active or sid not in tr['guides'] or not self.spectrum_editable(self.project.spectrum(sid)):continue
            sp=self.project.spectrum(sid);old=tr['points'].get(sid,{})
            # Human-approved points are preserved; guide updates affect only unreviewed entries.
            if old.get('status') in ('人工确认','已确认','确认缺失','已结束') and old.get('step_id')==sp.data.id:continue
            entry=suggest_peak(sp.data.x,sp.data.y,tr['guides'][sid],self.radius.value(),None,self.prominence.value())
            entry['step_id']=sp.data.id;entry['from_guide']=True;tr['points'][sid]=entry;count+=1
            if entry.get('x') is not None:tr['guides'][sid]=entry['x']
        self.mark_dirty('沿引导线寻峰',track=tr['id'],count=count,radius=self.radius.value(),points=tr['points'])
        self.refresh_results();self.draw();self.log_message(f'已按引导线更新 {count} 条建议；人工确认点保留。可逐条审核后锁定整条轨迹。')
