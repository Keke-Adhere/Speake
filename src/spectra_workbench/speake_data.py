"""Nullable scientific arrays, reversible pipelines and workspace snapshots."""
from __future__ import annotations
import copy
import re
import numpy as np
import pandas as pd
from scipy.signal import savgol_filter
from .core import Spectrum, uid, now, validate_xy
from .shared_data import ColumnExpression

STAGES=('raw','clean','fit','track','plot')
STAGE_LABELS=dict(zip(STAGES,('原始数据','数据清洗','拟合','追踪','绘图')))

def nullable_xy(x,y):
    return validate_xy(x,y,allow_missing=True)

def finite_xy(x,y,minimum=3):
    x,y=nullable_xy(x,y);keep=np.isfinite(y)
    if keep.sum()<minimum:raise ValueError(f'有效 X/Y 点不足 {minimum} 个；空值不参与计算。')
    return x[keep],y[keep]

def formula_y(x,y,expression):
    frame=pd.DataFrame({'X':x,'Y':y})
    result=ColumnExpression(frame).evaluate(expression.strip().lstrip('='))
    result[~np.isfinite(y)]=np.nan
    return result

def runs(mask):
    edges=np.diff(np.r_[False,mask,False].astype(int));return list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))

def normalize_nullable(x,y,kind):
    out=np.array(y,float,copy=True);valid=np.isfinite(out)
    if not valid.any():raise ValueError('当前谱没有可处理的有限 Y。')
    v=out[valid]
    if kind=='max':factor=np.max(np.abs(v));shift=0
    elif kind=='minmax':shift=np.min(v);factor=np.ptp(v)
    elif kind=='area':shift=0;factor=sum(np.trapezoid(np.abs(out[a:b]),x[a:b]) for a,b in runs(valid) if b-a>1)
    else:raise ValueError('未知归一化方式。')
    if factor<=1e-15:raise ValueError('归一化分母为零。')
    out[valid]=(v-shift)/factor;return out

def segment_plan(x,y,breaks,centers=None,limited=True,edge_points=1):
    x,y=nullable_xy(x,y);breaks=np.asarray(breaks,float)
    if not len(breaks) or not np.isfinite(breaks).all() or np.any(np.diff(breaks)<=0) or np.any(breaks<=x[0]) or np.any(breaks>=x[-1]):raise ValueError('请按升序填写位于 X 范围内的各段末尾 X。')
    cuts=[int(np.argmin(abs(x-v)))+1 for v in breaks];edges=[0]+cuts+[len(x)]
    if min(np.diff(edges))<3:raise ValueError('每个谱段至少需要 3 行。')
    centers=centers or [];plan=[];jump=[]
    for i,(a,b) in enumerate(zip(edges[:-1],edges[1:])):
        c=centers[i] if i<len(centers) else (x[a]+x[b-1])/2
        if not x[a]<c<x[b-1]:raise ValueError('可信中心必须在对应谱段内部。')
        plan.append(dict(a=float(x[a]),b=float(x[b-1]),c=float(c),left=1.,right=1.))
    for i,cut in enumerate(cuts):
        k=min(edge_points,cut-edges[i],edges[i+2]-cut)
        left,right=y[cut-k:cut],y[cut:cut+k]
        if not np.isfinite(left).all() or not np.isfinite(right).all():raise ValueError('接缝参考区包含空值，请调整断点或参考区。')
        l,r=float(np.median(left)),float(np.median(right))
        if min(l,r)<=max(np.nanmax(abs(y))*1e-12,1e-15):raise ValueError('接缝参考强度必须为正且远离零，请先检查背底或调整断点。')
        target=min(l,r) if limited else (l+r)/2
        plan[i]['right']=target/l;plan[i+1]['left']=target/r;jump.append(dict(x=float((x[cut-1]+x[cut])/2),before=abs(l-r),after=0.))
    result=dict(segments=plan,junctions=jump,limited=bool(limited),edge_points=int(edge_points));corrected=y*factors(x,result)
    for i,cut in enumerate(cuts):
        k=min(edge_points,cut-edges[i],edges[i+2]-cut);jump[i]['after']=float(abs(np.median(corrected[cut-k:cut])-np.median(corrected[cut:cut+k])))
    return result

def factors(x,plan):
    out=np.ones(len(x))
    for s in plan['segments']:
        left=(x>=s['a'])&(x<=s['c']);right=(x>s['c'])&(x<=s['b'])
        out[left]=1+(s['left']-1)*((x[left]-s['c'])/(s['a']-s['c']))**2
        out[right]=1+(s['right']-1)*((x[right]-s['c'])/(s['b']-s['c']))**2
    return out

def pipeline(sp):
    stored=sp.data.params.get('speake_pipeline')
    return copy.deepcopy(stored) if stored else dict(base=sp.data.id,ops=[])

def evaluate_pipeline(sp,pipe):
    base=next(s for s in sp.steps if s.id==pipe['base']);x=base.x.copy();y=base.y.copy()
    for op in pipe['ops']:
        if not op.get('active',True):continue
        kind=op['kind']
        if kind=='mask':
            for a,b in op['ranges']:y[int(a):int(b)+1]=np.nan
        elif kind=='cell':y[int(op['row'])]=float(op['value']) if op['value'] is not None else np.nan
        elif kind=='formula':y=formula_y(x,y,op['expression'])
        elif kind=='stitch':y=y*factors(x,op['plan'])
        elif kind=='normalize':y=normalize_nullable(x,y,op['mode'])
        elif kind=='smooth':
            for a,b in runs(np.isfinite(y)):
                w=min(int(op['window']),b-a);w-=1-w%2
                if w>=3:y[a:b]=savgol_filter(y[a:b],w,min(2,w-1))
        elif kind=='baseline':
            from .core import baseline_als
            for a,b in runs(np.isfinite(y)):
                if b-a>=3:y[a:b]-=baseline_als(y[a:b],op['lam'],op['asymmetry'])
        else:raise ValueError('无法识别的数据步骤：'+kind)
    return x,y

def append_operation(sp,op,label):
    pipe=pipeline(sp);pipe['ops'].append(copy.deepcopy(op));x,y=evaluate_pipeline(sp,pipe)
    sp.add(x,y,label,dict(speake_pipeline=pipe));return sp.data

def update_mask(sp,identifier,active=None,remove=False):
    pipe=pipeline(sp);found=False
    for op in pipe['ops']:
        if op.get('id')==identifier:
            found=True
            if active is not None:op['active']=bool(active)
    if not found:return False
    if remove:pipe['ops']=[op for op in pipe['ops'] if op.get('id')!=identifier]
    x,y=evaluate_pipeline(sp,pipe);sp.add(x,y,'更新区域屏蔽',dict(speake_pipeline=pipe));return True

def index_ranges(mask):
    return [[int(a),int(b-1)] for a,b in runs(np.asarray(mask,bool))]

def screen_reference_y(sp):
    """Include previously screened samples when forming another geometric mask.

    Existing finite points keep their actual displayed values. Missing source
    samples remain missing; only points recoverable from prior masks are filled.
    This makes overlapping regions a union even after one region is released.
    """
    result=sp.data.y.copy()
    if np.isfinite(result).all():return result
    pipe=pipeline(sp)
    if not any(op['kind']=='mask' for op in pipe['ops']):return result
    for op in pipe['ops']:
        if op['kind']=='mask':op['active']=False
    x,unmasked=evaluate_pipeline(sp,pipe)
    missing=~np.isfinite(result);result[missing]=unmasked[missing]
    return result

def ensure_workspace(project):
    state=project.settings.setdefault('speake',{})
    if not state.get('projects'):state['projects']=[dict(id=uid(),name='项目 1')]
    state.setdefault('active_project',state['projects'][0]['id']);state.setdefault('stage','raw');state.setdefault('figures',[]);state.setdefault('folders',[])
    for g in project.groups:
        g.setdefault('speake_project',state['active_project']);g.setdefault('stage','raw')
    # Stage is a tool selection, not ownership of a separate dataset. Preserve
    # older copies and their IDs so existing fits and tracks remain valid.
    if state.get('shared_schema',0)<2:
        for figure in state['figures']:
            figure.setdefault('hidden',[])
            figure.setdefault('view',{}).setdefault('spacing_mode','free')
            figure.setdefault('style',{}).update(legend=False,left_labels=False)
        project.style.update(legend=False,left_labels=False)
        state['shared_schema']=2
    state.setdefault('expanded',{});state.setdefault('sessions',{})
    return state

def workspace_groups(project,stage,project_id):
    return [g for g in project.groups if not g.get('archived') and g.get('speake_project')==project_id]

def group_spectra(project,gid):return [s for s in project.spectra if s.metadata.get('group_id')==gid and not s.metadata.get('archived')]

def copy_group(project,gid,stage,project_id):
    source=next(g for g in project.groups if g['id']==gid)
    if STAGES.index(source.get('stage','raw'))>=STAGES.index(stage):raise ValueError('只能从当前区之前的功能区复制。')
    group=project.add_group(source['name']);group.update(speake_project=project_id,stage=stage,source_group=gid)
    state=ensure_workspace(project);source_folder=next((f for f in state['folders'] if f['id']==source.get('folder')),None)
    if source_folder:
        folder=next((f for f in state['folders'] if f.get('source_folder')==source_folder['id'] and f['project']==project_id and f['stage']==stage and not f.get('archived')),None)
        if folder is None:
            folder=dict(id=uid(),name=source_folder['name'],project=project_id,stage=stage,source_folder=source_folder['id']);state['folders'].append(folder)
        group['folder']=folder['id']
    copies={}
    for original in group_spectra(project,gid):
        meta=copy.deepcopy(original.metadata);meta.update(group_id=group['id'],source_spectrum=original.id,source_step=original.data.id)
        sp=Spectrum.create(original.name,original.data.x,original.data.y,meta,allow_missing=True)
        sp.data.label='从前序功能区复制';sp.data.params=dict(source_spectrum=original.id,source_step=original.data.id)
        if sp.metadata.get('initial_step')==original.data.id:sp.metadata['initial_step']=sp.data.id
        saved=sp.metadata.get('manual_baseline')
        if saved and saved.get('source_step')==original.data.id:saved['source_step']=sp.data.id
        project.spectra.append(sp);copies[original.id]=sp
    fit_ids={}
    for fit in list(project.fits):
        sp=copies.get(fit['spectrum_id'])
        if sp is None or fit['step_id']!=sp.metadata['source_step']:continue
        cloned=copy.deepcopy(fit);cloned.update(id=uid(),spectrum_id=sp.id,step_id=sp.data.id,source_fit=fit['id']);project.fits.append(cloned);fit_ids[fit['id']]=cloned['id']
    for track in list(project.tracks):
        order=[sid for sid in track['order'] if sid in copies]
        if not order:continue
        cloned=copy.deepcopy(track);cloned.update(id=uid(),source_track=track['id'],order=[copies[sid].id for sid in order],points={},guides={})
        for sid in order:
            target=copies[sid]
            if sid in track['points']:
                point=copy.deepcopy(track['points'][sid])
                if point.get('step_id')==target.metadata['source_step']:point['step_id']=target.data.id
                if point.get('fit_id') in fit_ids:point['fit_id']=fit_ids[point['fit_id']]
                cloned['points'][target.id]=point
            if sid in track.get('guides',{}):cloned['guides'][target.id]=track['guides'][sid]
            for peak in target.metadata.get('initial_peaks',[]):
                if peak.get('track_id')==track['id']:peak['track_id']=cloned['id']
        project.tracks.append(cloned)
    return group

def infer_pairs(columns):
    names=[str(c).strip().lower().replace(' ','') for c in columns]
    is_x=lambda name:bool(re.match(r'^(?:x\d*|fit[_-]?x|(?:raman)?shift|wavenumber|2theta|angle|q)$',name))
    xcols=[i for i,n in enumerate(names) if is_x(n)] or [0];pairs=[]
    for i,n in enumerate(names):
        if i in xcols:continue
        preceding=[x for x in xcols if x<i];xc=preceding[-1] if len(xcols)>1 and preceding else xcols[0]
        pairs.append((xc,i))
    return pairs
