"""Manual polyline / natural-cubic baseline, with explicit source-version tracking."""
import copy
import hashlib
import json
import numpy as np
from scipy.interpolate import CubicSpline, BSpline

BASELINE_STEP='拟合前扣除手工背底'

def anchor_baseline(x,anchors,method='polyline'):
    x=np.asarray(x,float);points=np.asarray(anchors,float)
    if points.ndim!=2 or points.shape[1]!=2 or len(points)<2 or not np.isfinite(points).all():
        raise ValueError('背底至少需要两个有限的 X/Y 锚点。')
    points=points[np.argsort(points[:,0])]
    if np.any(np.diff(points[:,0])<=0):raise ValueError('背底锚点 X 不能重复。')
    if not np.isfinite(x).all() or x.ndim!=1 or len(x)<3:raise ValueError('背底计算需要有效 X 数据。')
    if points[0,0]<x.min() or points[-1,0]>x.max():raise ValueError('背底锚点必须位于当前谱 X 范围内。')
    if method=='polyline':result=np.interp(x,points[:,0],points[:,1])
    elif method=='spline':
        spline=CubicSpline(points[:,0],points[:,1],bc_type='natural',extrapolate=False)
        result=spline(np.clip(x,points[0,0],points[-1,0]))
    elif method=='control':
        # Clamped parametric B-spline: interior anchors are control points,
        # not interpolation constraints. Monotone control X prevents loops.
        degree=min(3,len(points)-1);interior=len(points)-degree-1
        knots=np.r_[np.zeros(degree+1),np.linspace(0,1,interior+2)[1:-1],np.ones(degree+1)]
        curve=BSpline(knots,points,degree)(np.linspace(0,1,max(1024,len(points)*64)))
        result=np.interp(x,curve[:,0],curve[:,1])
    else:raise ValueError('未知手工背底类型。')
    if not np.isfinite(result).all():raise ValueError('背底出现非有限值，请检查锚点。')
    return result

def source_for_baseline(sp):
    step=sp.data
    if step.label==BASELINE_STEP:
        source=step.params.get('baseline_source_step')
        found=next((s for s in sp.steps if s.id==source),None)
        if found is None:raise ValueError('找不到扣除前的数据版本。')
        return found
    return step

def seed_config(sp):
    source=source_for_baseline(sp)
    saved=sp.metadata.get('manual_baseline')
    if saved and saved.get('source_step')==source.id:return copy.deepcopy(saved)
    valid=np.flatnonzero(np.isfinite(source.y));n=max(2,len(source.x)//50)
    if len(valid)<2:raise ValueError('有效 Y 不足，无法生成背底锚点。')
    return dict(source_step=source.id,method='polyline',
                anchors=[[float(source.x[valid[0]]),float(np.median(source.y[valid[:n]]))],
                         [float(source.x[valid[-1]]),float(np.median(source.y[valid[-n:]]))]])

def prepare_subtraction(sp):
    config=copy.deepcopy(sp.metadata.get('manual_baseline'))
    if not config:raise ValueError(f'{sp.name} 尚未设置手工背底。请先编辑并保存背底。')
    source=source_for_baseline(sp)
    if config.get('source_step')!=source.id:
        raise ValueError(f'{sp.name} 的数据版本已改变，请重新编辑并确认背底。')
    config['anchors']=sorted(config['anchors'],key=lambda p:p[0])
    baseline=anchor_baseline(source.x,config['anchors'],config.get('method','polyline'))
    signature=hashlib.sha256(json.dumps(config,sort_keys=True,allow_nan=False).encode()).hexdigest()
    reuse=sp.data.label==BASELINE_STEP and sp.data.params.get('baseline_signature')==signature
    return dict(x=source.x.copy(),y=source.y-baseline,source_y=source.y.copy(),baseline=baseline,config=config,reuse=reuse,
                params=dict(baseline_source_step=source.id,baseline_signature=signature,method=config.get('method','polyline'),
                            anchors=config['anchors'],outside_anchors='constant_endpoint',baseline=baseline.tolist()))

def apply_subtraction(sp,prepared):
    if not prepared['reuse']:
        sp.add(prepared['x'],prepared['y'],BASELINE_STEP,prepared['params'])
    return sp.data.id

def copy_anchor_positions(source_config,target):
    """Reuse X but determine each target's Y from a local five-sample median."""
    step=source_for_baseline(target);anchors=[]
    for x,_ in source_config['anchors']:
        if x<step.x[0] or x>step.x[-1]:raise ValueError(f'{target.name} 不覆盖锚点 X={x:g}。')
        index=int(np.argmin(abs(step.x-x)))
        local=step.y[max(0,index-2):min(len(step.y),index+3)];local=local[np.isfinite(local)]
        if not len(local):raise ValueError(f'{target.name} 在锚点 X={x:g} 附近没有有效 Y。')
        anchors.append([float(x),float(np.median(local))])
    return dict(source_step=step.id,method=source_config['method'],anchors=anchors)
