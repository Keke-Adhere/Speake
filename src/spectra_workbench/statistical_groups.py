"""Independent, reproducible selections and descriptive-statistics results."""
import copy
import hashlib
import json
from .core import uid,now,json_ready
from .result_analysis import statistics,finite,FIELDS

MODES={'project':'每个项目 / 压力点分别统计','condition':'相同 X 条件合并统计','pooled':'选中数据合并为一个点（每个峰分别）'}
METRICS={'mean':'均值 / 加权重心','std':'总体标准差','median':'中位数（等权）','minimum':'最小值','maximum':'最大值','sum':'有效值总和','count':'有效样本数'}


def identify_records(records):
    result=[];duplicates={}
    for record in records:
        row=copy.deepcopy(record)
        identity={key:row.get(key) for key in ('group','project','peak','source','source_csv','source_row','fit_id','step_id','track_id','source_version','data_project_id','source_dataset_id','row_uid')}
        if row.get('source_csv_row') is not None:identity['source_row']=row['source_csv_row']
        if row.get('data_project_id'):identity['group']=row['data_project_id']
        # Legacy records may have no provenance; preserve separate observations.
        key=hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
        ordinal=duplicates.get(key,0);duplicates[key]=ordinal+1
        row['record_id']=row.get('record_id') or key+':'+str(ordinal);result.append(row)
    return result


def make_statistical_group(records,name,mode='project',weight=None,manual_x=None,unit='',merge_peaks=False,identifier=None):
    if not name.strip():raise ValueError('请填写统计组名称，例如“区域 A”或“000207_中心区”。')
    if not records:raise ValueError('请先在左侧勾选要统计的峰记录。')
    if mode not in MODES:raise ValueError('未知统计分组方式。')
    records=identify_records(records);working=copy.deepcopy(records)
    for row in working:row['project']=row.get('project_label',row['project'])
    if mode=='condition':
        if any(not finite(r.get('x')) for r in records):raise ValueError('按相同 X 合并需要每条记录都有有效 X；请补齐对应表或选择按项目统计。')
        for row in working:row['group']='合并选择'
        grouping='condition_peak'
    elif mode=='pooled':
        values={float(r['x']) for r in records if finite(r.get('x'))};units={r.get('unit','') for r in records}
        if manual_x is None and (len(values)!=1 or len(units)!=1 or any(not finite(r.get('x')) for r in records)):
            raise ValueError('这些数据跨 X 条件或缺少 X。合并为一个点时，请明确指定结果 X 和单位；软件不会自动平均压力 / 温度。')
        if manual_x is not None and not finite(manual_x):raise ValueError('结果 X 必须为有限数值。')
        if len(units)>1 and not unit.strip():raise ValueError('输入 X 单位不一致，合并时请明确指定结果 X 的单位。')
        projects={row['project'] for row in working};project_name=next(iter(projects)) if len(projects)==1 else '合并数据'
        for row in working:row.update(group='合并选择',project=project_name,x=float(manual_x) if manual_x is not None else next(iter(values)),unit=unit if manual_x is not None else next(iter(units)))
        grouping='project_peak'
    else:grouping='project_peak'
    if merge_peaks:
        for row in working:row['peak']='合并峰'
    identifier=identifier or uid();rows=statistics(working,weight,grouping)
    for row in rows:
        original_label=row['label'];row.update(label=identifier+' / '+original_label,display_label=name+' / '+original_label,
                                               original_group=row['group'],group=name,statistical_group_id=identifier)
    result=dict(id=identifier,name=name.strip(),created=now(),mode=mode,weight=weight,manual_x=manual_x,unit=unit,merge_peaks=merge_peaks,enabled=True,
                input_records=records,statistics=rows)
    result['summary_rows']=summary_rows(rows)
    return json_ready(result)


def summary_rows(rows):
    output={}
    for row in rows:
        item=output.setdefault(row['label'],dict(result_id=row['label'],statistical_group_id=row.get('statistical_group_id'),统计组=row['group'],子项目=row.get('project',''),数据范围=row.get('display_label',row['label']),峰=row['peak'],X=row['x'],单位=row['unit'],权重=row['weight']))
        label={'center':'峰位','fwhm':'FWHM','height':'峰强','area':'峰面积'}[row['field']]
        for key,title in [('mean','均值'),('std','标准差'),('median','中位数'),('minimum','最小值'),('maximum','最大值'),('sum','总和'),('count','N'),('skipped','跳过'),('effective_n','有效N')]:item[label+'_'+title]=row.get(key)
        if row['field']=='fwhm':
            for key,title in [('mean','均值'),('std','标准差')]:item['HWHM_'+title]=row[key]/2 if row.get(key) is not None else None
    return list(output.values())


def result_records(groups,metric='mean',point_visibility=None):
    if metric not in METRICS:raise ValueError('未知统计量。')
    output=[];visibility=point_visibility or {}
    for group in groups:
        if not group.get('enabled',True):continue
        items={}
        for row in group['statistics']:
            if not visibility.get(row['label'],True):continue
            item=items.setdefault(row['label'],dict(group=group['name'],project=row.get('display_label',row['label']),origin_project=row.get('project'),summary_bucket=json.dumps([row['label'].split(' / ',1)[0],row.get('original_group'),row.get('project'),row['x'],row['unit']],ensure_ascii=False),peak=row['peak'],x=row['x'],unit=row['unit'],sequence=row.get('sequence') or len(items)+1,source=row['label'],result_id=row['label']))
            item[row['field']]=row.get(metric)
            item[row['field']+'_std']=row.get('std')
            item[row['field']+'_mean']=row.get('mean')
            item[row['field']+'_effective_n']=row.get('effective_n')
            item[row['field']+'_sem']=row['std']/row['effective_n']**.5 if finite(row.get('std')) and row.get('effective_n',0)>0 else None
        output.extend(items.values())
    return output


def append_statistical_batch(group,batch):
    """Keep each committed calculation independent, but draw one named series."""
    result=copy.deepcopy(group)
    if not result.get('batches'):result['batches']=[{key:copy.deepcopy(value) for key,value in group.items() if key!='batches'}]
    result['batches'].append(copy.deepcopy(batch))
    for row in copy.deepcopy(batch['statistics']):
        row.update(group=result['name'],statistical_group_id=result['id'])
        row['display_label']=result['name']+' / '+row.get('project','')+' / '+row['peak']
        result['statistics'].append(row)
    result['input_records']=list({row['record_id']:row for row in result['input_records']+batch['input_records']}.values())
    result['summary_rows']=summary_rows(result['statistics'])
    return result


def combine_statistical_groups(groups,name):
    if len(groups)<2:raise ValueError('请用 Ctrl / Shift 选择至少两个统计组。')
    result=copy.deepcopy(groups[0]);result['id']=uid();result['name']=name.strip()
    if not result['name']:raise ValueError('请填写合并后的统计组名称。')
    result['batches']=[]
    for group in groups:
        result['batches'].extend(copy.deepcopy(group.get('batches') or [group]))
    result['statistics']=[copy.deepcopy(row) for group in groups for row in group['statistics']]
    for row in result['statistics']:
        row.update(group=result['name'],statistical_group_id=result['id'])
        row['display_label']=result['name']+' / '+row.get('project','')+' / '+row['peak']
    result['input_records']=list({r['record_id']:copy.deepcopy(r) for g in groups for r in g['input_records']}.values())
    result['summary_rows']=summary_rows(result['statistics']);result['enabled']=True
    return result
