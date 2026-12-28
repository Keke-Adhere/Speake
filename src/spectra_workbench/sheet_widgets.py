"""Scientific worksheet presentation; special headers never inherit cell fill."""
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from . import sheet_links as links
from .speake_widgets import icon

META=('长名称','单位','注释','F(x)')
FIELDS=('long_name','unit','comment','formula')
PAPER='#fff9f1';YELLOW='#f5e6ad'


class WorksheetModel(QC.QAbstractTableModel):
    meta_rows=4
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.specs=[];self.columns=[];self.records=[];self.source_table=None;self.group=None;self._source_arrays=[];self.linked_columns=set();self._rows=0
    def set_group(self,specs):
        self.beginResetModel();self.specs=list(specs);self.group=self.owner.current_group();self.source_table=None;self.records=[];self.source_document=False
        source_sid=getattr(self.owner,'sheet_source_sid',None)
        sp=next((s for s in specs if s.id==source_sid),None)
        if sp is not None:
            self.source_document=True
            self.source_table=links.table_for(self.owner.project,sp)
            if self.source_table:
                from .source_edit import prepare
                table=prepare(self.source_table);headers=table.setdefault('speake_headers',{})
                xcols={s.metadata.get('x_index',0) for s in specs if s.metadata.get('source_table')==table['id']}
                for j,name in enumerate(table['columns']):
                    record=headers.setdefault(str(j),dict(long_name=str(name),unit='',comment='',formula='',format={}))
                    record.setdefault('role','X' if j in xcols else 'Y')
                    self.records.append(dict(record,id=table['column_ids'][j],kind='X' if j in xcols else 'Y',role=record.get('role','X' if j in xcols else 'Y'),sid=sp.id,source=dict(table=table['id'],index=j),source_index=j))
        if sp is not None and not self.records:
            self.records=[dict(links.make_column(sp,kind),id=sp.id+':original:'+kind) for kind in ('X','Y')]
        if not self.records and self.group:
            sheet=links.ensure_sheet(self.owner.project,self.group)
            self.records=[c for c in sheet['columns'] if not c.get('sid') or not self.owner.project.spectrum(c['sid']).metadata.get('archived')]
            if source_sid:self.records=[c for c in self.records if c.get('sid')==source_sid]
        self._source_arrays=[]
        if self.source_table:
            array=np.array([[np.nan if v is None else float(v) for v in row] for row in self.source_table['rows']],float)
            self._source_arrays=[array[:,j] for j in range(len(self.records))]
        self.linked_columns=set(links.linked_indices(self.owner.project,self.group,self.source_table['id'])) if self.source_table else {i for i,r in enumerate(self.records) if r.get('source')}
        self.columns=[(r['kind'],self.owner.project.spectrum(r['sid']) if r.get('sid') else None) for r in self.records]
        self.data_rows=max((len(self.array(c)) for c in range(len(self.records))),default=0)
        self._rows=self.meta_rows+self.data_rows+(1 if self.source_table else 0) if self.records else 0
        self.endResetModel()
    def array(self,column):
        record=self.records[column]
        if self.source_table:return self._source_arrays[column]
        if getattr(self,'source_document',False):
            step=self.owner.project.spectrum(record['sid']).steps[0];return step.x if record['kind']=='X' else step.y
        return links.values(self.owner.project,record,getattr(self.owner,'data_version','current')=='raw')
    def rowCount(self,parent=QC.QModelIndex()):return 0 if parent.isValid() else self._rows
    def columnCount(self,parent=QC.QModelIndex()):return 0 if parent.isValid() else len(self.records)
    def linked(self,column):
        return column in self.linked_columns
    def data(self,index,role=QC.Qt.DisplayRole):
        if not index.isValid() or index.column()>=len(self.records):return None
        row,col=index.row(),index.column();record=self.records[col];meta=row<self.meta_rows;fmt=record.get('format',{})
        if role in (QC.Qt.DisplayRole,QC.Qt.EditRole):
            if meta:return record.get(FIELDS[row],'')
            array=self.array(col);j=row-self.meta_rows
            if j>=len(array) or not np.isfinite(array[j]):return ''
            return f'{array[j]:.9g}' if role==QC.Qt.DisplayRole else repr(float(array[j]))
        if role==QC.Qt.TextAlignmentRole:return int((QC.Qt.AlignCenter if meta else QC.Qt.AlignRight|QC.Qt.AlignVCenter))
        if role==QC.Qt.FontRole:
            font=QG.QFont(QW.QApplication.font());font.setBold(meta or fmt.get('bold',False));font.setPointSizeF(max(9,font.pointSizeF())+(0 if meta else 1));return font
        if role==QC.Qt.ForegroundRole:return QG.QColor('#30291e' if meta else fmt.get('color','#29261f'))
        if role==QC.Qt.BackgroundRole:return QG.QColor(YELLOW if meta else fmt.get('background',PAPER))
        if role==QC.Qt.ToolTipRole:
            if meta:return META[row]+('；公式语法与引用规则待定，当前留空。' if row==3 else '')
            source=record.get('source')
            return '项目内导入表可编辑；磁盘原文件和导入快照保留。' if self.source_table else ('来源：'+str(source) if source else '独立列；解除来源关联不删除数值。')
    def headerData(self,section,orientation,role=QC.Qt.DisplayRole):
        if orientation==QC.Qt.Vertical:
            if role==QC.Qt.DisplayRole:return META[section] if section<4 else section-3
            if role==QC.Qt.TextAlignmentRole:return int(QC.Qt.AlignCenter if section<4 else QC.Qt.AlignRight|QC.Qt.AlignVCenter)
        elif section<len(self.records):
            if role==QC.Qt.DisplayRole:return links.letter(section)+'('+self.records[section]['role']+')'
            if role==QC.Qt.TextAlignmentRole:return int(QC.Qt.AlignCenter)
            if role==QC.Qt.ToolTipRole:return self.data(self.index(4,section),QC.Qt.ToolTipRole)
        if role==QC.Qt.FontRole:
            font=QG.QFont(QW.QApplication.font());font.setBold(orientation==QC.Qt.Horizontal or section<4);font.setPointSizeF(max(9,font.pointSizeF())+(1 if orientation==QC.Qt.Vertical and section>=4 else 0));return font
    def flags(self,index):
        flags=QC.Qt.ItemIsEnabled|QC.Qt.ItemIsSelectable
        if not index.isValid():return flags
        if self.source_table:return flags|(QC.Qt.ItemIsEditable if index.row()!=3 else QC.Qt.NoItemFlags)
        if getattr(self,'source_document',False):return flags
        # Editing scientific imported tables remains read-only until the source
        # editing/synchronization policy is settled. Working Y keeps old rules.
        if index.row()<4:
            if index.row()!=3 and not self.source_table:flags|=QC.Qt.ItemIsEditable
        elif not self.source_table and self.records[index.column()]['kind']=='Y' and (not self.records[index.column()].get('sid') or 'detached_values' in self.records[index.column()] or self.owner.stage!='raw') and getattr(self.owner,'data_version','current')!='raw':flags|=QC.Qt.ItemIsEditable
        return flags
    def setData(self,index,value,role=QC.Qt.EditRole):
        if not self.flags(index)&QC.Qt.ItemIsEditable:return False
        try:
            r=self.records[index.column()]
            if self.source_table:
                self.owner.edit_import_cell(index.row(),index.column(),value);return True
            if index.row()<4:
                key=FIELDS[index.row()];identifier=r['id']
                def apply(group):
                    col=next(c for c in group['worksheet']['columns'] if c['id']==identifier);col[key]=str(value)
                self.owner.worksheet_change('编辑列特殊表头',apply);return True
            text=str(value).strip();number=float(text) if text else None
            if number is not None and not np.isfinite(number):raise ValueError('请输入有限数值或留空。')
            row=index.row()-4
            if 'detached_values' in r:self.owner.edit_independent_cell(r['id'],row,number)
            elif r.get('sid'):self.owner.apply_data_ops({r['sid']:dict(kind='cell',row=row,value=number)},'编辑 Y 单元格')
            elif row<len(r.get('values',[])):self.owner.edit_independent_cell(r['id'],row,number)
            else:return False
            return True
        except Exception as e:self.owner.error(e);return False


class WorksheetHeader(QW.QHeaderView):
    def __init__(self,owner):
        super().__init__(QC.Qt.Horizontal);self.owner=owner;self.anchor=None;self.last_column=None;self.drag_edge=None;self.range_edit=False;self.setMouseTracking(True);self.setHighlightSections(True)
        self.setContextMenuPolicy(QC.Qt.CustomContextMenu);self.customContextMenuRequested.connect(owner.sheet_header_menu)
    def select_columns(self,a,b,add=False,current=True):
        model=self.owner.sheet_model
        if model.rowCount()<5:return
        first,last=sorted((a,b));selection=QC.QItemSelection(model.index(4,first),model.index(model.rowCount()-1,last))
        flags=QC.QItemSelectionModel.Select if add else QC.QItemSelectionModel.ClearAndSelect
        self.owner.sheet.selectionModel().select(selection,flags)
        if current:self.owner.sheet.selectionModel().setCurrentIndex(model.index(4,b),QC.QItemSelectionModel.NoUpdate)
    def paintSection(self,painter,rect,index):
        painter.save();super().paintSection(painter,rect,index);painter.restore();model=self.owner.sheet_model
        if index>=len(model.records):return
        painter.save()
        if model.linked(index):icon('link','#65705c').paint(painter,QC.QRect(rect.right()-15,rect.top()+2,12,12))
        if model.source_table and model.linked(index):
            columns=model.linked_columns;painter.setPen(QG.QPen(QG.QColor('#ae8440'),2));left=rect.left()+1;right=rect.right()-1
            if index-1 not in columns:painter.drawLine(left,rect.top()+1,left,rect.bottom())
            if index+1 not in columns:painter.drawLine(right,rect.top()+1,right,rect.bottom())
            painter.drawLine(left,rect.top()+1,right,rect.top()+1)
            if self.range_edit:
                if index==self.owner.range_left.value()-1:painter.fillRect(rect.left(),rect.center().y()-4,6,8,QG.QColor('#d9ae5d'))
                if index==self.owner.range_right.value()-1:painter.fillRect(rect.right()-5,rect.center().y()-4,6,8,QG.QColor('#d9ae5d'))
        painter.restore()
    def mousePressEvent(self,event):
        col=self.logicalIndexAt(event.pos())
        if event.button()==QC.Qt.LeftButton and col>=0:
            if self.range_edit:
                left,right=self.owner.range_left.value()-1,self.owner.range_right.value()-1
                if abs(event.x()-self.sectionViewportPosition(left))<9:self.drag_edge='left'
                elif abs(event.x()-(self.sectionViewportPosition(right)+self.sectionSize(right)))<9:self.drag_edge='right'
                return
            self.anchor=col;self.last_column=col;self.select_columns(col,col,bool(event.modifiers()&QC.Qt.ControlModifier),current=False);return
        return super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        col=self.logicalIndexAt(event.pos())
        if col>=0 and event.buttons()&QC.Qt.LeftButton:
            if self.drag_edge:(self.owner.range_left if self.drag_edge=='left' else self.owner.range_right).setValue(col+1);return
            if self.anchor is not None:self.last_column=col;self.select_columns(self.anchor,col,bool(event.modifiers()&QC.Qt.ControlModifier),current=False);return
        return super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        handled=self.anchor is not None or self.drag_edge is not None
        if self.anchor is not None and self.last_column is not None:self.owner.sheet.selectionModel().setCurrentIndex(self.owner.sheet_model.index(4,self.last_column),QC.QItemSelectionModel.NoUpdate)
        self.anchor=None;self.last_column=None;self.drag_edge=None
        if handled:event.accept();return
        return super().mouseReleaseEvent(event)


class WorksheetDelegate(QW.QStyledItemDelegate):
    def paint(self,painter,option,index):
        super().paint(painter,option,index);model=index.model()
        if not model.source_table or not model.linked(index.column()):return
        columns=model.linked_columns;rect=option.rect;header=model.owner.sheet.horizontalHeader();left=header.sectionViewportPosition(index.column())+1;right=header.sectionViewportPosition(index.column())+header.sectionSize(index.column())-2;painter.save();painter.setPen(QG.QPen(QG.QColor('#ae8440'),2))
        if index.row()>=model.meta_rows+model.data_rows:painter.restore();return
        if index.column()-1 not in columns:painter.drawLine(left,rect.top(),left,rect.bottom()+1)
        if index.column()+1 not in columns:painter.drawLine(right,rect.top(),right,rect.bottom()+1)
        if index.row()==model.meta_rows+model.data_rows-1:painter.drawLine(left,rect.bottom()-1,right,rect.bottom()-1)
        painter.restore()


class WorksheetVerticalHeader(QW.QHeaderView):
    def __init__(self,parent=None):super().__init__(QC.Qt.Vertical,parent)
    def paintSection(self,painter,rect,index):
        painter.save();painter.fillRect(rect,QG.QColor('#e8d395' if index<4 else '#ede8dd'));painter.setPen(QG.QPen(QG.QColor('#c8bd9e' if index<4 else '#d4cfc5'),1));painter.drawRect(rect.adjusted(0,0,-1,-1))
        painter.setFont(self.model().headerData(index,QC.Qt.Vertical,QC.Qt.FontRole));painter.setPen(QG.QColor('#4d3e23'))
        painter.drawText(rect.adjusted(3,0,-4,0),QC.Qt.AlignCenter if index<4 else QC.Qt.AlignRight|QC.Qt.AlignVCenter,META[index] if index<4 else str(index-3));painter.restore()
