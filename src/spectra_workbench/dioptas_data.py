"""Dioptas fitted-CSV aggregation, preserving rows, column order and provenance."""
from __future__ import annotations
import copy
import csv
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd
from .core import now,uid,json_ready
from .dataio import natural_key

FOLDER_FILTER_MODES=(('all','全部拟合文件夹'),('digits','名称为纯数字'),('ends_digit','名称以数字结尾'),
                     ('prefix','指定名称开头'),('suffix','指定名称后缀'),
                     ('glob','通配符（完整名称）'),('regex','正则表达式（完整名称）'))

def normalize_folder_filter(value=None):
    value=value or {}
    if value.get('mode')=='b0digit':value=dict(value,mode='regex',pattern='B0[0-9]')
    mode=value.get('mode','all')
    if mode not in dict(FOLDER_FILTER_MODES):raise ValueError('未知拟合文件夹筛选方式。')
    result=dict(mode=mode,pattern=str(value.get('pattern','')).strip(),
                exclude=str(value.get('exclude','')).strip(),
                case_sensitive=bool(value.get('case_sensitive',False)),
                recursive=bool(value.get('recursive',False)))
    if mode in ('prefix','suffix','glob','regex') and not result['pattern']:
        raise ValueError('请填写文件夹筛选规则。')
    # Patterns match a single basename, never a path. Regex backslashes remain valid.
    if mode=='regex':
        try:re.compile(result['pattern'],0 if result['case_sensitive'] else re.I)
        except re.error as e:raise ValueError(f'文件夹正则表达式无效：{e}') from e
    return result

def folder_matches(name,rule):
    rule=normalize_folder_filter(rule)
    candidate=name if rule['case_sensitive'] else name.casefold()
    pattern=rule['pattern'] if rule['case_sensitive'] else rule['pattern'].casefold()
    exclude=rule['exclude'] if rule['case_sensitive'] else rule['exclude'].casefold()
    if exclude and fnmatch.fnmatchcase(candidate,exclude):return False,'命中排除通配符'
    mode=rule['mode']
    if mode=='all':matched=True
    elif mode=='digits':matched=bool(re.fullmatch(r'[0-9]+',name))
    elif mode=='b0digit':matched=bool(re.fullmatch(r'B0[0-9]',name,0 if rule['case_sensitive'] else re.I))
    elif mode=='ends_digit':matched=bool(re.search(r'[0-9]$',name))
    elif mode=='prefix':matched=candidate.startswith(pattern)
    elif mode=='suffix':matched=candidate.endswith(pattern)
    elif mode=='glob':matched=fnmatch.fnmatchcase(candidate,pattern)
    else:matched=bool(re.fullmatch(rule['pattern'],name,0 if rule['case_sensitive'] else re.I))
    return matched,('符合名称规则' if matched else '不符合名称规则')

def _target_name(target):
    target=target.strip()
    if target.lower().endswith('.csv'):target=target[:-4]
    if not target or any(c in target for c in '\\/:*?"<>|'):raise ValueError('汇总文件名不能包含路径或特殊字符。')
    return target

def discover_fit_folders(root,target='峰位峰宽汇总',folder_filter=None,progress=None,cancelled=None):
    """Enumerate root/project/FIT; only FIT's basename controls inclusion of its subtree."""
    root=Path(root)
    if not root.is_dir():raise ValueError('母文件夹不存在或不可读取。')
    target=_target_name(target);rule=normalize_folder_filter(folder_filter)
    projects=sorted([p for p in root.iterdir() if p.is_dir() and not p.is_symlink()],key=lambda p:natural_key(p.name))
    entries=[];errors=[]
    def check_cancel():
        if cancelled and cancelled():raise InterruptedError('扫描已取消；原有汇总与对应表保持不变。')
    for i,sub in enumerate(projects):
        check_cancel()
        try:folders=sorted([p for p in sub.iterdir() if p.is_dir()],key=lambda p:natural_key(p.name))
        except OSError as e:
            errors.append(dict(project=sub.name,path=sub.name,status='跳过',reason=str(e)))
            if progress:progress(i+1,len(projects),sub.name)
            continue
        for fit in folders:
            check_cancel()
            if fit.is_symlink() or fit.name.startswith('.'):
                included,reason=False,'隐藏文件夹或目录链接不纳入'
            else:included,reason=folder_matches(fit.name,rule)
            entry=dict(project=sub.name,folder=fit.name,path=str(fit.relative_to(root)),included=included,reason=reason,files=[])
            if included:
                def on_error(e):
                    errors.append(dict(project=sub.name,path=str(fit.relative_to(root)),status='跳过',reason=str(e)))
                if rule['recursive']:
                    for directory,dirs,files in os.walk(fit,onerror=on_error):
                        check_cancel()
                        dirs[:]=sorted([d for d in dirs if not d.startswith('.') and not (Path(directory)/d).is_symlink()],key=natural_key)
                        entry['files'].extend(str((Path(directory)/name).relative_to(root)) for name in files if name.lower()==(target+'.csv').lower() and not (Path(directory)/name).is_symlink())
                else:
                    try:entry['files']=[str(p.relative_to(root)) for p in fit.iterdir() if p.is_file() and not p.is_symlink() and p.name.lower()==(target+'.csv').lower()]
                    except OSError as e:on_error(e)
                entry['files'].sort(key=natural_key)
            entries.append(entry)
        if progress:progress(i+1,len(projects),sub.name)
    return dict(root=str(root),target=target,folder_filter=rule,project_names=[p.name for p in projects],folders=entries,report=errors)

def load_summary(path):
    path=Path(path);raw=path.read_bytes();text=None
    for enc in ('utf-8-sig','gb18030','utf-16'):
        try:text=raw.decode(enc);break
        except UnicodeError:continue
    if text is None:raise ValueError('无法识别 CSV 编码。')
    parsed=list(csv.reader(io.StringIO(text)))
    parsed=[row for row in parsed if any(cell.strip() for cell in row)]
    if len(parsed)<2 or len(parsed[0])<2:raise ValueError('没有表头或有效数据行。')
    headers=[v.strip() for v in parsed[0]]
    if len(set(headers))!=len(headers) or any(not h for h in headers):raise ValueError('列名为空或重复。')
    peak_columns=[i for i,h in enumerate(headers) if re.fullmatch(r'(?:Peak|Center|峰位)\s*_?\d*',h,re.I)]
    if not peak_columns:raise ValueError('缺少 Peak1/Center/峰位 等峰位列。')
    rows=[];rejected=[]
    for lineno,row in enumerate(parsed[1:],2):
        reason=None
        if len(row)!=len(headers):reason='列数与表头不一致'
        elif not row[0].strip():reason='首列图片名称为空'
        else:
            values=[row[0].strip()]
            for i,cell in enumerate(row[1:],1):
                if not cell.strip():values.append(None);continue
                try:
                    number=float(cell)
                    if not np.isfinite(number):raise ValueError()
                    if re.match(r'FWHM|HWHM|峰宽',headers[i],re.I) and number<0:raise ValueError()
                    values.append(number)
                except ValueError:
                    reason=f'{headers[i]} 不是有效数值/峰宽为负';break
            if reason is None and not any(values[i] is not None for i in peak_columns):reason='全部峰位为空'
        if reason:rejected.append(dict(line=lineno,reason=reason))
        else:rows.append(values)
    if not rows:raise ValueError(f'无有效数据行（拒绝 {len(rejected)} 行）。')
    return dict(columns=headers,rows=rows,rejected=rejected,sha256=hashlib.sha256(raw).hexdigest(),raw_csv=text)

def align_rows(tables):
    columns=[]
    for t in tables:
        for h in t['columns'][1:]:
            if h not in columns:columns.append(h)
    first=tables[0]['columns'][0] if tables else '图片名称'
    rows=[];provenance=[]
    for t in tables:
        indexes={h:i for i,h in enumerate(t['columns'])}
        for i,row in enumerate(t['rows']):
            rows.append([row[0]]+[row[indexes[h]] if h in indexes else None for h in columns])
            provenance.append(dict(source=t.get('path'),source_row=i+1))
    return [first]+columns,rows,provenance

def normalize_intensity_filter(value=None):
    value=value or {}
    enabled=bool(value.get('enabled',False));comparison=value.get('comparison','gt')
    if comparison not in ('gt','ge','lt','le','between','outside'):raise ValueError('未知峰强比较方式。')
    try:
        threshold=float(value.get('threshold',0.));upper=float(value.get('upper',max(threshold,100.)))
    except (ValueError,TypeError):raise ValueError('峰强阈值必须为有限数值。')
    if not np.isfinite([threshold,upper]).all():raise ValueError('峰强阈值必须为有限数值。')
    if enabled and comparison in ('between','outside') and threshold>upper:raise ValueError('峰强下限不能大于上限。')
    return dict(enabled=enabled,comparison=comparison,threshold=threshold,upper=upper)


def intensity_matches(value,rule):
    if value is None:return False
    try:value=float(value)
    except (ValueError,TypeError):return False
    if not np.isfinite(value):return False
    a,b=rule['threshold'],rule['upper'];mode=rule['comparison']
    return {'gt':lambda:value>a,'ge':lambda:value>=a,'lt':lambda:value<a,'le':lambda:value<=a,
            'between':lambda:a<=value<=b,'outside':lambda:value<a or value>b}[mode]()

def filtered_subproject(sub,settings=None):
    """Mask each rejected peak's associated fields; retain raw rows, row order and columns."""
    rule=normalize_intensity_filter(settings);columns=list(sub['columns']);rows=copy.deepcopy(sub['rows'])
    stats=dict(kept=0,rejected=0,missing_intensity=0)
    if not rule['enabled']:return columns,rows,stats
    groups={}
    for i,name in enumerate(columns[1:],1):
        match=re.fullmatch(r'(Peak|Center|FWHM|HWHM|Width|Intensity|Height|Amplitude|Area|峰位|峰宽|峰强|峰高|强度|面积)\s*_?(\d*)(?:(?:_|\s+)(?:SE|SD|ERR|ERROR|STD|STDERR|误差|标准差))?',name,re.I)
        if not match:continue
        kind,number=match.group(1).casefold(),match.group(2)
        key=str(int(number)) if number else ''
        group=groups.setdefault(key,dict(fields=[],centers=[],intensities=[]));group['fields'].append(i)
        plain=bool(re.fullmatch(r'(?:Peak|Center|峰位)\s*_?\d*',name,re.I))
        if plain:group['centers'].append(i)
        if re.fullmatch(r'(?:Intensity|Height|峰强|峰高|强度)\s*_?\d*',name,re.I):
            group['intensities'].append((0 if kind=='intensity' else 1,i))
    for row in rows:
        for group in groups.values():
            if not group['centers'] or not any(row[i] is not None for i in group['fields']):continue
            index=min(group['intensities'])[1] if group['intensities'] else None
            try:value=float(row[index]) if index is not None and row[index] is not None else float('nan')
            except (ValueError,TypeError):value=float('nan')
            missing=not np.isfinite(value)
            keep=not missing and intensity_matches(value,rule)
            if keep:stats['kept']+=1
            else:
                stats['rejected']+=1;stats['missing_intensity']+=int(missing)
                for i in group['fields']:row[i]=None
    return columns,rows,stats

def intensity_filter_stats(state):
    total=dict(kept=0,rejected=0,missing_intensity=0)
    for sub in state.get('subprojects',[]):
        _,_,stats=filtered_subproject(sub,state.get('intensity_filter'))
        for key in total:total[key]+=stats[key]
    return total

def scan_dioptas(root,target='峰位峰宽汇总',previous=None,progress=None,cancelled=None,folder_filter=None):
    root=Path(root)
    if not root.is_dir():raise ValueError('母文件夹不存在或不可读取。')
    previous=previous or {}
    plan=discover_fit_folders(root,target,folder_filter if folder_filter is not None else previous.get('folder_filter'),progress,cancelled)
    target=plan['target'];rule=plan['folder_filter'];subdirs=[root/name for name in plan['project_names']]
    allow_fallback=rule['mode']=='all' and not rule['exclude'] and rule['recursive']
    state=dict(root=str(root),target=target,data_type=previous.get('data_type','dioptas'),scanned_at=now(),folder_filter=rule,folder_preview=plan['folders'],project_names=plan['project_names'],subprojects=[],report=plan['report'],mapping=copy.deepcopy(previous.get('mapping',{})),
               x_label=previous.get('x_label','压力'),x_unit=previous.get('x_unit','GPa'),plot=copy.deepcopy(previous.get('plot',{})),intensity_filter=normalize_intensity_filter(previous.get('intensity_filter')),history=copy.deepcopy(previous.get('history',[])))
    if previous.get('subprojects'):
        state['history'].append({k:copy.deepcopy(previous[k]) for k in ('root','target','data_type','scanned_at','subprojects','report','mapping','x_label','x_unit','plot','folder_filter','folder_preview','intensity_filter') if k in previous})
    for index,sub in enumerate(subdirs):
        if cancelled and cancelled():raise InterruptedError('扫描已取消；原有汇总与对应表保持不变。')
        state['mapping'].setdefault(sub.name,None)
        paths=[]
        for entry in plan['folders']:
            if entry['project']!=sub.name:continue
            paths.extend(root/name for name in entry['files'])
            if not entry['included'] or not entry['files']:
                state['report'].append(dict(project=sub.name,path=entry['path'],status='文件夹排除' if not entry['included'] else '无匹配 CSV',reason=entry['reason']))
        tables=[]
        for path in sorted(paths,key=lambda p:natural_key(str(p.relative_to(sub)))):
            if cancelled and cancelled():raise InterruptedError('扫描已取消；原有汇总与对应表保持不变。')
            try:
                table=load_summary(path);table['path']=str(path.relative_to(root));tables.append(table)
                state['report'].append(dict(project=sub.name,path=table['path'],status='有效',rows=len(table['rows']),rejected=table['rejected']))
            except (OSError,ValueError) as e:
                state['report'].append(dict(project=sub.name,path=str(path.relative_to(root)),status='跳过',reason=str(e)))
        # Include already-existing valid subproject summaries even if their fit inputs are unavailable.
        if not tables:
            existing=sub/(sub.name+'_子项目峰位峰宽汇总.csv')
            if existing.exists() and not allow_fallback:
                state['report'].append(dict(project=sub.name,path=str(existing.relative_to(root)),status='不复用已有子项目汇总',reason='当前筛选范围无法从旧汇总验证，避免重新混入已排除文件夹的数据。'))
            if existing.exists() and allow_fallback:
                try:
                    table=load_summary(existing);table['path']=str(existing.relative_to(root));tables.append(table)
                    state['report'].append(dict(project=sub.name,path=table['path'],status='使用已有子项目汇总',rows=len(table['rows']),rejected=table['rejected']))
                except (ValueError,OSError) as e:state['report'].append(dict(project=sub.name,path=str(existing.relative_to(root)),status='跳过',reason=str(e)))
        if tables:
            columns,rows,provenance=align_rows(tables)
            item=dict(name=sub.name,columns=columns,rows=rows,provenance=provenance,source_files=tables)
            old=next((s for s in previous.get('subprojects',[]) if s['name']==sub.name),{})
            for key in ('display_name','folder_aliases'):
                if key in old:item[key]=copy.deepcopy(old[key])
            state['subprojects'].append(item)
        if progress:progress(index+1,len(subdirs),sub.name)
    return state

def master_table(state):
    columns=[]
    for sub in state.get('subprojects',[]):
        for name in sub['columns'][1:]:
            if name not in columns:columns.append(name)
    x_label=state.get('x_label','X').strip() or 'X'
    if state.get('x_unit'):x_label+=f' ({state["x_unit"]})'
    if x_label in columns or x_label=='项目名称':raise ValueError('X 列名与已有测量列重名，请更改横轴列名。')
    rows=[]
    for sub in state.get('subprojects',[]):
        indexes={h:i for i,h in enumerate(sub['columns'])}
        value=state.get('mapping',{}).get(sub['name'])
        _,filtered,_=filtered_subproject(sub,state.get('intensity_filter'))
        for source in filtered:
            rows.append([sub['name'],value]+[source[indexes[h]] if h in indexes else None for h in columns])
    return ['项目名称',x_label]+columns,rows

def output_plan(state,root=None):
    root=Path(root or state['root']).resolve()
    outputs=[]
    for sub in state.get('subprojects',[]):
        # Names come from directory enumeration, but validate archives as well.
        if Path(sub['name']).name!=sub['name'] or sub['name'] in ('','.','..'):raise ValueError('无效子项目名称。')
        path=(root/sub['name']/(sub['name']+'_子项目峰位峰宽汇总.csv')).resolve()
        if not path.is_relative_to(root):raise ValueError('输出路径超出母目录。')
        columns,rows,_=filtered_subproject(sub,state.get('intensity_filter'))
        outputs.append((path,columns,rows))
    cols,rows=master_table(state)
    if not rows:raise ValueError('没有有效子项目数据可输出。')
    outputs.append((root/'项目峰位峰宽汇总.csv',cols,rows))
    return outputs

def write_summaries(state,root=None):
    outputs=output_plan(state,root);prepared=[];written=[];backup_files=[]
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uid()[:6]
    try:
        for path,columns,rows in outputs:
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_name(path.name+'.'+stamp+'.tmp')
            pd.DataFrame(rows,columns=columns).to_csv(tmp,index=False,encoding='utf-8-sig')
            prepared.append((tmp,path))
        for tmp,path in prepared:
            backup=None
            if path.exists():
                backup=path.with_name(path.name+'.'+stamp+'.bak');shutil.copy2(path,backup);backup_files.append(backup)
            os.replace(tmp,path);written.append((path,backup))
    except Exception:
        # A failed multi-file write rolls back only files written by this call.
        for path,backup in reversed(written):
            if backup and backup.exists():shutil.copy2(backup,path)
            elif path.exists():path.unlink()
        raise
    finally:
        for tmp,path in prepared:
            if tmp.exists():tmp.unlink()
    return dict(paths=[str(p) for p,_,_ in outputs],backups=[str(p) for p in backup_files],rows=len(outputs[-1][2]),missing_x=[s['name'] for s in state['subprojects'] if state.get('mapping',{}).get(s['name']) is None],intensity_filter=normalize_intensity_filter(state.get('intensity_filter')),intensity_counts=intensity_filter_stats(state))

def save_bundle(state,path):
    Path(path).write_text(json.dumps(json_ready(state),ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
