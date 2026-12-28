"""Named peak-data projects, reversible edits, and derived statistics datasets."""
import copy
import os
from pathlib import Path
from .core import uid,now
from .dioptas_data import filtered_subproject,align_rows,normalize_intensity_filter
from .result_analysis import dioptas_records,finite


def active_projects(project):return [item for item in project.peak_projects if not item.get('archived')]

def root_key(value):return os.path.normcase(os.path.abspath(value)).casefold() if value else ''


def ensure_database(project):
    if not project.peak_projects and project.dioptas.get('subprojects'):store_active(project,project.dioptas)


def prepare_collection(project):
    """A collection contains raw records; migrate old masking to analysis presets."""
    ensure_database(project);changes=[]
    for state in [project.dioptas]+[item['state'] for item in project.peak_projects]:
        rule=normalize_intensity_filter(state.get('intensity_filter'))
        if rule['enabled']:
            state.setdefault('analysis_filter_defaults',copy.deepcopy(rule))
            state.setdefault('collection_migrations',[]).append(dict(created=now(),previous_intensity_filter=copy.deepcopy(rule)))
            changes.append(state.get('data_project_id'))
        state['intensity_filter']=dict(rule,enabled=False);state['collection_only']=True
    if changes:project.record('分离数据池与分析筛选',data_projects=list(dict.fromkeys(changes)))
    return bool(changes)


def store_active(project,state):
    state=copy.deepcopy(state);identifier=state.get('data_project_id')
    item=next((item for item in project.peak_projects if item['id']==identifier and not item.get('archived')),None)
    if item and root_key(item['state'].get('root'))!=root_key(state.get('root')):item=None
    if item is None and not identifier:
        item=next((item for item in project.peak_projects if not item.get('archived') and root_key(item['state'].get('root'))==root_key(state.get('root')) and state.get('root')),None)
    if item is None:
        if not state.get('subprojects'):project.dioptas=state;return None
        item=dict(id=uid(),name=Path(state.get('root','')).name or '峰参数数据',kind=state.get('kind','import'),created=now(),state={});project.peak_projects.append(item)
    state['data_project_id']=item['id'];item['state']=state;project.dioptas=copy.deepcopy(state);project.settings['active_peak_project']=item['id'];return item


def activate(project,identifier):
    item=next(item for item in active_projects(project) if item['id']==identifier);project.dioptas=copy.deepcopy(item['state']);project.settings['active_peak_project']=identifier;return project.dioptas


def checkpoint(project,label):
    project.settings.setdefault('peak_database_undo',[]).append(dict(label=label,projects=copy.deepcopy(project.peak_projects),active=copy.deepcopy(project.dioptas)))


def undo_edit(project):
    stack=project.settings.get('peak_database_undo',[])
    if not stack:raise ValueError('没有可撤销的数据项目编辑。扫描前版本仍保留在扫描历史中。')
    previous=stack.pop();project.record('撤销峰数据编辑',operation=previous['label'],before=copy.deepcopy(project.peak_projects))
    project.peak_projects=previous['projects'];project.dioptas=previous['active'];project.settings['active_peak_project']=project.dioptas.get('data_project_id')


def selected_rows(project,references):
    result={}
    for ref in references:
        item=next((item for item in active_projects(project) if item['id']==ref['dataset']),None)
        if not item:continue
        for sub in item['state'].get('subprojects',[]):
            if ref.get('sub') is not None and sub['name']!=ref['sub']:continue
            indexes=ref.get('rows',range(len(sub['rows']))) if ref.get('row') is None else [ref['row']]
            for index in indexes:
                if 0<=index<len(sub['rows']):result[(item['id'],sub['name'],index)]=(item,sub,index)
    return list(result.values())


def remove_rows(project,references):
    rows=selected_rows(project,references)
    empty_container=any(ref.get('row') is None and ref.get('folder') is None and any(item['id']==ref.get('dataset') and (ref.get('sub') is None or any(sub['name']==ref['sub'] for sub in item['state'].get('subprojects',[]))) for item in active_projects(project)) for ref in references)
    if not rows and not empty_container:raise ValueError('请选择要移除的数据项目、子项目或数据记录。')
    checkpoint(project,'移除数据记录');grouped={}
    for item,sub,index in rows:grouped.setdefault((item['id'],sub['name']),set()).add(index)
    for (identifier,name),indexes in grouped.items():
        item=next(item for item in project.peak_projects if item['id']==identifier);sub=next(sub for sub in item['state']['subprojects'] if sub['name']==name)
        old=copy.deepcopy(sub.get('provenance',[]));sub['rows']=[row for index,row in enumerate(sub['rows']) if index not in indexes]
        sub['provenance']=[origin for index,origin in enumerate(old) if index not in indexes]
    for ref in references:
        if ref.get('sub') is None:
            next(item for item in project.peak_projects if item['id']==ref['dataset'])['archived']=True
        elif ref.get('row') is None and ref.get('folder') is None:
            item=next(item for item in project.peak_projects if item['id']==ref['dataset']);item['state']['subprojects']=[sub for sub in item['state']['subprojects'] if sub['name']!=ref['sub']]
    current=project.dioptas.get('data_project_id');available=active_projects(project)
    if any(item['id']==current for item in available):activate(project,current)
    elif available:activate(project,available[0]['id'])
    else:project.dioptas={}
    project.record('移除峰数据记录',count=len(rows),references=references);return len(rows)


def rename(project,ref,name):
    name=name.strip()
    if not name:raise ValueError('名称不能为空。')
    item=next(item for item in active_projects(project) if item['id']==ref['dataset'])
    if ref.get('sub') is not None and ref.get('folder') is None and ref.get('row') is None:
        if any(s.get('display_name',s['name'])==name and s['name']!=ref['sub'] for s in item['state']['subprojects']):raise ValueError('已有同名子项目。')
    checkpoint(project,'重命名数据项目')
    if ref.get('sub') is None:item['name']=name
    else:
        sub=next(sub for sub in item['state']['subprojects'] if sub['name']==ref['sub'])
        if ref.get('folder') is not None:sub.setdefault('folder_aliases',{})[ref['folder']]=name
        elif ref.get('row') is not None:sub['rows'][ref['row']][0]=name
        else:
            sub['display_name']=name
    if project.dioptas.get('data_project_id')==item['id']:activate(project,item['id'])
    project.record('重命名峰数据条目',reference=ref,name=name)


def new_data_project(project,name,x_label='实验条件',unit=''):
    if not name.strip():raise ValueError('数据项目名称不能为空。')
    checkpoint(project,'新建数据项目');identifier=uid();state=dict(kind='manual',root='',data_project_id=identifier,data_type='other',target='峰位峰宽汇总',subprojects=[],mapping={},project_names=[],x_label=x_label,x_unit=unit,intensity_filter={})
    item=dict(id=identifier,name=name.strip(),kind='manual',created=now(),state=state);project.peak_projects.append(item);activate(project,identifier);project.record('新建峰数据项目',id=identifier,name=name);return item


def add_rows(project,target_id,references,target_sub=None):
    selected=selected_rows(project,references)
    if not selected:raise ValueError('没有选择要添加的数据。')
    destination=next(item for item in active_projects(project) if item['id']==target_id);new=copy.deepcopy(destination['state'])
    for item,sub,index in selected:
        unit=item['state'].get('x_unit','');x=item['state'].get('mapping',{}).get(sub['name'])
        if unit!=new.get('x_unit',''):raise ValueError('来源与目标 X 单位不一致，请先统一单位，或在另一个数据项目中比较。')
        name=target_sub or sub['name'];existing=next((s for s in new['subprojects'] if s['name']==name),None)
        if existing and new.get('mapping',{}).get(name)!=x:
            if target_sub:raise ValueError('该子项目的 X 与来源不同；请选择“按来源子项目加入”，避免混淆压力 / 温度。')
            base=name;number=2
            while any(s['name']==name for s in new['subprojects']):name=base+'_'+str(number);number+=1
            existing=None
        filtered=filtered_subproject(sub,item['state'].get('intensity_filter'))[1]
        origin=copy.deepcopy(sub.get('provenance',[{}]*len(sub['rows']))[index]) if index<len(sub.get('provenance',[])) else {}
        origin.update(source_dataset_id=item['id'],source_dataset_name=item['name'],source_subproject=sub['name'],record_uid=uid())
        source=next((file for file in sub.get('source_files',[]) if file.get('path')==origin.get('source')),{});origin.setdefault('source_sha256',source.get('sha256'))
        rowtable=dict(columns=sub['columns'],rows=[copy.deepcopy(filtered[index])],path=origin.get('source'))
        if existing:
            old_provenance=[copy.deepcopy(existing.get('provenance',[])[i]) if i<len(existing.get('provenance',[])) else {} for i in range(len(existing['rows']))]
            columns,rows,_=align_rows([existing,rowtable]);existing.update(columns=columns,rows=rows,provenance=old_provenance+[origin])
        else:
            existing=dict(name=name,columns=copy.deepcopy(sub['columns']),rows=copy.deepcopy(rowtable['rows']),provenance=[origin],source_files=[]);new['subprojects'].append(existing)
            for field in ('display_name','folder_aliases'):
                if field in sub:existing[field]=copy.deepcopy(sub[field])
            new.setdefault('mapping',{})[name]=x;new.setdefault('project_names',[]).append(name)
    checkpoint(project,'跨项目添加记录');destination['state']=new;activate(project,target_id)
    project.record('跨项目添加峰数据',target=target_id,target_subproject=target_sub,count=len(selected),references=references);return len(selected)


def database_records(project,references=None,unfiltered=False):
    ensure_database(project);allowed=None
    if references is not None:allowed={(item['id'],sub['name'],index+1) for item,sub,index in selected_rows(project,references)}
    records=[]
    for item in active_projects(project):
        state=item['state']
        if unfiltered:state=dict(state,intensity_filter={})
        for row in dioptas_records(state):
            if allowed is not None and (item['id'],row['project'],row['source_row']) not in allowed:continue
            row.update(group=item['name'],data_project_id=item['id']);records.append(row)
    return records


def create_statistics_project(project,groups,point_visibility,name,x_label=None):
    from .statistical_groups import result_records
    from .dataio import safe_name
    records=result_records(groups,'mean',point_visibility)
    if not records:raise ValueError('请先勾选至少一个统计结果点。')
    units={r.get('unit','') for r in records}
    if len(units)>1:raise ValueError('结果的 X 单位不同，请分成不同的数据项目，或统一单位。')
    if not name.strip():raise ValueError('数据项目名称不能为空。')
    keys=list(dict.fromkeys(r['peak'] for r in records));subprojects=[];mapping={};by_sub={}
    for r in records:
        original=r.get('origin_project') or ('X_'+str(r['x']) if finite(r.get('x')) else '未设置X')
        key=(original,r.get('x'));sub=by_sub.get(key)
        if sub is None:
            base=safe_name(str(original));subname=base;number=2
            while subname in mapping:subname=base+'_'+str(number);number+=1
            columns=['图片名称']+[column for i in range(len(keys)) for column in ([prefix+str(i+1) for prefix in ('Peak','FWHM','Intensity','Area')]+[prefix+str(i+1)+'_SD' for prefix in ('Peak','FWHM','Intensity','Area')])]
            sub=dict(name=subname,display_name=str(original),columns=columns,rows=[],provenance=[],source_files=[]);subprojects.append(sub);by_sub[key]=sub;mapping[subname]=r.get('x')
        # Each statistical group remains a distinct row at the same pressure.
        rowkey=(r['group'],r.get('summary_bucket',r['project']))
        index=next((i for i,p in enumerate(sub['provenance']) if tuple(p.get('row_key',[]))==rowkey),None)
        if index is None:
            index=len(sub['rows']);sub['rows'].append([r['group']]+[None]*(len(sub['columns'])-1));sub['provenance'].append(dict(kind='statistics',record_uid=uid(),row_key=list(rowkey),statistics_result=r.get('result_id'),source_group=r['group']))
        offset=1+keys.index(r['peak'])*8
        sub['rows'][index][offset:offset+8]=[r.get(field) for field in ('center','fwhm','height','area','center_std','fwhm_std','height_std','area_std')]
    checkpoint(project,'统计结果建立数据项目');identifier=uid()
    state=dict(kind='statistics',data_project_id=identifier,root='',target='峰位峰宽汇总',data_type='other',subprojects=subprojects,project_names=list(mapping),mapping=mapping,x_label=x_label or project.dioptas.get('x_label') or project.settings.get('sequence_label','实验条件'),x_unit=next(iter(units)),intensity_filter={},report=[],statistics_sources=copy.deepcopy(groups),peak_names=keys)
    item=dict(id=identifier,name=name.strip(),kind='statistics',created=now(),state=state);project.peak_projects.append(item);activate(project,identifier)
    project.record('统计结果创建峰数据项目',data_project_id=identifier,name=name,statistical_groups=[g['id'] for g in groups if g.get('enabled',True)])
    return item
