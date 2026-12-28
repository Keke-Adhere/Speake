"""Auditable descriptive statistics and user-defined piecewise trends."""
import copy
import re
import numpy as np
from .dioptas_data import filtered_subproject

FIELDS={'center':'峰位','fwhm':'FWHM','height':'峰高 / 峰强','area':'峰面积'}
GROUPS={'project_peak':'项目/谱 + 峰','condition_peak':'组 + X 条件 + 峰',
        'group_peak':'组 + 峰','project_all':'项目/谱（合并峰）','all':'全部（合并峰）'}


def finite(value):
    try:return bool(np.isfinite(float(value)))
    except (ValueError,TypeError):return False


def fit_records(project,spectra):
    result=[]
    for sequence,sp in enumerate(spectra,1):
        fit=next((f for f in reversed(project.fits) if f['spectrum_id']==sp.id and f['step_id']==sp.data.id),None)
        if not fit:continue
        for peak in fit['peaks']:
            result.append(dict(group=project.group_name(sp),project=sp.name,peak=str(peak.get('track_id') or '峰'+str(peak['peak'])),
                               x=sp.metadata.get('sequence_value'),unit=sp.metadata.get('sequence_unit',''),sequence=sequence,
                               center=peak['center'],fwhm=peak['fwhm'],height=peak['height'],area=peak['area'],peak_number=peak['peak'],source=sp.id,fit_id=fit['id'],step_id=sp.data.id))
    return result


def track_records(project,spectra):
    active={s.id:s for s in spectra};result=[]
    for track in project.tracks:
        if not track.get('visible',True):continue
        for sequence,sid in enumerate(track['order'],1):
            sp=active.get(sid);point=track['points'].get(sid,{})
            if sp is None:continue
            reviewed=point.get('step_id')==sp.data.id and point.get('status') in ('人工确认','已确认')
            result.append(dict(group=project.group_name(sp),project=sp.name,peak=track['name'],x=sp.metadata.get('sequence_value'),
                               unit=sp.metadata.get('sequence_unit',''),sequence=sequence,center=point.get('x') if reviewed else None,
                               source=sid,step_id=sp.data.id,track_id=track['id']))
    return result


def dioptas_records(state):
    result=[]
    kinds={'peak':'center','center':'center','峰位':'center','fwhm':'fwhm','width':'fwhm','峰宽':'fwhm',
           'hwhm':'hwhm','intensity':'height','height':'height','峰高':'height','峰强':'height','强度':'height','area':'area','面积':'area'}
    for sequence,sub in enumerate(state.get('subprojects',[]),1):
        columns,rows,_=filtered_subproject(sub,state.get('intensity_filter'));peaks={}
        for i,column in enumerate(columns[1:],1):
            match=re.fullmatch(r'(Peak|Center|FWHM|HWHM|Width|Intensity|Height|Area|峰位|峰宽|峰高|峰强|强度|面积)\s*_?(\d*)',column,re.I)
            if match:
                kind=match[1].casefold();key=str(int(match[2])) if match[2] else '1'
                peaks.setdefault(key,{})[kinds[kind]]=i
        for row_index,row in enumerate(rows):
            provenance=sub.get('provenance',[]);origin=provenance[row_index] if row_index<len(provenance) else {}
            csv_path=(origin.get('source') or '').replace('\\','/');parts=csv_path.split('/')
            source_file=next((file for file in sub.get('source_files',[]) if file.get('path','').replace('\\','/')==csv_path),{})
            for key,indexes in peaks.items():
                if 'center' not in indexes:continue
                item=dict(group={'dioptas':'Dioptas','raman':'拉曼','other':'其他'}.get(state.get('data_type','dioptas'),'其他'),project=sub['name'],peak='峰'+key,x=state.get('mapping',{}).get(sub['name']),
                          unit=state.get('x_unit',''),sequence=sequence,source=row[0],source_row=row_index+1)
                item.update(folder=parts[1] if len(parts)>=3 else '统计结果' if origin.get('kind')=='statistics' else '未记录拟合文件夹',source_csv=csv_path,source_csv_row=origin.get('source_row'),source_version=origin.get('source_sha256',source_file.get('sha256')),source_dataset_id=origin.get('source_dataset_id'),data_project_id=state.get('data_project_id'))
                item['project_label']=sub.get('display_name',sub['name']);item['row_uid']=origin.get('record_uid')
                item['source_display']=(origin['source_dataset_name']+' / ' if origin.get('source_dataset_name') else '')+str(row[0])
                item['raw_folder']=item['folder'];item['folder']=sub.get('folder_aliases',{}).get(item['folder'],item['folder'])
                if state.get('peak_names') and int(key)<=len(state['peak_names']):item['peak']=state['peak_names'][int(key)-1]
                for field in FIELDS:item[field]=row[indexes[field]] if field in indexes else None
                if item['fwhm'] is None and 'hwhm' in indexes and finite(row[indexes['hwhm']]):item['fwhm']=2*float(row[indexes['hwhm']])
                result.append(item)
    return result


def statistics(records,weight=None,grouping='project_peak'):
    if weight is not None and weight not in FIELDS:raise ValueError('未知权重列。')
    if grouping not in GROUPS:raise ValueError('未知分组方式。')
    groups={}
    for record in records:
        g,p,k=record['group'],record['project'],record['peak']
        key={'project_peak':(g,p,k),'condition_peak':(g,record.get('x'),record.get('unit',''),k),
             'group_peak':(g,k),'project_all':(g,p),'all':('全部',)}[grouping]
        groups.setdefault(key,[]).append(record)
    output=[]
    for key,items in groups.items():
        x_values={float(r['x']) for r in items if finite(r.get('x'))}
        units={r.get('unit','') for r in items}
        label=' / '.join('空' if v is None else str(v) for v in key)
        for field in FIELDS:
            valid=[r for r in items if finite(r.get(field)) and (weight is None or (finite(r.get(weight)) and float(r[weight])>0))]
            values=np.array([float(r[field]) for r in valid]);weights=np.ones(len(valid)) if weight is None else np.array([float(r[weight]) for r in valid])
            row=dict(label=label,group=items[0]['group'],peak=items[0]['peak'] if grouping not in ('project_all','all') else '合并峰',
                     project=items[0]['project'] if len({r['project'] for r in items})==1 else '合并数据',source_projects=list(dict.fromkeys(r['project'] for r in items)),
                     field=field,count=len(valid),skipped=len(items)-len(valid),x=next(iter(x_values)) if len(units)==1 and len(x_values)==1 and all(finite(r.get('x')) for r in items) else None,
                     unit=next(iter(units)) if len(units)==1 else '',sequence=items[0].get('sequence'),weight=weight or 'equal')
            if len(valid):
                weights=weights/weights.max();weights/=weights.sum()
                mean=float(np.dot(weights,values))
                row.update(mean=mean,std=float(np.sqrt(np.dot(weights,(values-mean)**2))),minimum=float(values.min()),maximum=float(values.max()),effective_n=float(1/np.dot(weights,weights)),median=float(np.median(values)),q25=float(np.quantile(values,.25)),q75=float(np.quantile(values,.75)),sum=float(values.sum()))
            else:row.update(mean=None,std=None,minimum=None,maximum=None,effective_n=0,median=None,q25=None,q75=None,sum=None)
            row['quantile_method']='unweighted_linear_on_valid'
            output.append(row)
    return output


def statistics_records(rows):
    groups={}
    for row in rows:
        item=groups.setdefault(row['label'],dict(group=row['group'],project=row['label'],peak=row['peak'],x=row['x'],unit=row['unit'],sequence=row['sequence']))
        item[row['field']]=row['mean']
    return list(groups.values())


def trend(records,field='center',degree=1,breaks=(),x_mode='condition',xmin=None,xmax=None):
    if field not in (*FIELDS,'hwhm') or degree not in (1,2,3):raise ValueError('趋势支持峰参数的一至三阶多项式。')
    cuts=sorted(float(v) for v in breaks)
    if not np.isfinite(cuts).all() or len(set(cuts))!=len(cuts):raise ValueError('分段点须为互不重复的有限数值。')
    if xmin is not None and (not finite(xmin) or (xmax is not None and xmin>=xmax)):raise ValueError('拟合 X 范围无效。')
    if xmax is not None and not finite(xmax):raise ValueError('拟合 X 范围无效。')
    series={}
    for record in records:series.setdefault((record['group'],record['peak']),[]).append(record)
    fits=[];messages=[];curve=[]
    for (group,peak),items in series.items():
        units={r.get('unit','') for r in items if finite(r.get(field))}
        if x_mode=='condition' and len(units)>1:raise ValueError(f'{group} / {peak} 的横轴单位不一致。')
        points=[]
        for r in items:
            x=r.get('sequence') if x_mode=='sequence' else r.get('x')
            if finite(x) and finite(r.get(field)) and (xmin is None or x>=xmin) and (xmax is None or x<=xmax):points.append((float(x),float(r[field]),r.get('source')))
        for index in range(len(cuts)+1):
            # Each observation belongs to exactly one segment; boundary is in the right segment.
            selected=[p for p in points if (index==0 or p[0]>=cuts[index-1]) and (index==len(cuts) or p[0]<cuts[index])]
            label=f'{group} / {peak} / 段{index+1}'
            if len({p[0] for p in selected})<degree+1:
                messages.append(label+'：不同 X 数量不足，未拟合。');continue
            x=np.array([p[0] for p in selected]);y=np.array([p[1] for p in selected])
            polynomial=np.polynomial.Polynomial.fit(x,y,degree);fitted=polynomial(x);residual=y-fitted
            total=float(np.sum((y-y.mean())**2));r2=1-float(np.sum(residual**2))/total if total>0 else None
            fit=dict(group=group,peak=peak,segment=index+1,field=field,degree=degree,count=len(x),xmin=float(x.min()),xmax=float(x.max()),
                     coefficients=polynomial.convert().coef.tolist(),rmse=float(np.sqrt(np.mean(residual**2))),r2=r2,
                     x=x.tolist(),y=y.tolist(),fitted=fitted.tolist(),residual=residual.tolist(),sources=[p[2] for p in selected])
            fits.append(fit)
            xx=np.linspace(x.min(),x.max(),160)
            curve.extend(dict(group=group,peak=peak,segment=index+1,x=float(a),y=float(b)) for a,b in zip(xx,polynomial(xx)))
    return fits,curve,messages
