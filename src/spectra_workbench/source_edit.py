"""Project-local editable import tables; original bytes and versions stay intact."""
import copy
import numpy as np
from .core import uid,json_ready
from . import sheet_links as links
from .speake_data import pipeline,evaluate_pipeline


def prepare(table):
    table.setdefault('import_snapshot',copy.deepcopy(dict(columns=table['columns'],rows=table['rows'])))
    ids=table.setdefault('column_ids',[])
    while len(ids)<len(table['columns']):ids.append(uid())
    return table


def shift_references(project,table_id,position,delta):
    for sp in project.spectra:
        for key,source in [('y_index',sp.metadata.get('source_table')),('x_index',sp.metadata.get('x_source_table',sp.metadata.get('source_table')))]:
            if source==table_id and isinstance(sp.metadata.get(key),int) and sp.metadata[key]>=position:sp.metadata[key]+=delta
    for group in project.groups:
        sheet=group.get('worksheet',{})
        for col in sheet.get('columns',[]):
            for key in ('source','detached_source'):
                ref=col.get(key)
                if ref and ref['table']==table_id and ref['index']>=position:ref['index']+=delta
        for block in sheet.get('blocks',[]):
            if block['table']==table_id and block['x_index']>=position:block['x_index']+=delta


def insert_column(project,table,position):
    prepare(table);position=max(0,min(position,len(table['columns'])))
    shift_references(project,table['id'],position,1)
    table['columns'].insert(position,'');table['column_ids'].insert(position,uid())
    headers=table.setdefault('speake_headers',{})
    table['speake_headers']={str(int(k)+(int(k)>=position)):v for k,v in headers.items()}
    for row in table['rows']:row.insert(position,None)


def refresh_linked(project,table):
    """One-way update of linked spectra, reapplying stored cleaning operations.

    Index-based removals require the same grid. Grid edits with such operations
    are rejected atomically rather than silently moving masks to other points.
    """
    prepared=[]
    for sp in project.spectra:
        if sp.metadata.get('x_source_table')==table['id'] and sp.metadata.get('source_table')!=table['id'] and not sp.metadata.get('source_detached'):
            target=next(t for t in project.tables if t['id']==sp.metadata['source_table']);prepare(target)
            while len(target['rows'])<len(table['rows']):target['rows'].append([None]*len(target['columns']))
    for sp in project.spectra:
        if table['id'] not in (sp.metadata.get('source_table'),sp.metadata.get('x_source_table')) or sp.metadata.get('archived') or sp.metadata.get('source_detached'):continue
        x,y=links.spectrum_xy(project,sp);pipe=pipeline(sp)
        previous=next(s for s in sp.steps if s.id==pipe['base'])
        if not np.array_equal(previous.x,x) and any(op['kind'] in ('mask','cell') for op in pipe['ops']):
            raise ValueError('此谱已有按行移除坏点或单元格处理。改变 X 网格会错位；请先撤销这些处理，或另建数据组。')
        prepared.append((sp,x,y,pipe))
    for sp,x,y,pipe in prepared:
        if np.array_equal(sp.data.x,x) and np.array_equal(sp.data.y,y,equal_nan=True) and not pipe['ops']:continue
        sp.add(x,y,'编辑项目导入表',dict(source_table=table['id']))
        if pipe['ops']:
            pipe['base']=sp.data.id;xx,yy=evaluate_pipeline(sp,pipe)
            sp.add(xx,yy,'导入表更新后重算处理步骤',dict(speake_pipeline=pipe))


def edit_cells(project,table,start_row,start_col,values):
    prepare(table)
    width=max((len(row) for row in values),default=0)
    if start_col+width>len(table['columns']):
        for _ in range(start_col+width-len(table['columns'])):insert_column(project,table,len(table['columns']))
    while len(table['rows'])<start_row+len(values):table['rows'].append([None]*len(table['columns']))
    for r,row in enumerate(values):
        for c,value in enumerate(row):
            text=str(value).strip() if value is not None else ''
            number=float(text) if text else None
            if number is not None and not np.isfinite(number):raise ValueError('请输入有限数字或留空。')
            table['rows'][start_row+r][start_col+c]=number
    refresh_linked(project,table)


def remove_columns(project,table,indices):
    prepare(table)
    chosen=set(indices)
    if len(chosen)>=len(table['columns']):raise ValueError('导入表至少保留一列。')
    # Existing plotted data survive removal of their source columns as versions.
    detached=set()
    for sp in project.spectra:
        meta=sp.metadata
        if (meta.get('source_table')==table['id'] and meta.get('y_index') in chosen) or (meta.get('x_source_table',meta.get('source_table'))==table['id'] and meta.get('x_index') in chosen):
            detached.add(sp.id)
            sp.metadata['detached_import']=dict(table=table['id'],x_index=sp.metadata['x_index'],y_index=sp.metadata['y_index'])
            sp.metadata['source_detached']=True;sp.metadata['x_index']=None;sp.metadata['y_index']=None
    for group in project.groups:
        for col in group.get('worksheet',{}).get('columns',[]):
            ref=col.get('source')
            if ref and (col.get('sid') in detached or ref['table']==table['id'] and ref['index'] in chosen):
                col['detached_values']=json_ready(links.values(project,col));col['detached_source']=copy.deepcopy(ref);col['source']=None
    for index in sorted(chosen,reverse=True):
        table['columns'].pop(index);table['column_ids'].pop(index)
        for row in table['rows']:row.pop(index)
        headers=table.setdefault('speake_headers',{})
        table['speake_headers']={str(int(k)-(int(k)>index)):v for k,v in headers.items() if int(k)!=index}
        shift_references(project,table['id'],index+1,-1)


def insert_row(project,table,row):
    prepare(table);tables={table['id']:table}
    for sp in project.spectra:
        if sp.metadata.get('x_source_table')==table['id'] and not sp.metadata.get('source_detached'):
            target=next(t for t in project.tables if t['id']==sp.metadata['source_table']);tables[target['id']]=target
    for target in tables.values():prepare(target);target['rows'].insert(row,[None]*len(target['columns']))
