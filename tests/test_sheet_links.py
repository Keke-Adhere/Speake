import copy
import io
import numpy as np
import pandas as pd
import pytest
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW
from spectra_workbench.core import Project
from spectra_workbench.speake_import import import_mapped
from spectra_workbench.speake_data import ensure_workspace
from spectra_workbench import sheet_links as links


def sample_project(tmp_path):
    p=Project();state=ensure_workspace(p);g=p.add_group('同温数据');g.update(speake_project=state['active_project'],stage='raw')
    for name,frame in [('first',pd.DataFrame({'X':[1,2,3,4],'Y':[4,5,6,7],'Peak1':[8,np.nan,10,11],'Peak2':[12,13,14,15]})),('second',pd.DataFrame({'X':[1,2,3,4],'Y':[20,21,22,23]}))]:
        file=tmp_path/(name+'.csv');frame.to_csv(file,index=False);spectra,table,key=import_mapped(file,frame,[(0,1)])
        for sp in spectra:sp.metadata['group_id']=g['id'];p.spectra.append(sp)
        p.tables.append(table);p.sources[key]=file.read_bytes()
    return p,g


def test_expansion_inserts_without_rebinding_existing_curves(tmp_path):
    p,g=sample_project(tmp_path);sheet=links.ensure_sheet(p,g);old=copy.deepcopy(sheet);ids=[s.id for s in p.spectra];arrays={s.id:(s.data.x.copy(),s.data.y.copy()) for s in p.spectra}
    p.settings['speake']['figures']=[dict(id='old-figure',inputs=list(ids),project=g['speake_project'])]
    made=links.expand(p,g,sheet['blocks'][0]['id'],0,3)
    assert len(made)==2 and len(sheet['columns'])==5
    assert [c['id'] for c in sheet['columns'][:2]]==[c['id'] for c in old['columns'][:2]]
    assert sheet['columns'][4]['id']==old['columns'][2]['id'] and links.letter(4)=='E'
    assert p.settings['speake']['figures'][0]['inputs']==ids
    for sid,(x,y) in arrays.items():np.testing.assert_array_equal(p.spectrum(sid).data.x,x);np.testing.assert_array_equal(p.spectrum(sid).data.y,y)
    assert np.isnan(p.spectrum(made[0]).data.y[1])
    assert links.expand(p,g,sheet['blocks'][0]['id'],0,3)==[]


def test_unlink_preserves_values_ids_and_roundtrip(tmp_path):
    p,g=sample_project(tmp_path);sheet=links.ensure_sheet(p,g);chosen=sheet['columns'][1:];before=[links.values(p,c).copy() for c in chosen];identifiers=[c['id'] for c in chosen]
    assert links.unlink(p,g,identifiers)==2
    assert all(c['source'] is None for c in chosen)
    for col,array in zip(chosen,before):np.testing.assert_array_equal(links.values(p,col),array)
    path=tmp_path/'saved.spectra';p.save(path);loaded=Project.load(path);after=links.ensure_sheet(loaded,loaded.groups[0])
    assert [c['id'] for c in after['columns'][1:]]==identifiers
    assert len(loaded.sources)==2 and all(c['source'] is None for c in after['columns'][1:])
    assert links.linked_indices(loaded,loaded.groups[0],loaded.tables[0]['id'])==[0]


def test_invalid_expansion_is_atomic_and_shrink_is_explicit(tmp_path):
    p,g=sample_project(tmp_path);sheet=links.ensure_sheet(p,g);block=sheet['blocks'][0];before=copy.deepcopy(sheet);count=len(p.spectra)
    with pytest.raises(ValueError):links.expand(p,g,block['id'],1,3)
    assert sheet==before and len(p.spectra)==count
    p.tables[0]['rows'][1][0]=1
    with pytest.raises(ValueError):links.expand(p,g,block['id'],0,3)
    assert sheet==before and len(p.spectra)==count


def test_nonadjacent_source_columns_keep_separate_blocks(tmp_path):
    p,g=sample_project(tmp_path);sp=copy.deepcopy(p.spectra[0]);sp.id='sparse-extra';sp.metadata['y_index']=3;p.spectra.append(sp)
    sheet=links.ensure_sheet(p,g);blocks=[b for b in sheet['blocks'] if b['table']==p.tables[0]['id']]
    assert len(blocks)==2
    original_id=sheet['columns'][-1]['id'];links.expand(p,g,blocks[0]['id'],0,2)
    assert sheet['columns'][-1]['id']==original_id


@pytest.fixture(scope='module')
def window(tmp_path_factory):
    from spectra_workbench.speake import SpeakeWorkbench
    app=QW.QApplication.instance();w=SpeakeWorkbench();w.timer.stop();p,g=sample_project(tmp_path_factory.mktemp('native-sheet'));w.project=p;w.reset_workspace();w.active_group=g['id'];w.current_sid=p.spectra[0].id;w.show_sheet();w.show();app.processEvents()
    yield app,w,g
    w.dirty=False;w.close();w.deleteLater();app.sendPostedEvents(None,QC.QEvent.DeferredDelete);app.processEvents()


def test_native_headers_sources_and_additive_range_undo(window):
    app,w,g=window;m=w.sheet_model
    assert m.columnCount()==3 and m.rowCount()==8
    for row in range(4):
        i=m.index(row,0);assert m.data(i,QC.Qt.TextAlignmentRole)==int(QC.Qt.AlignCenter);assert m.data(i,QC.Qt.FontRole).bold()
    assert m.data(m.index(4,0),QC.Qt.TextAlignmentRole)&QC.Qt.AlignRight
    assert not m.data(m.index(4,0),QC.Qt.FontRole).bold()
    old_color=m.data(m.index(0,0),QC.Qt.BackgroundRole).name();g['worksheet']['columns'][0]['format']['background']='#fce8e6';w.update_sheet()
    assert m.data(m.index(0,0),QC.Qt.BackgroundRole).name()==old_color
    assert m.data(m.index(4,0),QC.Qt.BackgroundRole).name()=='#fce8e6'
    old_inputs=copy.deepcopy(w.figures()[0]['inputs']);w.sheet_source_sid=p_sid=w.project.spectra[0].id;w.update_sheet()
    assert m.source_table and m.columnCount()==4 and m.linked_columns=={0,1}
    assert m.flags(m.index(4,1))&QC.Qt.ItemIsEditable
    w.edit_source_range();header=w.sheet.horizontalHeader()
    def mouse(kind,x,button,buttons):QW.QApplication.sendEvent(header.viewport(),QG.QMouseEvent(kind,QC.QPointF(x,header.height()/2),button,buttons,QC.Qt.NoModifier))
    end=header.sectionViewportPosition(1)+header.sectionSize(1)-2
    mouse(QC.QEvent.MouseButtonPress,end,QC.Qt.LeftButton,QC.Qt.LeftButton)
    mouse(QC.QEvent.MouseMove,header.sectionViewportPosition(3)+header.sectionSize(3)/2,QC.Qt.NoButton,QC.Qt.LeftButton)
    mouse(QC.QEvent.MouseButtonRelease,header.sectionViewportPosition(3)+header.sectionSize(3)/2,QC.Qt.LeftButton,QC.Qt.NoButton)
    assert w.range_right.value()==4
    w.apply_source_range()
    w.sheet_source_sid=None;w.update_sheet();assert m.columnCount()==5;assert w.figures()[0]['inputs']==old_inputs
    w.undo();assert m.columnCount()==3
    w.redo();assert m.columnCount()==5
    before=m.array(1).copy();start=header.sectionViewportPosition(1)+header.sectionSize(1)/2;end=header.sectionViewportPosition(2)+header.sectionSize(2)/2
    mouse(QC.QEvent.MouseButtonPress,start,QC.Qt.LeftButton,QC.Qt.LeftButton);mouse(QC.QEvent.MouseMove,end,QC.Qt.NoButton,QC.Qt.LeftButton);mouse(QC.QEvent.MouseButtonRelease,end,QC.Qt.LeftButton,QC.Qt.NoButton)
    assert w.selected_sheet_columns()==[1,2]
    w.unlink_sheet_columns();assert not m.linked(1) and not m.linked(2);np.testing.assert_array_equal(m.array(1),before)
    w.undo();assert m.linked(1) and m.linked(2)
    w.sheet.horizontalHeader().select_columns(0,1);w.copy_sheet_selection();assert QW.QApplication.clipboard().text().splitlines()[0]=='1\t4'
    f=w.figures()[0];w.open_figure(f['id']);w.show_sheet();assert w.active_figure==f['id'];w.show_graph();assert w.active_figure==f['id']


def test_page_zoom_keeps_axes_scientific_size_and_data(window):
    app,w,g=window;w.open_figure(w.figures()[0]['id']);app.processEvents();w.plot.canvas.draw();app.processEvents()
    for action in w.page_zoom_actions.values():
        button=w.plot.toolbar.widgetForAction(action);assert button.isVisible();assert button.geometry().bottom()<=w.plot.toolbar.height()
    limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());size=w.plot.figure.get_size_inches().copy();data={s.id:s.data.y.copy() for s in w.project.spectra}
    before=io.BytesIO();w.plot.figure.savefig(before,format='png',dpi=100)
    for key in ('in','in','out','reset'):
        if key=='reset':w.zoom_page(key)
        else:getattr(w.page_view,'zoom_in' if key=='in' else 'zoom_out')()
        app.processEvents()
        np.testing.assert_allclose(w.plot.figure.get_size_inches(),size)
        assert (w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits
    assert w.page_view.factor==1.
    after=io.BytesIO();w.plot.figure.savefig(after,format='png',dpi=100);assert before.getvalue()==after.getvalue()
    for sp in w.project.spectra:np.testing.assert_array_equal(sp.data.y,data[sp.id])
