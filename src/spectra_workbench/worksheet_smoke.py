"""Exercise linked worksheets and screen-only zoom in the packaged application."""
from pathlib import Path
import json,traceback,copy
import numpy as np
from PyQt5 import QtCore as QC,QtWidgets as QW
from .core import Project


def verify_worksheet(app,w,runtime):
    folder=Path(runtime)/'工作表验证';folder.mkdir(parents=True,exist_ok=True);checks=[]
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(3):app.processEvents()
    try:
        x=np.arange(1.,7.);paths=[]
        for j in range(2):
            path=folder/f'synthetic-{j}.csv';np.savetxt(path,np.c_[x,x*(j+1),x*3,x*4],delimiter=',',header='X,Y,Peak1,Peak2',comments='');paths.append(path)
        group=w.import_paths(paths,[(0,1)],'工作表合成验证');w.sheet_source_sid=None;w.show_sheet();pump();m=w.sheet_model
        check(m.columnCount()==3,'shared X and two Y columns');check(m.rowCount()==10,'four metadata rows plus six numeric rows')
        check(all(m.data(m.index(r,0),QC.Qt.TextAlignmentRole)==int(QC.Qt.AlignCenter) and m.data(m.index(r,0),QC.Qt.FontRole).bold() for r in range(4)),'all four metadata rows bold and centered')
        check(m.data(m.index(4,0),QC.Qt.TextAlignmentRole)&QC.Qt.AlignRight,'numeric rows right aligned')
        check(m.linked(0) and m.linked(1),'source markers are active')
        before=copy.deepcopy(group['worksheet']);fig=w.figures()[0];inputs=list(fig['inputs']);arrays={s.id:s.data.y.copy() for s in w.project.spectra}
        first=w.project.spectra[0];w.sheet_source_sid=first.id;w.update_sheet();check(m.columnCount()==4 and bool(m.source_table),'individual original table shows all imported columns')
        check(m.flags(m.index(4,1))&QC.Qt.ItemIsEditable,'project imported source data editable')
        w.edit_source_range();w.range_right.setValue(4);w.apply_source_range();w.sheet_source_sid=None;w.update_sheet();check(m.columnCount()==5,'range expansion adds two columns')
        check(m.records[4]['id']==before['columns'][2]['id'],'old third column moves to E with the same ID');check(fig['inputs']==inputs,'existing figure inputs unchanged')
        for sid,y in arrays.items():check(np.array_equal(w.project.spectrum(sid).data.y,y,equal_nan=True),'existing scientific data unchanged '+sid)
        w.sheet.horizontalHeader().select_columns(1,2);w.unlink_sheet_columns();check(not m.linked(1) and not m.linked(2),'multi-column unlink removes source markers')
        w.undo();check(m.linked(1) and m.linked(2),'unlink undo restores source markers');w.redo();check(not m.linked(1),'unlink redo')
        w.undo();w.open_figure(fig['id']);pump();w.plot.canvas.draw();pump();limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());size=w.plot.figure.get_size_inches().copy()
        w.page_view.zoom_in();w.page_view.zoom_in();pump();check((w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits,'page zoom leaves coordinate limits unchanged');check(np.allclose(w.plot.figure.get_size_inches(),size),'page zoom leaves scientific page size unchanged');w.zoom_page('reset');check(w.page_view.factor==1.,'page view reset to 100 percent')
        w.show_sheet();check(w.active_figure==fig['id'],'table view retains return path to independent figure')
        w.path=folder/'worksheet-roundtrip.spectra';check(w.save(),'save complete project');loaded=Project.load(w.path);record=loaded.groups[0]['worksheet'];check(len(record['columns'])==5 and record['columns'][4]['id']==before['columns'][2]['id'],'roundtrip preserves inserted order and stable identities');check(len(loaded.sources)==2,'roundtrip embeds original file bytes')
        (folder/'report.json').write_text(json.dumps(dict(status='passed',count=len(checks),checks=checks,synthetic_data=True),ensure_ascii=False,indent=2),encoding='utf-8');w.dirty=False;w.close();app.exit(0)
    except Exception:
        (folder/'report.json').write_text(json.dumps(dict(status='failed',checks=checks,traceback=traceback.format_exc()),ensure_ascii=False,indent=2),encoding='utf-8');w.dirty=False;w.close();app.exit(1)
