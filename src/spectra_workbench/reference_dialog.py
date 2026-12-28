"""Column/sheet/condition confirmation only when reference inference is ambiguous."""
from PyQt5 import QtCore as QC, QtWidgets as QW
from .ui_layout import AdaptiveDialog
from . import reference_peaks as rp

class ReferenceImportDialog(AdaptiveDialog):
    def __init__(self,path,spectra,parent=None):
        super().__init__(parent);self.path=path;self.spectra=spectra;self.loading=False
        self.setWindowTitle('导入参考峰位 · 确认列与条件');self.resize(820,700)
        layout=QW.QVBoxLayout(self);form=QW.QHBoxLayout();layout.addLayout(form)
        self.sheet=QW.QComboBox();self.sheet.addItems(rp.sheets(path));form.addWidget(QW.QLabel('工作表'));form.addWidget(self.sheet)
        self.kind=QW.QComboBox();self.kind.addItems(['宽表：每个峰一列','长表：每行一个峰']);form.addWidget(self.kind)
        self.numbering=QW.QComboBox();self.numbering.addItem('按峰位升序编号','rank');self.numbering.addItem('保留原峰序号','identity');form.addWidget(self.numbering)
        self.preview=QW.QTableWidget();self.preview.setEditTriggers(QW.QAbstractItemView.NoEditTriggers);layout.addWidget(self.preview,2)
        self.roles=QW.QTableWidget(0,2);self.roles.setHorizontalHeaderLabels(['来源列','用途']);self.roles.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch);self.roles.setMaximumHeight(180);layout.addWidget(self.roles)
        self.matches=QW.QTableWidget(0,2);self.matches.setHorizontalHeaderLabels(['参考条件','对应光谱']);self.matches.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch);layout.addWidget(self.matches,1)
        self.message=QW.QLabel();self.message.setWordWrap(True);layout.addWidget(self.message)
        buttons=QW.QDialogButtonBox();buttons.addButton('确定',QW.QDialogButtonBox.AcceptRole);buttons.addButton('取消',QW.QDialogButtonBox.RejectRole);buttons.accepted.connect(self.commit);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.sheet.currentIndexChanged.connect(self.load_sheet);self.kind.currentIndexChanged.connect(self.refresh_matches);self.numbering.currentIndexChanged.connect(self.refresh_matches);self.load_sheet()

    def load_sheet(self,*args):
        self.loading=True
        self.frame=None;self.choices=[];self.roles.setRowCount(0);self.matches.setRowCount(0);self.preview.setRowCount(0);self.preview.setColumnCount(0)
        try:
            self.frame=rp.load(self.path,self.sheet.currentIndex());guess=rp.infer(self.frame)
            self.kind.setCurrentIndex(1 if guess['layout']=='long' else 0)
            self.preview.setColumnCount(self.frame.shape[1]);self.preview.setRowCount(min(25,len(self.frame)));self.preview.setHorizontalHeaderLabels([str(c) for c in self.frame.columns])
            for i in range(self.preview.rowCount()):
                for j in range(self.preview.columnCount()):self.preview.setItem(i,j,QW.QTableWidgetItem(str(self.frame.iloc[i,j])))
            self.roles.setRowCount(self.frame.shape[1]);self.choices=[]
            for j,name in enumerate(self.frame.columns):
                self.roles.setItem(j,0,QW.QTableWidgetItem(str(name)));combo=QW.QComboBox()
                for text,role in [('不使用','ignore'),('实验条件 / 光谱名','condition'),('峰位','position'),('净峰高（可选）','height'),('峰序号（长表）','identity')]:combo.addItem(text,role)
                role='condition' if j==guess['condition'] else 'position' if j in guess['positions'] else 'height' if j in guess['heights'] else 'identity' if j==guess['identity'] else 'ignore'
                combo.setCurrentIndex(combo.findData(role));combo.currentIndexChanged.connect(self.refresh_matches);self.roles.setCellWidget(j,1,combo);self.choices.append(combo)
        except Exception as error:self.message.setText(str(error))
        self.loading=False;self.refresh_matches()

    def mapping(self):
        roles=[combo.currentData() for combo in self.choices];conditions=[i for i,r in enumerate(roles) if r=='condition'];identities=[i for i,r in enumerate(roles) if r=='identity']
        if len(conditions)!=1:raise ValueError('请指定且仅指定一列实验条件或光谱名。')
        if len(identities)>1:raise ValueError('最多选择一列峰序号。')
        return dict(layout='long' if self.kind.currentIndex() else 'wide',condition=conditions[0],positions=[i for i,r in enumerate(roles) if r=='position'],heights=[i for i,r in enumerate(roles) if r=='height'],identity=identities[0] if identities else None,numbering=self.numbering.currentData())

    def refresh_matches(self,*args):
        if self.loading or not hasattr(self,'choices'):return
        saved={self.matches.item(i,0).text():self.matches.cellWidget(i,1).currentData() for i in range(self.matches.rowCount())}
        try:
            mapping=self.mapping();rows,_=rp.normalize(self.frame,mapping);automatic,issues=rp.match_conditions(rows,self.spectra)
            mismatch=rp.incompatible_condition(self.frame.columns[mapping['condition']],self.spectra)
            if mismatch:automatic={};saved={}
            conditions=list(dict.fromkeys(row['condition'] for row in rows));self.matches.setRowCount(len(conditions))
            for i,value in enumerate(conditions):
                label=str(value);self.matches.setItem(i,0,QW.QTableWidgetItem(label));combo=QW.QComboBox();combo.addItem('不导入该条件',None)
                for sp in self.spectra:combo.addItem(sp.name,sp.id)
                chosen=saved.get(label,automatic.get(label));combo.setCurrentIndex(max(0,combo.findData(chosen)));self.matches.setCellWidget(i,1,combo)
            self.message.setText(('条件类型或单位不同，未自动匹配；不自动换算单位。' if mismatch else '')+f'{len(rows)} 个有效参考峰位；请核对条件、单位及光谱匹配。空缺峰位保留为空，不生成数据点。')
        except Exception as error:self.matches.setRowCount(0);self.message.setText(str(error))

    def values(self):
        mapping=self.mapping();rows,_=rp.normalize(self.frame,mapping);matches={self.matches.item(i,0).text():self.matches.cellWidget(i,1).currentData() for i in range(self.matches.rowCount())}
        return rp.bind_rows(rows,matches),dict(mapping=mapping,matches=matches,sheet=self.sheet.currentText())

    def commit(self):
        try:self.values()
        except Exception as error:QW.QMessageBox.warning(self,'请检查参考峰位',str(error));return
        self.accept()
