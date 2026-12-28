"""Reference peak tables. Parsing never changes experimental spectra or fitted peaks."""
from __future__ import annotations
import csv, io, re
from pathlib import Path
import numpy as np
import pandas as pd

EXCEL={'.xlsx','.xlsm','.xls'}
FILTER='参考峰位 (*.csv *.tsv *.txt *.dat *.xlsx *.xls *.xlsm);;所有文件 (*)'

def finite(value):
    try:
        number=float(value)
        return number if np.isfinite(number) else None
    except (TypeError,ValueError):return None

def key(value):
    number=finite(value)
    return ('n',float(number)) if number is not None else ('s',str(value).strip())

def sheets(path):
    path=Path(path)
    if path.suffix.lower() not in EXCEL:return ['文本']
    with pd.ExcelFile(path,engine='xlrd' if path.suffix.lower()=='.xls' else 'openpyxl') as book:return book.sheet_names

def load(path,sheet=0):
    path=Path(path)
    if path.suffix.lower() in EXCEL:
        raw=pd.read_excel(path,sheet_name=sheet,header=None,engine='xlrd' if path.suffix.lower()=='.xls' else 'openpyxl')
    else:
        payload=path.read_bytes();text=None
        encodings=('utf-16',) if payload.startswith((b'\xff\xfe',b'\xfe\xff')) else ('utf-8-sig','gb18030','utf-16')
        for encoding in encodings:
            try:text=payload.decode(encoding);break
            except UnicodeError:pass
        if text is None:raise ValueError('无法识别文本编码，请另存为 UTF-8。')
        lines=[line for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#','//'))]
        if not lines:raise ValueError('参考峰位文件为空。')
        sample='\n'.join(lines[:30]);delimiter='\t' if '\t' in sample else ',' if ',' in sample else ';' if ';' in sample else None
        rows=list(csv.reader(lines,delimiter=delimiter)) if delimiter else [re.split(r'\s+',line.strip()) for line in lines]
        raw=pd.DataFrame(rows)
    raw=raw.dropna(axis=0,how='all').dropna(axis=1,how='all').reset_index(drop=True)
    if raw.shape[1]<2:raise ValueError('参考表至少需要条件和峰位两列。')
    # Headerless numeric tables retain their first data row.
    first_data=next((i for i,row in raw.iterrows() if sum(finite(v) is not None for v in row)>=1),None)
    if first_data is None:raise ValueError('未找到可用的参考峰位数值。')
    header=first_data-1
    for i in range(first_data):
        text=' '.join(str(v) for v in raw.iloc[i] if pd.notna(v)).lower()
        if re.search(r'pressure|temperature|peak|center|position|压力|温度|峰位|拉曼',text):header=i
    names=[]
    for j in range(raw.shape[1]):
        value=raw.iloc[header,j] if header>=0 else None
        names.append(str(value).strip() if pd.notna(value) and str(value).strip() else f'列 {j+1}')
    frame=raw.iloc[first_data:].copy().reset_index(drop=True);frame.columns=names
    return frame

def norm(name):return re.sub(r'[\s_\-()（）/\\]+','',str(name).lower())

def infer(frame):
    names=[norm(c) for c in frame.columns]
    conditions=[i for i,n in enumerate(names) if re.search(r'pressure|temperature|condition|压力|温度|条件|光谱|spectrum|^p(gpa|mpa|bar)?$|^t(k|c)?$',n)]
    excluded=lambda n:bool(re.search(r'height|intensity|fwhm|hwhm|width|area|error|std|峰高|峰强|峰宽|面积|误差|标准差',n))
    positions=[i for i,n in enumerate(names) if not excluded(n) and re.search(r'峰位|raman|position|center|wavenumber|2theta|^peak\d+$|^峰\d+$|^x\d*$|peak\d*(center|position)',n)]
    identities=[i for i,n in enumerate(names) if re.search(r'peakid|peakno|peaknumber|track|峰序|峰号|轨迹|^peak$',n)]
    heights=[i for i,n in enumerate(names) if re.search(r'height|intensity|峰高|峰强',n)]
    condition=conditions[0] if len(conditions)==1 else 0
    positions=[i for i in positions if i!=condition and i not in identities]
    ambiguous=len(conditions)!=1 or not positions
    if not positions:positions=[i for i in range(frame.shape[1]) if i!=condition and sum(finite(v) is not None for v in frame.iloc[:,i]) and not excluded(names[i]) and i not in identities]
    layout='long' if len(positions)==1 and identities else 'wide'
    return dict(layout=layout,condition=condition,positions=positions,identity=identities[0] if identities else None,
                heights=heights,numbering='rank',ambiguous=ambiguous or len(identities)>1)

def normalize(frame,mapping):
    condition=int(mapping['condition']);columns=list(mapping['positions'])
    if not columns or condition in columns:raise ValueError('请指定条件列和至少一列独立的峰位。')
    if mapping.get('layout')=='long' and len(columns)!=1:raise ValueError('长表需且仅需一列峰位；多峰列请选择宽表。')
    rows=[];warnings=[];height_columns=list(mapping.get('heights',[]))
    for r in range(len(frame)):
        value=frame.iloc[r,condition]
        if pd.isna(value) or not str(value).strip():continue
        for index,column in enumerate(columns):
            center=finite(frame.iloc[r,column])
            if center is None:continue
            identity=frame.iloc[r,mapping['identity']] if mapping.get('layout')=='long' and mapping.get('identity') is not None else str(frame.columns[column])
            height_col=height_columns[index] if len(height_columns)==len(columns) else height_columns[0] if len(columns)==1 and height_columns else None
            height=finite(frame.iloc[r,height_col]) if height_col is not None else None
            rows.append(dict(condition=float(value) if finite(value) is not None else str(value).strip(),x=center,height=height,original_id=str(identity),source_row=r+1,source_column=column))
    if not rows:raise ValueError('所选列没有有效参考峰位。')
    groups={}
    for row in rows:groups.setdefault(key(row['condition']),[]).append(row)
    preserve=mapping.get('numbering')=='identity'
    identity_order={}
    for values in groups.values():
        values.sort(key=lambda row:row['x'])
        used=set()
        for j,row in enumerate(values):
            if preserve:
                label=row['original_id'];match=re.search(r'(\d+)(?:\D*)$',label)
                number=int(match.group(1)) if match else identity_order.setdefault(label,len(identity_order)+1)
                if number<1 or number in used:raise ValueError('同一条件内峰序号重复；请检查峰号列，或选择按峰位升序编号。')
            else:number=j+1
            used.add(number);row['family']=number
    return rows,warnings

def condition_for_spectrum(sp):
    value=sp.metadata.get('sequence_value')
    if finite(value) is not None:return float(value)
    for text in (sp.name,str(sp.metadata.get('y_column',''))):
        matches=re.findall(r'([-+]?\d+(?:\.\d+)?)\s*(?:GPa|MPa|kPa|bar|K|°C|℃)(?![A-Za-z])',text,re.I)
        if len(matches)==1:return float(matches[0])
    return sp.name

def condition_signature(label):
    text=str(label).strip().lower();match=re.search(r'(gpa|mpa|kpa|bar|°c|℃|\bk\b)',text);unit=match.group(1) if match else None
    kind='pressure' if re.search(r'pressure|压力|gpa|mpa|kpa|bar',text) else 'temperature' if re.search(r'temperature|温度|°c|℃|\bk\b',text) else None
    return kind,unit

def incompatible_condition(label,spectra):
    kind,unit=condition_signature(label)
    for sp in spectra:
        other_kind,other_unit=condition_signature(str(sp.metadata.get('sequence_label',''))+' '+str(sp.metadata.get('sequence_unit','')))
        if kind and other_kind and kind!=other_kind or unit and other_unit and unit!=other_unit:return True
    return False

def match_conditions(rows,spectra):
    result={};issues=[]
    conditions=list(dict.fromkeys(row['condition'] for row in rows))
    for value in conditions:
        matches=[]
        for sp in spectra:
            other=condition_for_spectrum(sp)
            same=np.isclose(value,other,rtol=1e-8,atol=1e-8) if finite(value) is not None and finite(other) is not None else str(value).strip()==str(other).strip()
            if same:matches.append(sp.id)
        if len(matches)==1:result[str(value)]=matches[0]
        else:issues.append(dict(condition=value,candidates=matches))
    return result,issues

def bind_rows(rows,matches):
    result=[];occupied=set()
    for row in rows:
        sid=matches.get(str(row['condition']))
        if not sid:continue
        pair=(sid,row['family'])
        if pair in occupied:raise ValueError('多个条件映射到同一条谱的相同峰序号，请调整条件匹配。')
        occupied.add(pair);result.append(dict(row,sid=sid))
    if not result:raise ValueError('没有参考峰位匹配到当前图件的光谱，请检查条件或手动指定。')
    return result
