"""Editable project/condition tables; retain text keys and validate before commit."""
import csv
import io
import math
import re
from pathlib import Path

import pandas as pd
from PyQt5 import QtCore as QC, QtGui as QG, QtWidgets as QW
from .ui_layout import AdaptiveDialog
from .widgets import button, note

MAPPING_FILES = '对应表 (*.csv *.tsv *.txt *.xlsx *.xlsm *.xls);;所有文件 (*)'


def read_mapping_book(path):
    path = Path(path)
    if path.suffix.lower() in ('.xlsx', '.xlsm', '.xls'):
        engine = 'xlrd' if path.suffix.lower() == '.xls' else 'openpyxl'
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str,
                               keep_default_na=False, engine=engine)
        return {name: frame.fillna('').values.tolist() for name, frame in sheets.items()}
    data = path.read_bytes()
    encodings = ('utf-16',) if data.startswith((b'\xff\xfe',b'\xfe\xff')) else ('utf-8-sig','gb18030')
    for encoding in encodings:
        try:
            text = data.decode(encoding)
            break
        except UnicodeError:
            continue
    else:
        raise ValueError('无法识别对应表编码，请另存为 UTF-8 CSV 或 Excel。')
    if not text.strip():
        raise ValueError('对应表为空。')
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=',;\t').delimiter
    except csv.Error:
        delimiter = '\t' if '\t' in text else ';' if ';' in text else ','
    rows=list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not any(c in text for c in (',',';','\t')):rows=[re.split(r'\s+',line.strip()) for line in text.splitlines() if line.strip()]
    return {'文本表':rows}


def has_header(rows):
    if not rows or len(rows[0]) < 2:
        return False
    # A numeric second cell is data, even when the project happens to be named X.
    try:
        float(str(rows[0][1]).strip())
        return False
    except ValueError:
        pass
    labels = {str(v).strip().lower() for v in rows[0]}
    return bool(labels & {'项目名称', '项目', '子项目', '子项目名称', '项目编号', '编号', 'project', 'project name',
                          '压力', '温度', 'pressure', 'temperature', 'x', 'x 数值'})


def parse_mapping(rows, known_names):
    known = set(known_names)
    numeric_names = {}
    for name in known:
        if re.fullmatch(r'[0-9]+', name):
            numeric_names.setdefault(int(name), []).append(name)
    mapping, errors, matches = {}, [], []
    for i, row in enumerate(rows):
        key, text = (str(v).strip() for v in row[:2])
        if not key and not text:
            matches.append('空行'); continue
        if not key:
            errors.append((i, 0, f'第 {i+1} 行缺少项目名称。'));matches.append('缺少项目名称');continue
        resolved = key
        if key not in known and re.fullmatch(r'[0-9]+(?:\.0+)?', key):
            candidates = numeric_names.get(int(key.split('.')[0]), [])
            if len(candidates) == 1:
                resolved = candidates[0]
            elif len(candidates) > 1:
                errors.append((i, 0, f'第 {i+1} 行编号 {key} 对应多个项目，请填写完整名称：'+'、'.join(sorted(candidates))))
                matches.append('编号有歧义');continue
        try:
            value = float(text) if text else None
            if value is not None and not math.isfinite(value): raise ValueError()
        except ValueError:
            errors.append((i, 1, f'第 {i+1} 行，项目 {key} 的 X“{text}”不是有效数值，请直接修改此单元格（留空表示未填写）。'))
            matches.append('X 需修正');continue
        if resolved in mapping:
            errors.append((i, 0, f'第 {i+1} 行项目名称重复：{resolved}。'))
            matches.append('重复项目');continue
        mapping[resolved] = value
        matches.append(('匹配 → '+resolved) if resolved != key else '已匹配' if key in known else '未匹配，保留待复用')
    return mapping, errors, matches


class MappingGrid(QW.QTableWidget):
    def keyPressEvent(self, event):
        if event.matches(QG.QKeySequence.Paste):
            self.paste_text(QW.QApplication.clipboard().text());return
        if event.matches(QG.QKeySequence.Copy):
            ranges = self.selectedRanges()
            if ranges:
                r = ranges[0]
                QW.QApplication.clipboard().setText('\n'.join('\t'.join(
                    self.item(i,j).text() if self.item(i,j) else ''
                    for j in range(r.leftColumn(), min(1,r.rightColumn())+1))
                    for i in range(r.topRow(),r.bottomRow()+1)))
            return
        if event.key() == QC.Qt.Key_Delete:
            for index in self.selectedIndexes():
                if index.column() < 2:self.setItem(index.row(), index.column(), QW.QTableWidgetItem(''))
            return
        super().keyPressEvent(event)

    def paste_text(self, text):
        rows = list(csv.reader(io.StringIO(text), delimiter='\t'))
        row, col = max(0,self.currentRow()), max(0,self.currentColumn())
        if col > 1:return
        self.blockSignals(True)
        self.setRowCount(max(self.rowCount(), row+len(rows)))
        for i, values in enumerate(rows):
            for j, value in enumerate(values[:2-col]):
                self.setItem(row+i,col+j,QW.QTableWidgetItem(value))
        self.blockSignals(False)
        self.cellChanged.emit(row,col)


class MappingEditor(AdaptiveDialog):
    def __init__(self, mapping, known_names, parent=None, path=None):
        super().__init__(parent)
        self.known_names = set(known_names);self.result_mapping = None
        self.setWindowTitle('导入对应表 · 预览并编辑' if path else '编辑对应表')
        self.resize(900, 650)
        layout = QW.QVBoxLayout(self)
        layout.addWidget(note('项目名称 → 压力 / 温度 / X。双击编辑；可从 Excel 复制两列后 Ctrl+V 粘贴。空 X 保留为空，不自动补值。'))
        self.books = read_mapping_book(path) if path else None
        if self.books:
            layout.addWidget(note('来源：'+str(path)))
            form = QW.QFormLayout()
            self.sheet = QW.QComboBox();self.sheet.addItems(list(self.books))
            self.header = QW.QCheckBox('首行为表头（不作为数据）')
            self.key_column = QW.QComboBox();self.value_column = QW.QComboBox()
            form.addRow('工作表',self.sheet);form.addRow(self.header)
            form.addRow('项目名称列',self.key_column);form.addRow('X 数值列',self.value_column)
            layout.addLayout(form)
            layout.addWidget(note('选择工作表、表头或列时，会重新载入下方预览。确认导入后合并到当前对应表；同名项目覆盖，未列出的项目保留。'))
        self.grid = MappingGrid(0,3);self.grid.setHorizontalHeaderLabels(['项目名称','X 数值','匹配 / 检查'])
        self.grid.setSelectionMode(QW.QAbstractItemView.ExtendedSelection)
        self.grid.horizontalHeader().setSectionResizeMode(QW.QHeaderView.Stretch)
        self.grid.setMinimumSize(450,200);layout.addWidget(self.grid,1)
        row = QW.QHBoxLayout();row.addWidget(button('新增行',self.add_row));row.addWidget(button('删除选中行',self.delete_rows));row.addStretch();layout.addLayout(row)
        self.message = note('');layout.addWidget(self.message)
        box = QW.QDialogButtonBox(QW.QDialogButtonBox.Ok|QW.QDialogButtonBox.Cancel)
        self.ok = box.button(QW.QDialogButtonBox.Ok);self.ok.setText('确认导入' if path else '保存修改')
        box.button(QW.QDialogButtonBox.Cancel).setText('取消');box.accepted.connect(self.accept);box.rejected.connect(self.reject);layout.addWidget(box)
        self.grid.cellChanged.connect(self.validate)
        if self.books:
            self.sheet.currentIndexChanged.connect(self.load_sheet)
            self.header.toggled.connect(self.columns_changed)
            self.key_column.currentIndexChanged.connect(self.load_columns)
            self.value_column.currentIndexChanged.connect(self.load_columns)
            self.load_sheet()
        else:
            self.fill([[key,'' if value is None else str(value)] for key,value in mapping.items()])

    def load_sheet(self, *args):
        self.header.blockSignals(True);self.header.setChecked(has_header(self.books[self.sheet.currentText()]));self.header.blockSignals(False)
        self.columns_changed()

    def columns_changed(self, *args):
        rows = self.books[self.sheet.currentText()]
        count = max((len(r) for r in rows),default=2)
        for combo in (self.key_column,self.value_column):
            combo.blockSignals(True);combo.clear()
            for i in range(count):
                title = str(rows[0][i]) if self.header.isChecked() and rows and i<len(rows[0]) else ''
                combo.addItem(f'第 {i+1} 列'+(' · '+title if title else ''))
        self.key_column.setCurrentIndex(0);self.value_column.setCurrentIndex(1 if count>1 else 0)
        for combo in (self.key_column,self.value_column):combo.blockSignals(False)
        self.load_columns()

    def load_columns(self, *args):
        rows = self.books[self.sheet.currentText()][1 if self.header.isChecked() else 0:]
        a,b = self.key_column.currentIndex(), self.value_column.currentIndex()
        self.fill([[str(row[i]) if i<len(row) else '' for i in (a,b)] for row in rows])

    def fill(self, rows):
        self.grid.blockSignals(True);self.grid.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,value in enumerate(row):self.grid.setItem(i,j,QW.QTableWidgetItem(value))
        self.grid.blockSignals(False);self.validate()

    def rows(self):
        return [[self.grid.item(i,j).text() if self.grid.item(i,j) else '' for j in range(2)] for i in range(self.grid.rowCount())]

    def validate(self, *args):
        mapping, errors, matches = parse_mapping(self.rows(),self.known_names)
        if self.books and self.key_column.currentIndex()==self.value_column.currentIndex():
            errors.insert(0,(0,0,'项目名称列与 X 数值列必须选择不同列。'))
        self.grid.blockSignals(True)
        for i in range(self.grid.rowCount()):
            for j in range(2):
                cell=self.grid.item(i,j)
                if cell:cell.setBackground(QG.QBrush());cell.setForeground(QG.QBrush());cell.setToolTip('')
            item=QW.QTableWidgetItem(matches[i]);item.setFlags(item.flags() & ~QC.Qt.ItemIsEditable);self.grid.setItem(i,2,item)
        for i,j,message in errors:
            cell=self.grid.item(i,j)
            if cell:cell.setBackground(QG.QColor('#FFDAD6'));cell.setForeground(QG.QColor('#762323'));cell.setToolTip(message)
        self.grid.blockSignals(False)
        self.ok.setEnabled(not errors)
        self.message.setText(errors[0][2]+f' 共 {len(errors)} 处待修正。' if errors else f'共 {len(mapping)} 个项目；{sum(k not in self.known_names for k in mapping)} 个未匹配名称将保留。点击确认后才更新当前项目。')
        return mapping,errors

    def add_row(self):
        self.grid.insertRow(self.grid.rowCount())
        self.grid.setItem(self.grid.rowCount()-1,0,QW.QTableWidgetItem(''))
        self.grid.setItem(self.grid.rowCount()-1,1,QW.QTableWidgetItem(''))
        self.validate();self.grid.setCurrentCell(self.grid.rowCount()-1,0)
        self.grid.editItem(self.grid.item(self.grid.rowCount()-1,0))

    def delete_rows(self):
        for row in sorted({i.row() for i in self.grid.selectedIndexes()},reverse=True):self.grid.removeRow(row)
        self.validate()

    def accept(self):
        mapping,errors=self.validate()
        if errors:return
        self.result_mapping=mapping
        super().accept()
