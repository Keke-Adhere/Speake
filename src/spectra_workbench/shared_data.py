"""Project-wide data tables and non-executable, vectorized column expressions."""
import ast
import copy
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from .core import json_ready, uid, now
from .dioptas_data import master_table, filtered_subproject
from .result_analysis import fit_records


def table_record(name,frame,source=None,steps=None):
    return json_ready(dict(id=uid(),name=name,created=now(),columns=list(map(str,frame.columns)),
                           rows=frame.astype(object).where(pd.notna(frame),None).values.tolist(),
                           source=copy.deepcopy(source or {}),steps=copy.deepcopy(steps or [])))


def frame_from_table(table):
    return pd.DataFrame(copy.deepcopy(table['rows']),columns=table['columns'])


def project_tables(project):
    """Expose current data and saved snapshots without changing their sources."""
    result=[]
    def add(identifier,name,frame,source=None):
        if len(frame.columns)<1:return
        record=table_record(name,frame,source);record['id']=identifier;result.append(record)
    state=dict(project.dioptas,intensity_filter={'enabled':False})
    if state.get('subprojects'):
        columns,rows=master_table(state)
        add('dioptas:master','峰参数 / 当前项目汇总',pd.DataFrame(rows,columns=columns),dict(kind='dioptas',data_project_id=state.get('data_project_id'),scanned_at=state.get('scanned_at'),folder_filter=state.get('folder_filter'),intensity_filter=state.get('intensity_filter')))
        for sub in state['subprojects']:
            columns,rows,_=filtered_subproject(sub,state.get('intensity_filter'))
            add('dioptas:'+sub['name'],'峰参数 / 当前项目 / '+sub['name'],pd.DataFrame(rows,columns=columns),dict(kind='dioptas_subproject',project=sub['name'],scanned_at=state.get('scanned_at'),intensity_filter=state.get('intensity_filter')))
    for item in project.peak_projects:
        if item.get('archived') or item['id']==state.get('data_project_id'):continue
        columns,rows=master_table(dict(item['state'],intensity_filter={'enabled':False}))
        add('peak_project:'+item['id'],'峰数据项目 / '+item['name'],pd.DataFrame(rows,columns=columns),dict(kind='peak_project',data_project_id=item['id'],data_project_kind=item['kind']))
    spectra=project.active_spectra();records=fit_records(project,spectra)
    if records:
        fits={f['id']:f for f in project.fits}
        for record in records:
            peak=next(p for p in fits[record['fit_id']]['peaks'] if p['peak']==record['peak_number'])
            record.update(峰位_SE=peak.get('center_se'),FWHM_SE=peak.get('fwhm_se'),峰高_SE=peak.get('height_se'))
        frame=pd.DataFrame(records).rename(columns={'group':'数据组','project':'谱名称','peak':'峰','x':'实验条件','unit':'条件单位','center':'峰位','fwhm':'FWHM','height':'峰强','area':'峰面积'})
        add('fits:current','光谱拟合 / 当前版本峰参数',frame,dict(kind='spectrum_fits',versions=[r['step_id'] for r in records]))
    if project.tracks:
        rows=[]
        names=[];reserved={'原文件名','数据组','谱名称','序号','实验条件','条件单位'}
        for i,track in enumerate(project.tracks):
            name=track['name']
            if name in names or name in reserved:name+=f' [峰{i+1}]'
            while name in names or name in reserved:name+='·'
            names.append(name)
        for i,sp in enumerate(spectra,1):
            row={'原文件名':sp.metadata.get('source_file',sp.name),'数据组':project.group_name(sp),'谱名称':sp.name,'序号':i,'实验条件':sp.metadata.get('sequence_value'),'条件单位':sp.metadata.get('sequence_unit','')}
            for track,name in zip(project.tracks,names):
                point=track['points'].get(sp.id,{})
                row[name]=point.get('x') if point.get('step_id')==sp.data.id and point.get('status') in ('人工确认','已确认') else None
            rows.append(row)
        add('tracks:current','峰位轨迹 / 已确认的当前版本',pd.DataFrame(rows),dict(kind='tracks',reviewed_only=True))
    for index,analysis in enumerate(project.analyses,1):
        label=f'分析 {index} / '+analysis.get('context',analysis.get('kind',''))
        base='analysis:'+analysis['id']
        if analysis['kind']=='result_analysis':
            if analysis.get('summary_rows'):
                frame=pd.DataFrame(analysis['summary_rows']).drop(columns=['result_id','statistical_group_id'],errors='ignore')
                add(base+':summary',label+' / 统计组汇总',frame,dict(kind='analysis',analysis_id=analysis['id'],section='summary_rows'))
            if analysis.get('statistics'):
                wide={};labels={'center':'峰位','fwhm':'FWHM','height':'峰强','area':'峰面积'}
                for row in analysis['statistics']:
                    item=wide.setdefault(row['label'],{'分组':row['label'],'实验条件':row.get('x'),'条件单位':row.get('unit'),'序号':row.get('sequence')})
                    field_label=labels[row['field']];item[field_label]=row['mean'];item[field_label+'_标准差']=row['std'];item[field_label+'_N']=row['count']
                add(base+':statistics_wide',label+' / 统计均值（按参数分列）',pd.DataFrame(list(wide.values())),dict(kind='analysis',analysis_id=analysis['id'],section='statistics_wide'))
            for key,title in [('statistics','描述统计'),('curves','趋势曲线'),('input_records','输入峰记录')]:
                if analysis.get(key):add(base+':'+key,label+' / '+title,pd.DataFrame(analysis[key]),dict(kind='analysis',analysis_id=analysis['id'],section=key))
        elif analysis['kind']=='PV':
            add(base+':data',label+' / P-V 数据',pd.DataFrame({'压力':analysis['pressure'],'体积':analysis['volume'],'拟合压力':analysis['fitted'],'残差':analysis['residual']}),dict(kind='analysis',analysis_id=analysis['id']))
            add(base+':curve',label+' / P-V 曲线',pd.DataFrame({'体积':analysis['curve_v'],'压力':analysis['curve_p']}),dict(kind='analysis',analysis_id=analysis['id']))
            parameters=dict(analysis['params']);parameters.update({name+'_SE':value for name,value in analysis.get('standard_errors',{}).items()})
            add(base+':parameters',label+' / 状态方程参数',pd.DataFrame([parameters]),dict(kind='analysis',analysis_id=analysis['id']))
        elif analysis['kind']=='polynomial':
            add(base+':data',label+' / 曲线数据',pd.DataFrame({k:analysis[k] for k in ('x','y','fitted','residual')}),dict(kind='analysis',analysis_id=analysis['id']))
            add(base+':curve',label+' / 拟合曲线',pd.DataFrame({'x':analysis['curve_x'],'y':analysis['curve_y']}),dict(kind='analysis',analysis_id=analysis['id']))
    for table in project.tables:
        if table.get('archived'):continue
        item=copy.deepcopy(table);item['name']='共享表 / '+item['name']+' ['+item['id'][:6]+']';result.append(item)
    for sp in spectra:
        add('spectrum:'+sp.id,'光谱 / '+project.group_name(sp)+' / '+sp.name,pd.DataFrame({'X':sp.data.x,'Y':sp.data.y}),dict(kind='spectrum',spectrum_id=sp.id,step_id=sp.data.id))
    return result


class ColumnExpression:
    def __init__(self,frame):
        self.frame=frame;self.count=len(frame)

    def evaluate(self,expression,boolean=False):
        if len(expression)>2000:raise ValueError('表达式过长。')
        try:tree=ast.parse(expression.replace('^','**'),mode='eval')
        except SyntaxError as error:raise ValueError('表达式格式有误；只填写右侧公式，不写“列名 =”。') from error
        if len(list(ast.walk(tree)))>180:raise ValueError('表达式过于复杂，请分为多个计算列。')
        try:
            with np.errstate(all='ignore'):result=np.asarray(self.node(tree.body))
        except (TypeError,KeyError,IndexError,OverflowError) as error:raise ValueError('表达式中的参数或列类型不正确。') from error
        if result.ndim==0:result=np.full(self.count,result.item())
        if result.shape!=(self.count,):raise ValueError('计算结果必须是一个数值或与表格等长的一列。')
        if boolean:
            if result.dtype.kind!='b':raise ValueError('行筛选须填写判断条件，例如 col("压力") >= 10。')
            return result
        if result.dtype.kind not in 'biuf':raise ValueError('计算列须生成数值。')
        result=result.astype(float);result[~np.isfinite(result)]=np.nan
        return result

    def column(self,name,text=False):
        if not isinstance(name,str) or name not in self.frame.columns:raise ValueError('找不到列：'+str(name))
        if text:return self.frame[name].fillna('').astype(str).to_numpy()
        return pd.to_numeric(self.frame[name],errors='coerce').to_numpy(dtype=float,na_value=np.nan)

    def node(self,node):
        if isinstance(node,ast.Constant):
            if isinstance(node.value,(bool,str)):return node.value
            if isinstance(node.value,(int,float)):return np.float64(node.value)
        if isinstance(node,ast.Name):
            if node.id=='pi':return np.pi
            if node.id=='e':return np.e
            if node.id=='row':return np.arange(1,self.count+1,dtype=float)
            if node.id=='N':return np.float64(self.count)
            if node.id.startswith(('c','C')) and node.id[1:].isdigit():
                index=int(node.id[1:])-1
                if not 0<=index<len(self.frame.columns):raise ValueError('列序号超出范围。')
                return self.column(self.frame.columns[index])
            if node.id in self.frame.columns:return self.column(node.id)
        if isinstance(node,ast.BinOp):
            operations={ast.Add:np.add,ast.Sub:np.subtract,ast.Mult:np.multiply,ast.Div:np.true_divide,ast.Pow:np.power,ast.Mod:np.mod,ast.BitAnd:np.logical_and,ast.BitOr:np.logical_or}
            if type(node.op) in operations:return operations[type(node.op)](self.node(node.left),self.node(node.right))
        if isinstance(node,ast.UnaryOp):
            operations={ast.UAdd:np.positive,ast.USub:np.negative,ast.Not:np.logical_not,ast.Invert:np.logical_not}
            if type(node.op) in operations:return operations[type(node.op)](self.node(node.operand))
        if isinstance(node,ast.Compare):
            operations={ast.Lt:np.less,ast.LtE:np.less_equal,ast.Gt:np.greater,ast.GtE:np.greater_equal,ast.Eq:np.equal,ast.NotEq:np.not_equal}
            left=self.node(node.left);result=True
            for operator,right_node in zip(node.ops,node.comparators):
                if type(operator) not in operations:break
                right=self.node(right_node);result=np.logical_and(result,operations[type(operator)](left,right));left=right
            else:return result
        if isinstance(node,ast.BoolOp):
            values=[self.node(v) for v in node.values];operation=np.logical_and if isinstance(node.op,ast.And) else np.logical_or
            return operation.reduce(np.broadcast_arrays(*values))
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
            name=node.func.id;args=[self.node(arg) for arg in node.args]
            if name in ('col','text') and len(args)==1:return self.column(args[0],name=='text')
            functions={'sqrt':np.sqrt,'abs':np.abs,'log':np.log,'log10':np.log10,'exp':np.exp,'sin':np.sin,'cos':np.cos,'tan':np.tan,
                       'mean':np.nanmean,'sum':np.nansum,'std':np.nanstd,'min':np.nanmin,'max':np.nanmax,
                       'minimum':np.minimum,'maximum':np.maximum,'clip':np.clip,'where':np.where,'isfinite':np.isfinite}
            if name in functions:return functions[name](*args)
        raise ValueError('不支持这个表达式。可使用列引用、四则运算、幂及列出的数学函数。')


def calculate_column(frame,name,expression):
    name=name.strip()
    if not name:raise ValueError('请填写新列名称。')
    if name in frame.columns:raise ValueError('已有同名列，请为计算结果使用新的列名。')
    result=frame.copy(deep=True);result[name]=ColumnExpression(frame).evaluate(expression)
    return result


def filter_rows(frame,expression):
    mask=ColumnExpression(frame).evaluate(expression,boolean=True)
    return frame.loc[mask].reset_index(drop=True).copy(deep=True)


def xy_values(frame,x_column,y_column,skip_invalid=True):
    if x_column not in frame or y_column not in frame:raise ValueError('请选择有效的 X / Y 列。')
    if x_column==y_column:raise ValueError('X 与 Y 请选择不同列。')
    values=np.column_stack([pd.to_numeric(frame[c],errors='coerce').to_numpy(float,na_value=np.nan) for c in (x_column,y_column)])
    valid=np.isfinite(values).all(axis=1)
    if not skip_invalid and not valid.all():raise ValueError(f'存在 {int((~valid).sum())} 行缺少有效 X / Y，请修正或允许跳过。')
    return values[valid].copy(),int((~valid).sum())
