from __future__ import annotations

import csv
import copy
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .core import Spectrum, json_ready


def natural_key(value):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r'(\d+)', str(value))]


def numbers(text):
    result = [float(v) for v in re.split(r'[,，;；\s]+', text.strip()) if v]
    if not np.all(np.isfinite(result)):
        raise ValueError('数值必须是有限数。')
    return result


def read_table(path, sheet=0):
    path = Path(path)
    if path.suffix.lower() in ('.xlsx', '.xlsm'):
        frame = pd.read_excel(path, sheet_name=sheet, header=None, engine='openpyxl')
    else:
        data = path.read_bytes()
        text = None
        for encoding in ('utf-8-sig', 'utf-16', 'gb18030'):
            try:
                text = data.decode(encoding)
                break
            except UnicodeError:
                continue
        if text is None:
            raise ValueError('无法识别文本编码，请另存为 UTF-8。')
        lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#',';','//'))]
        sample = '\n'.join(lines[:30])
        delimiter = '\t' if '\t' in sample else ',' if ',' in sample else ';' if ';' in sample else None
        rows = list(csv.reader(lines, delimiter=delimiter)) if delimiter else [re.split(r'\s+', line.strip()) for line in lines]
        if not rows:
            raise ValueError('文件中没有数据。')
        frame = pd.DataFrame(rows)
    numeric = frame.apply(pd.to_numeric, errors='coerce')
    numeric_rows = np.flatnonzero((numeric.notna().sum(axis=1) >= 2).to_numpy())
    if not len(numeric_rows) or frame.shape[1] < 2:
        raise ValueError('至少需要两列数值；支持空格、逗号、Tab 分隔文本或 XLSX。')
    first = int(numeric_rows[0])
    labels = [f'列 {i+1}' for i in range(frame.shape[1])]
    if first > 0:
        for i, value in enumerate(frame.iloc[first-1]):
            if pd.notna(value) and str(value).strip():
                labels[i] = str(value).strip()
    result = numeric.iloc[first:].copy()
    result.columns = labels
    return result.reset_index(drop=True)


def import_spectra(path, frame, xcol=0, ycols=None, paired=False, duplicate='error', sheet=0):
    path = Path(path)
    ycols = list(range(1, frame.shape[1])) if ycols is None else list(ycols)
    pairs = [(i, i+1) for i in range(0, frame.shape[1]-1, 2)] if paired else [(xcol, i) for i in ycols if i != xcol]
    if paired and frame.shape[1] % 2:
        raise ValueError('成对 XY 导入需要偶数列；请切换共用 X 模式并明确选择列。')
    source_key = hashlib.sha256(path.read_bytes()).hexdigest() + path.suffix.lower()
    spectra, reports = [], []
    for xc, yc in pairs:
        raw_x, raw_y = frame.iloc[:, xc].to_numpy(float), frame.iloc[:, yc].to_numpy(float)
        good = np.isfinite(raw_x) & np.isfinite(raw_y)
        x, y = raw_x[good], raw_y[good]
        if len(x) < 3:
            reports.append(f'{frame.columns[yc]}：有效点不足，未导入。')
            continue
        order = np.argsort(x, kind='stable')
        x, y = x[order], y[order]
        unique, inverse, count = np.unique(x, return_inverse=True, return_counts=True)
        repeats = int(len(x)-len(unique))
        if repeats:
            if duplicate == 'error':
                raise ValueError(f'{path.name} / {frame.columns[yc]} 有 {repeats} 个重复 X；请明确选择均值合并。')
            y = np.bincount(inverse, weights=y)/count
            x = unique
        name = path.stem if len(pairs) == 1 else f'{path.stem} · {frame.columns[yc]}'
        meta = dict(source_file=path.name, source_key=source_key, sheet=sheet, x_column=str(frame.columns[xc]),
                    y_column=str(frame.columns[yc]), removed_invalid=int((~good).sum()), duplicates_merged=repeats,
                    sequence_value=None, sequence_unit='')
        sp = Spectrum.create(name, x, y, meta)
        sp.steps[0].params = dict(import_metadata=copy.deepcopy(meta), sorted_x=True, duplicate_policy=duplicate)
        spectra.append(sp)
        reports.append(f'{name}：{len(x)} 点；跳过非数值/缺失 {int((~good).sum())} 行；合并重复 X {repeats} 个。')
    if not spectra:
        raise ValueError('所选列没有可导入的曲线。')
    return spectra, reports


def safe_name(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip('. ')[:100] or 'spectrum'


def export_project(project, destination, include_history=True, export_all=True, columns=None, track_ids=None, reviewed_only=True):
    """The caller provides a new directory, so existing exports are never overwritten."""
    dest = Path(destination)
    dest.mkdir(parents=True, exist_ok=False)
    export_track_columns(project,dest,columns,track_ids,reviewed_only)
    if not export_all:
        return dest
    wide, summary = {}, []
    active = project.active_spectra()
    active_ids = {s.id for s in active}
    for i, sp in enumerate(active, 1):
        prefix = f'{i:03d}_{safe_name(project.group_name(sp))}_{safe_name(sp.name)}'
        wide[prefix+'_X'] = pd.Series(sp.data.x)
        wide[prefix+'_Y'] = pd.Series(sp.data.y)
        pd.DataFrame({'X':sp.data.x, 'Y':sp.data.y}).to_csv(dest/(prefix+'.csv'), index=False, encoding='utf-8-sig')
        if include_history:
            folder = dest/'全部步骤'/prefix
            folder.mkdir(parents=True)
            for j, step in enumerate(sp.steps):
                pd.DataFrame({'X':step.x, 'Y':step.y}).to_csv(folder/f'{j:03d}_{safe_name(step.label)}.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(wide).to_csv(dest/'当前数据_独立XY分列.csv', index=False, encoding='utf-8-sig')
    for i, fit in enumerate(project.fits, 1):
        if fit['spectrum_id'] not in active_ids:
            continue
        sp = project.spectrum(fit['spectrum_id'])
        data = {k:fit[k] for k in ('x','y','fitted','baseline','residual')}
        for key in ('manual_baseline','input_before_subtraction','total_fit_on_input'):
            if key in fit:data[key]=fit[key]
        for j, component in enumerate(fit['components'], 1):
            data[f'peak_{j}'] = component
        pd.DataFrame(data).to_csv(dest/f'fit_{i:03d}_{safe_name(sp.name)}.csv', index=False, encoding='utf-8-sig')
        for peak in fit['peaks']:
            summary.append(dict(group=project.group_name(sp), spectrum=sp.name, fit_id=fit['id'], step_id=fit['step_id'], current_step=sp.data.id,
                                stale=fit['step_id'] != sp.data.id, model=fit['model'], rmse=fit['rmse'], r2=fit['r2'], **peak))
    if summary:
        pd.DataFrame(summary).to_csv(dest/'拟合参数_全部记录.csv', index=False, encoding='utf-8-sig')
    for i, track in enumerate(project.tracks, 1):
        rows = []
        scope = track.get('order', [s.id for s in active])
        for seq, sid in enumerate(scope, 1):
            if sid not in active_ids:
                continue
            sp = project.spectrum(sid)
            entry = track['points'].get(sp.id, {})
            rows.append(dict(sequence=seq, group=project.group_name(sp), spectrum=sp.name, sequence_value=sp.metadata.get('sequence_value'),
                             sequence_unit=sp.metadata.get('sequence_unit',''), x=entry.get('x'), y=entry.get('y'),
                             status=entry.get('status','未追踪'), confidence=entry.get('confidence'),
                             source_step=entry.get('step_id'), stale=bool(entry and entry.get('step_id') != sp.data.id)))
        pd.DataFrame(rows).to_csv(dest/f'track_{i:02d}_{safe_name(track["name"])}.csv', index=False, encoding='utf-8-sig')
        from .tracking_data import result_rows
        sequence, _ = result_rows(project, track, reviewed_only=True)
        pd.DataFrame(sequence, columns=['谱线名称', '峰位 X']).to_csv(
            dest/f'track_{i:02d}_{safe_name(track["name"])}_名称与峰位.csv',
            index=False, encoding='utf-8-sig', na_rep='')
    for i, analysis in enumerate(project.analyses, 1):
        if analysis['kind'] == 'result_analysis':
            from .analysis_dialog import export_analysis
            export_analysis(analysis,dest,prefix=f'analysis_{i:02d}_')
        elif analysis['kind'] == 'PV':
            pd.DataFrame({k:analysis[k] for k in ('volume','pressure','fitted','residual')}).to_csv(dest/f'PV_{i:02d}_数据.csv', index=False, encoding='utf-8-sig')
            pd.DataFrame({'V':analysis['curve_v'], 'P':analysis['curve_p']}).to_csv(dest/f'PV_{i:02d}_拟合曲线.csv', index=False, encoding='utf-8-sig')
        else:
            pd.DataFrame({k:analysis[k] for k in ('x','y','fitted','residual')}).to_csv(dest/f'curve_{i:02d}.csv', index=False, encoding='utf-8-sig')
    for i,shared in enumerate(project.tables,1):
        pd.DataFrame(shared['rows'],columns=shared['columns']).to_csv(dest/f'table_{i:02d}_{safe_name(shared["name"])}.csv',index=False,encoding='utf-8-sig')
    from .dioptas_data import master_table,filtered_subproject
    for i,item in enumerate(project.peak_projects,1):
        if item.get('archived'):continue
        folder=dest/f'peak_project_{i:02d}_{safe_name(item["name"])}';folder.mkdir();columns,rows=master_table(item['state'])
        pd.DataFrame(rows,columns=columns).to_csv(folder/'项目峰位峰宽汇总.csv',index=False,encoding='utf-8-sig')
        for j,sub in enumerate(item['state'].get('subprojects',[]),1):
            columns,rows,_=filtered_subproject(sub,item['state'].get('intensity_filter'));pd.DataFrame(rows,columns=columns).to_csv(folder/f'{j:03d}_{safe_name(sub.get("display_name",sub["name"]))}_子项目.csv',index=False,encoding='utf-8-sig')
    manifest = dict(version='1.0.0', project_id=project.id, groups=project.groups, audit=project.audit,tables=project.tables,peak_projects=project.peak_projects,dioptas=project.dioptas,
                    spectra=[dict(id=s.id,name=s.name,current=s.data.id,metadata=s.metadata,
                                  steps=[dict(id=t.id,parent=t.parent,label=t.label,params=t.params,created=t.created) for t in s.steps]) for s in project.spectra],
                    fits=project.fits, tracks=project.tracks, analyses=project.analyses, style=project.style, settings=project.settings)
    (dest/'处理记录.json').write_text(json.dumps(json_ready(manifest), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    return dest


def export_track_columns(project,dest,columns=None,track_ids=None,reviewed_only=True):
    columns=columns or dict(original=True,condition=True,group=True,name=True)
    tracks=[tr for tr in project.tracks if track_ids is None or tr['id'] in track_ids]
    active=project.active_spectra()
    wide={}
    if columns.get('original'):wide['原始文件名']=[s.metadata.get('source_file',s.name) for s in active]
    if columns.get('condition'):
        label=project.settings.get('sequence_label','实验条件')
        units={s.metadata.get('sequence_unit','') for s in active}
        if len(units)==1 and next(iter(units)):label+=' ('+next(iter(units))+')'
        wide[label]=[s.metadata.get('sequence_value') for s in active]
        if len(units)>1:wide['实验条件单位']=[s.metadata.get('sequence_unit','') for s in active]
    if columns.get('group'):wide['组名']=[project.group_name(s) for s in active]
    if columns.get('name'):wide['谱名']=[s.name for s in active]
    states={}
    for i,tr in enumerate(tracks,1):
        label=f'{i:02d}_{tr["name"]}'
        values,statuses=[],[]
        for s in active:
            p=tr['points'].get(s.id,{})
            stale=bool(p and p.get('step_id')!=s.data.id)
            valid=not stale and (not reviewed_only or p.get('status') in ('人工确认','已确认'))
            values.append(p.get('x') if valid else None)
            statuses.append('需复核：数据版本已改变' if stale else p.get('status','未追踪'))
        wide[label]=values;states[label]=statuses
    if wide:
        pd.DataFrame(wide).to_csv(Path(dest)/'峰位序列_按轨迹分列.csv',index=False,encoding='utf-8-sig')
        with pd.ExcelWriter(Path(dest)/'峰位序列.xlsx',engine='openpyxl') as writer:
            pd.DataFrame(wide).to_excel(writer,sheet_name='峰位列',index=False)
            if states:pd.DataFrame(states).to_excel(writer,sheet_name='逐点审核状态',index=False)
    if states:
        pd.DataFrame(states).to_csv(Path(dest)/'峰位序列_审核状态_同序行.csv',index=False,encoding='utf-8-sig')
