"""Exact X union with zero fill; no interpolation or implicit normalization."""
import numpy as np
from .core import validate_xy


def align_and_sum(curves,mode='union',bounds=None,decimals=None,duplicate='error',grid_mode='exact',grid_step=None,allow_single=False):
    if not curves or (len(curves)<2 and not allow_single):raise ValueError('请至少选择两条曲线进行加和。')
    validated=[];cleaning=[]
    for x,y in curves:
        x,y=validate_xy(x,y);original=len(x)
        if decimals is not None:
            if not 0<=int(decimals)<=15:raise ValueError('X 小数位须在 0～15 之间。')
            x=np.round(x,int(decimals));values,inverse,counts=np.unique(x,return_inverse=True,return_counts=True)
            if len(values)<len(x):
                if duplicate=='error':raise ValueError('X 舍入后同一曲线出现重合点，请增加小数位，或明确选择重合点取均值 / 相加。')
                if duplicate not in ('mean','sum'):raise ValueError('未知的重合点处理方式。')
                combined=np.zeros(len(values));np.add.at(combined,inverse,y);y=combined/counts if duplicate=='mean' else combined;x=values
        if len(x)<2:raise ValueError('清理后每条曲线至少需要两个不同 X。')
        validated.append((x,y));cleaning.append(dict(input_count=original,cleaned_count=len(x)))
    if mode not in ('union','intersection','overlap','range'):raise ValueError('未知 X 范围方式。')
    if bounds is not None:
        low,high=map(float,bounds)
        if not np.isfinite([low,high]).all() or low>=high:raise ValueError('请填写有效的 X 下限、上限，且下限小于上限。')
    elif mode=='range':raise ValueError('自定范围需要填写 X 下限和上限。')
    same=all(np.array_equal(validated[0][0],x) for x,_ in validated[1:])
    grid=validated[0][0].copy() if same else np.unique(np.concatenate([x for x,_ in validated]))
    if mode=='intersection':
        grid=validated[0][0].copy()
        for x,_ in validated[1:]:grid=np.intersect1d(grid,x,assume_unique=True)
    if mode=='overlap':
        low=max(x[0] for x,_ in validated);high=min(x[-1] for x,_ in validated)
        if low>high:raise ValueError('所选曲线没有公共 X 区间。')
        grid=grid[(grid>=low)&(grid<=high)]
    if bounds is not None:grid=grid[(grid>=bounds[0])&(grid<=bounds[1])]
    if not len(grid):raise ValueError('没有满足条件的 X；可调整范围、小数位或对齐方法。')
    if grid_mode=='linear':
        if mode=='intersection':raise ValueError('公共 X 点模式使用精确匹配；统一网格请选择公共区间、最大范围或自定范围。')
        if grid_step is None or not np.isfinite(grid_step) or grid_step<=0:raise ValueError('统一网格步长必须为正的有限数。')
        low,high=(float(grid[0]),float(grid[-1])) if bounds is None else (float(bounds[0]),float(bounds[1]))
        count=int(np.floor((high-low)/grid_step+1e-9))+1
        if count>2_000_000:raise ValueError('统一网格超过两百万点，请增大步长。')
        grid=low+np.arange(count)*grid_step
    elif grid_mode!='exact':raise ValueError('未知 X 对齐方法。')
    if len(grid)*len(validated)>50_000_000:raise ValueError('对齐矩阵超过五千万个数值，请分批加和。')
    aligned=np.zeros((len(validated),len(grid)),dtype=float);present=np.zeros_like(aligned,dtype=bool)
    for i,(x,y) in enumerate(validated):
        if grid_mode=='linear':
            aligned[i]=np.interp(grid,x,y,left=0.,right=0.);present[i]=(grid>=x[0])&(grid<=x[-1])
        else:
            positions=np.searchsorted(grid,x);valid=positions<len(grid);matched=np.zeros(len(x),dtype=bool);matched[valid]=grid[positions[valid]]==x[valid]
            aligned[i,positions[matched]]=y[matched];present[i,positions[matched]]=True
    with np.errstate(over='ignore'):total=aligned.sum(axis=0)
    if not np.isfinite(total).all():raise ValueError('加和结果溢出，请检查强度数值。')
    return dict(x=grid,y=total,aligned=aligned,present=present,same_x=same,fill_value=0.,alignment=grid_mode,range_mode=mode,bounds=bounds,decimals=decimals,duplicate=duplicate,grid_step=grid_step,cleaning=cleaning)
