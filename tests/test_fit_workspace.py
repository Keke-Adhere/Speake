import copy,time
import numpy as np
import pandas as pd
import pytest
from PyQt5 import QtWidgets as QW
from PyQt5.QtTest import QTest
from spectra_workbench import reference_peaks as rp
from spectra_workbench.baseline import anchor_baseline
from spectra_workbench.core import Project,Spectrum,profile
from spectra_workbench.speake import SpeakeWorkbench

def test_csv_wide_utf8_and_missing(tmp_path):
    p=tmp_path/'peaks.csv';p.write_text('压力,Peak 1,Peak 2,Peak 1 Height,Peak 2 Height\n40,12,10,3,4\n50,,11,,5\n',encoding='utf-8-sig')
    frame=rp.load(p);guess=rp.infer(frame);rows,_=rp.normalize(frame,guess)
    assert not guess['ambiguous'] and guess['positions']==[1,2]
    assert [(r['condition'],r['family'],r['x']) for r in rows]==[(40.,2,12.),(40.,1,10.),(50.,1,11.)]
    assert rows[0]['height']==3 and len(rows)==3

def test_excel_sheets_and_long_ids(tmp_path):
    p=tmp_path/'peaks.xlsx'
    with pd.ExcelWriter(p,engine='openpyxl') as writer:
        pd.DataFrame({'温度':[100,100,200],'peak_id':[2,1,1],'峰位':[13,12,12.5],'峰高':[4,5,6]}).to_excel(writer,sheet_name='结果',index=False)
        pd.DataFrame({'P':[1],'Peak 1':[20]}).to_excel(writer,sheet_name='另一表',index=False)
    assert rp.sheets(p)==['结果','另一表'];frame=rp.load(p);guess=rp.infer(frame);assert guess['layout']=='long'
    guess['numbering']='identity';rows,_=rp.normalize(frame,guess);assert [r['family'] for r in rows]==[2,1,1]

def test_headerless_text_ambiguity_and_string_conditions(tmp_path):
    p=tmp_path/'a.tsv';p.write_text('40\t12\t13\n50\t14\t15\n',encoding='utf-8');frame=rp.load(p);assert len(frame)==2 and rp.infer(frame)['ambiguous']
    p.write_text('光谱\t峰位\na\t12\nb\t13\n',encoding='utf-8');frame=rp.load(p);assert len(frame)==2;assert rp.normalize(frame,rp.infer(frame))[0][0]['condition']=='a'

def test_duplicate_condition_requires_choice():
    x=np.arange(20.);spectra=[Spectrum.create(str(i),x,x,{'sequence_value':40}) for i in range(2)]
    rows=[dict(condition=40.,x=10.,height=None,family=1)]
    matches,issues=rp.match_conditions(rows,spectra);assert not matches and len(issues)==1
    assert rp.bind_rows(rows,{'40.0':spectra[1].id})[0]['sid']==spectra[1].id
    with pytest.raises(ValueError):rp.bind_rows(rows,{})
    spectra[0].metadata['sequence_unit']='K'
    assert rp.incompatible_condition('压力 (GPa)',spectra)

def test_control_curve_is_not_interpolating_and_keeps_dimensions():
    points=[[0,0],[2,8],[5,-1],[8,7],[10,0]];x=np.linspace(0,10,501);y=anchor_baseline(x,points,'control')
    assert y.shape==x.shape and np.isfinite(y).all();assert abs(np.interp(2,x,y)-8)>1
    assert y[0]==0 and y[-1]==0

def test_native_fit_reference_locks_history_and_project(tmp_path,monkeypatch):
    app=QW.QApplication.instance();errors=[];monkeypatch.setattr(QW.QMessageBox,'warning',lambda *args:errors.append(str(args[-1])))
    w=SpeakeWorkbench();w.timer.stop()
    try:
        p=Project();g=p.add_group('测试');x=np.linspace(0,100,501)
        for i,value in enumerate((40,60,80)):
            p.spectra.append(Spectrum.create(f'{value}GPa',x,10+profile(x,'Gaussian',30,40+i,8)+profile(x,'Gaussian',20,65+i,10),dict(group_id=g['id'],sequence_value=value)))
        w.project=p;w.reset_workspace();w.set_stage('fit');w.model.setCurrentText('Gaussian')
        for i,sp in enumerate(w.fit_members()):
            sp.metadata['manual_baseline']=dict(source_step=sp.data.id,method='constant',anchors=[[0,10],[100,10]],confirmed=True)
            for j,center in enumerate((40+i,65+i)):
                w.fit_add_peak(center,sp);sp.metadata['initial_peaks'][-1].update(width=8 if j==0 else 10,height=30 if j==0 else 20)
        w.draw();app.processEvents();assert len(w.fit_rows())==6
        assert w.fit_grid.maximumHeight()==193
        w.fit_lock_column(None);assert not w.fit_current_button.isEnabled() and not w.fit_all_button.isEnabled()
        sp=w.current();peak=w.initial_peaks(sp)[0];w.fit_lock_peak(sp.id,peak['id'],'height');assert w.fit_current_button.isEnabled()
        fixed=(peak['center'],peak['width']);w.fit_parameter(sp,peak['id'],'height',25);w.run_fit(True);until=time.monotonic()+30
        while w.busy and time.monotonic()<until:QTest.qWait(20)
        assert not w.busy and not errors,errors;result=w.latest_fit(sp);assert result and result['rmse']<1e-5
        assert (w.initial_peaks(sp)[0]['center'],w.initial_peaks(sp)[0]['width'])==fixed
        assert np.allclose(result['total_fit_on_input'],np.asarray(result['fitted'])+10)
        w.stage='plot';w.draw();expected=w.transform(sp,result['total_fit_on_input'])
        assert any(line.get_label().startswith('_') and len(line.get_ydata())==len(expected) and np.allclose(line.get_ydata(),expected) for line in w.plot.ax.lines)
        w.stage='fit';w.draw()
        before=copy.deepcopy(w.initial_peaks(sp));w._fit_selection=[before[0]['id'],before[1]['id']];w.fit_swap()
        assert [q['center'] for q in w.initial_peaks(sp)]==[q['center'] for q in before]
        w.current_view()['annotations']=[dict(id='unrelated',text='保留',position=[.1,.1])]
        w.fit_undo();assert w.current_view()['annotations'][0]['text']=='保留'
        # Reference import is embedded and does not mutate fit parameters.
        path=tmp_path/'reference.csv';path.write_text('压力,Peak 1,Peak 2\n40,39.8,65.5\n60,41,66\n80,42,67\n',encoding='utf-8')
        old=copy.deepcopy([s.metadata['initial_peaks'] for s in w.fit_members()]);bound=w.import_reference_peaks(path,interactive=False)
        assert len(bound)==6;assert old==[s.metadata['initial_peaks'] for s in w.fit_members()]
        assert w.fit_reference_check.text()=='导入参考峰位';assert w.fit_reference_path.isEnabled()
        record=w.current_view()['fit_reference'];assert p.sources[record['source_key']]==path.read_bytes()
        assert '/' not in w.fit_reference_path.text() and '\\' not in w.fit_reference_path.text()
        directories=[];monkeypatch.setattr(QW.QFileDialog,'getOpenFileName',lambda *args:(directories.append(args[2]) or ('','')));w.choose_reference_peaks();assert directories==[str(path)]
        w.fit_reference_path.resize(90,29);w.fit_reference_path.show_filename('很长的参考峰位文件名用于确认前缀显示.xlsx');assert w.fit_reference_path.text().startswith('很长') and w.fit_reference_path.text().endswith('…')
        from spectra_workbench.reference_dialog import ReferenceImportDialog
        book=tmp_path/'multi.xlsx'
        with pd.ExcelWriter(book,engine='openpyxl') as writer:
            pd.DataFrame({'说明':['无数据']}).to_excel(writer,sheet_name='说明',index=False)
            pd.DataFrame({'压力':[40,60,80],'Peak 1':[40,41,42]}).to_excel(writer,sheet_name='数据',index=False)
        dialog=ReferenceImportDialog(book,w.fit_members(),w);assert dialog.frame is None
        dialog.sheet.setCurrentIndex(1);assert len(dialog.values()[0])==3;dialog.deleteLater()
        w.fit_reference_toggled(False);assert not w.current_view()['fit_reference_enabled']
        # Cross-spectrum identity swaps are always rejected.
        w._fit_selection=[w.initial_peaks(w.fit_members()[0])[0]['id'],w.initial_peaks(w.fit_members()[1])[0]['id']]
        with pytest.raises(ValueError,match='跨谱'):w.fit_swap()
        w._fit_selection=[];w.draw();app.processEvents()
    finally:
        w.dirty=False;w.timer.stop();w.close();app.processEvents()
