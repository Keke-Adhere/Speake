"""Persistent worksheet column identities, source blocks and additive expansion.

Display letters are derived from position. Figures continue to reference Spectrum
IDs, so inserting a worksheet column cannot rebind an existing curve. Source
tables remain embedded and read-only; unlinking only severs provenance, never
deletes values or rewrites an imported file.
"""
from __future__ import annotations
import copy
import numpy as np
from .core import Spectrum,uid,json_ready
from .speake_data import group_spectra


def letter(index):
    result='';index+=1
    while index:index,rest=divmod(index-1,26);result=chr(65+rest)+result
    return result


def table_for(project,sp):
    return next((t for t in project.tables if t['id']==sp.metadata.get('source_table')),None)


def make_column(sp,kind):
    meta=sp.metadata;index=meta.get('x_index' if kind=='X' else 'y_index')
    table_id=meta.get('x_source_table',meta.get('source_table')) if kind=='X' else meta.get('source_table')
    source=dict(table=table_id,index=index) if table_id and index is not None else None
    return dict(id=uid(),sid=sp.id,kind=kind,role=kind,source=source,automatic_x=kind=='X',
                long_name=meta.get('x_column','X') if kind=='X' else sp.name,
                unit='',comment='',formula='',format={})


def ensure_sheet(project,group):
    sheet=group.setdefault('worksheet',dict(columns=[],blocks=[],schema=1))
    members=group_spectra(project,group['id'])
    known={c.get('sid') for c in sheet['columns'] if c.get('kind')=='Y'}
    shared=sheet.get('merge_x',True) and bool(members) and all(np.array_equal(s.data.x,members[0].data.x) for s in members)
    for sp in members:
        if sp.id in sheet.get('suppressed_sids',[]):continue
        if sp.id in known:continue
        if not sheet['columns'] or not shared:sheet['columns'].append(make_column(sp,'X'))
        sheet['columns'].append(make_column(sp,'Y'));known.add(sp.id)
    for col in sheet['columns']:
        source=col.get('source')
        if not source or col.get('block'):continue
        # Initial contiguous ranges share one outer frame, not individual boxes.
        def adjacent(block):
            indices={c['source']['index'] for c in sheet['columns'] if c.get('block')==block['id'] and c.get('source')}
            return source['index'] in indices or source['index']-1 in indices or source['index']+1 in indices
        block=next((b for b in sheet['blocks'] if b['table']==source['table'] and adjacent(b)),None)
        if block is None:
            sp=project.spectrum(col['sid']);block=dict(id=uid(),table=source['table'],x_index=int(sp.metadata.get('x_index',0)),columns=[])
            sheet['blocks'].append(block)
        block['columns'].append(col['id']);col['block']=block['id']
    return sheet


def values(project,column,raw=False):
    if column.get('source') is None and 'detached_values' in column:return np.asarray([np.nan if v is None else v for v in column['detached_values']],float)
    if column.get('sid'):
        sp=project.spectrum(column['sid']);step=sp.steps[0] if raw else sp.data
        return step.x if column['kind']=='X' else step.y
    if column.get('source'):
        ref=column['source'];table=next(t for t in project.tables if t['id']==ref['table'])
        return np.asarray([np.nan if row[ref['index']] is None else row[ref['index']] for row in table['rows']],float)
    return np.asarray([np.nan if v is None else v for v in column.get('values',[])],float)


def linked_indices(project,group,table_id):
    return sorted({c['source']['index'] for c in ensure_sheet(project,group)['columns'] if c.get('source',{} ) and c['source']['table']==table_id})


def unlink(project,group,column_ids):
    sheet=ensure_sheet(project,group);chosen=set(column_ids);count=0
    for col in sheet['columns']:
        if col['id'] in chosen and col.get('source'):
            col['detached_source']=copy.deepcopy(col['source']);col['source']=None
            col['detached_values']=json_ready(values(project,col));count+=1
    return count


def source_xy(table,xc,yc):
    array=np.array([[np.nan if v is None else float(v) for v in row] for row in table['rows']],float)
    x,y=array[:,xc],array[:,yc];valid=np.isfinite(x);x,y=x[valid],y[valid]
    order=np.argsort(x,kind='stable');x,y=x[order],y[order]
    if len(x)<3 or np.any(np.diff(x)<=0):raise ValueError('扩展来源列的 X 须至少有三个不同的有效值；重复 X 请先重新指定列并明确处理。')
    if np.isinf(y).any():raise ValueError('新增来源列含无穷值，未更改汇总。')
    return x,y


def spectrum_xy(project,sp):
    meta=sp.metadata;table=next(t for t in project.tables if t['id']==meta['source_table'])
    xtable=next(t for t in project.tables if t['id']==meta.get('x_source_table',table['id']))
    if xtable is table:return source_xy(table,meta['x_index'],meta['y_index'])
    if len(xtable['rows'])!=len(table['rows']):raise ValueError('共用 X 的文件须有相同数据行数；可改用“单独 XY”。')
    paired=dict(rows=[[a[meta['x_index']],b[meta['y_index']]] for a,b in zip(xtable['rows'],table['rows'])])
    return source_xy(paired,0,1)


def expand(project,group,block_id,left,right):
    sheet=ensure_sheet(project,group);block=next(b for b in sheet['blocks'] if b['id']==block_id)
    table=next(t for t in project.tables if t['id']==block['table'])
    if not 0<=left<=right<len(table['columns']):raise ValueError('请选择来源表内有效的左右边界。')
    existing=[c for c in sheet['columns'] if c.get('block')==block_id]
    indices={c.get('source',c.get('detached_source'))['index'] for c in existing if c.get('source') or c.get('detached_source')}
    if any(i<left or i>right for i in indices):raise ValueError('此操作仅扩展范围，不删除原有列。缩小范围请先明确移除的数据。')
    missing=[i for i in range(left,right+1) if i not in indices]
    if not missing:return []
    # Validate the whole transaction before creating any data or columns.
    anchor=next((project.spectrum(c['sid']) for c in existing if c.get('sid')),None)
    effective_x=anchor.metadata['x_index'] if anchor and anchor.metadata.get('x_source_table') else block['x_index']
    def xy(j):
        if anchor and anchor.metadata.get('x_source_table'):
            from types import SimpleNamespace
            return spectrum_xy(project,SimpleNamespace(metadata=dict(anchor.metadata,source_table=table['id'],y_index=j)))
        return source_xy(table,effective_x,j)
    prepared=[(j,None if j==block['x_index'] else xy(j)) for j in missing]
    created=[];new_columns=[]
    for j,xy in prepared:
        if xy is None:
            col=dict(id=uid(),sid=None,kind='X',role='X',source=dict(table=table['id'],index=j),long_name=str(table['columns'][j]),unit='',comment='',formula='',format={})
        else:
            meta=copy.deepcopy(anchor.metadata if anchor else {});meta.update(group_id=group['id'],source_table=table['id'],x_index=effective_x,y_index=j,x_column=table['columns'][block['x_index']],y_column=table['columns'][j],sheet_added_by_range=True)
            name=table['name'].split(' · 导入表')[0]+' · '+str(table['columns'][j]);sp=Spectrum.create(name,*xy,meta,allow_missing=True)
            project.spectra.append(sp);created.append(sp.id);col=make_column(sp,'Y');col['long_name']=str(table['columns'][j])
        col['block']=block_id;new_columns.append(col)
        if col['kind']=='X':col['automatic_x']=False
    # Insert new columns after the original block. Other IDs and figure inputs
    # remain untouched, even though their displayed letters shift right.
    position=max(i for i,c in enumerate(sheet['columns']) if c.get('block')==block_id)+1
    sheet['columns'][position:position]=new_columns;block['columns'].extend(c['id'] for c in new_columns)
    return created


def merge_common_x(project,group,enabled):
    sheet=ensure_sheet(project,group);members=group_spectra(project,group['id'])
    if enabled and members and not all(np.array_equal(s.data.x,members[0].data.x) for s in members):
        raise ValueError('各条谱的 X 不相同，不能合并为公共 X。')
    sheet['merge_x']=bool(enabled)
    auto=[c for c in sheet['columns'] if c['kind']=='X' and c.get('automatic_x',True)]
    if enabled:
        first=auto[0] if auto else make_column(members[0],'X') if members else None
        sheet['columns']=[c for c in sheet['columns'] if c not in auto or c is first]
        if first and first not in sheet['columns']:sheet['columns'].insert(0,first)
    else:
        for sp in members:
            if any(c['kind']=='X' and c.get('sid')==sp.id for c in sheet['columns']):continue
            i=next((i for i,c in enumerate(sheet['columns']) if c.get('sid')==sp.id),len(sheet['columns']))
            sheet['columns'].insert(i,make_column(sp,'X'))
    live={c['id'] for c in sheet['columns']}
    for block in sheet['blocks']:block['columns']=[key for key in block['columns'] if key in live]
    return ensure_sheet(project,group)


def add_blank(project,group,position=None):
    sheet=ensure_sheet(project,group);size=max((len(values(project,c)) for c in sheet['columns']),default=0)
    col=dict(id=uid(),sid=None,kind='Y',role='Y',source=None,long_name='',unit='',comment='',formula='',format={},values=[None]*size)
    position=len(sheet['columns']) if position is None else max(0,min(position,len(sheet['columns'])))
    sheet['columns'].insert(position,col);return col
