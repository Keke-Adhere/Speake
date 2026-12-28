"""Verify raw-only shared ordering and locked rendering in the shipped EXE."""
import copy
import io
import json
import traceback
from pathlib import Path

import numpy as np
from PyQt5 import QtCore as QC, QtWidgets as QW, QtTest
from matplotlib.backend_bases import MouseEvent

from .core import Project
from .speake_data import group_spectra
from . import sheet_links


def exercise(app, w, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(value, label):
        if not value:
            raise AssertionError(label)
        checks.append(label)

    def pump():
        for _ in range(3):
            app.processEvents()

    w.timer.stop()
    w.resize(1440, 960)
    x = np.linspace(500, 1600, 1101)
    y = [5 + 80 * np.exp(-.5 * ((x - center) / 12) ** 2) for center in (997, 1024, 970)]
    source = folder / 'synthetic_order.csv'
    np.savetxt(source, np.column_stack([x] + y), delimiter=',', header='X,A,B,C', comments='')
    group = w.import_paths([source], [(0, 1), (0, 2), (0, 3)], '合成共享排序')
    w.open_figure(w.figures()[0]['id'])
    w.scope.setCurrentIndex(1)
    a, b, c = w.workspace_spectra()
    original = {s.id: (s.data.id, s.data.x.copy(), s.data.y.copy()) for s in (a, b, c)}
    check(not w.curve_order_controls.isHidden(), 'raw stage has order arrows')
    w.set_stage('track')
    check(w.curve_order_controls.isHidden(), 'tracking curves are display only, without order arrows')
    tr = w.create_track('轨迹 1')
    w.snap.setChecked(False)
    w.manual_track(a, 997.)
    w.manual_track(c, 970.)
    w.draw()
    labels = lambda: [t for t in w.plot.ax.texts if (t.get_gid() or '').startswith('track-number:' + tr['id'])]
    check([t.get_text() for t in labels()] == ['1', '3'], 'unlocked peak labels match result rows including gaps')
    w.set_mode('idle')
    pump()
    w.grab().save(str(folder / '01_解锁轨迹.png'))
    w.toggle_track_lock(tr['id'])
    points = copy.deepcopy(tr['points'])
    w.draw()
    check(not labels(), 'locked trajectory hides all peak numbers')
    artists = [line for line in w.plot.ax.lines if (line.get_gid() or '').startswith(('track-point:', 'track-line:'))]
    check(bool(artists) and all(line.get_alpha() == .28 and line.get_color() == '#8b9097' for line in artists), 'locked points and helper lines are faded gray')
    check(all(np.isclose(line.get_markersize(), 2.4) for line in artists if (line.get_gid() or '').startswith('track-point:')), 'locked markers shrink from 3 to 2.4 pt')
    svg = io.StringIO()
    w.plot.figure.savefig(svg, format='svg')
    check('track-number:' + tr['id'] not in svg.getvalue(), 'exported SVG also omits locked numbers')
    w.page_view.set_zoom(4)
    pump()
    check(w.page_view.vector_item.isVisible() and not labels(), 'vector page zoom retains lock presentation')
    w.page_view.reset()
    pump()
    w.grab().save(str(folder / '02_锁定后淡化.png'))
    w.set_stage('raw')
    root = w.participants.topLevelItem(0)
    w.participants.clearSelection()
    root.child(2).setSelected(True)
    second = w.figures()[1]
    second['hidden'] = [b.id]
    colors = {s.id: w.curve_color(s) for s in (a, b, c)}
    check(w.move_curves(-1), 'raw reorder callback succeeds')
    expected = [a.id, c.id, b.id]
    check([s.id for s in group_spectra(w.project, group['id'])] == expected, 'data group members share raw order')
    check(all(f['inputs'] == expected for f in w.figures()), 'all figures follow raw order')
    check(second['hidden'] == [b.id], 'ordering preserves hidden identities')
    check({s.id: w.curve_color(s) for s in (a, b, c)} == colors, 'ordering preserves curve colors')
    columns = sheet_links.ensure_sheet(w.project, group)['columns']
    check([col['sid'] for col in columns if col['kind'] == 'Y'] == expected, 'summary Y columns follow group order')
    table = next(t for t in w.project.tables if t['id'] == tr['result_table'])
    check(table['rows'] == [[a.name, 997.], [c.name, 970.], [b.name, None]], 'locked result table follows order and retains missing row')
    check(tr['points'] == points, 'reordering never rewrites locked peak coordinates')
    check(all(s.data.id == original[s.id][0] and np.array_equal(s.data.x, original[s.id][1]) and np.array_equal(s.data.y, original[s.id][2]) for s in (a, b, c)), 'reordering preserves all scientific arrays and version IDs')
    check(w.offsets[a.id] < w.offsets[c.id] < w.offsets[b.id], 'first list entry stays at bottom of stack')
    w.undo()
    check(all(f['inputs'] == [a.id, b.id, c.id] for f in w.figures()) and table['rows'][1][1] is None, 'undo restores every figure and missing result position')
    w.redo()
    check([s.id for s in w.workspace_spectra()] == expected, 'redo restores shared order')
    for stage in ('clean', 'fit', 'track', 'plot'):
        w.set_stage(stage)
        check(w.curve_order_controls.isHidden() and w.move_curves(1) is False, stage + ' has no ordering entry or effective reorder callback')
    w.set_stage('track')
    pump()
    w.grab().save(str(folder / '03_追踪只显示.png'))
    w.collect_settings()
    path = folder / '合成示例_共享排序.spectra'
    w.project.save(path)
    w.project = Project.load(path)
    w.reset_workspace()
    loaded = w.project.tracks[0]
    check([s.id for s in w.workspace_spectra()] == expected and all(f['inputs'] == expected for f in w.figures()), 'reopening project preserves shared order')
    check(loaded['locked'] and w.track_order(loaded) == expected and not labels(), 'reopening retains lock and hidden numbers')
    second_track=w.create_track('轨迹 2')
    w.point_mark_button.click()
    def click_xy(x,y):
        w.plot.canvas.draw(); xy=w.plot.ax.transData.transform((x,y)); w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,*xy,button=1))
    middle=float(np.mean(w.plot.ax.get_ylim()))
    click_xy(1450.,middle)
    check(w.point_table.rowCount()==1 and not second_track['points'], 'free point placement away from curves is retained as an initial draft')
    check(w.final_table.isChecked(), 'first point in the sole method defaults to final table')
    w.add_draft_row()
    check(w.point_table.rowCount()==2 and not w.final_table.isChecked(), 'adding data clears final confirmation')
    point_ids=[n['id'] for n in w.draft_rows()]
    w.guide_button.click()
    check(w.point_table.rowCount()==0 and w.method_scope.method=='guide', 'guide method has its own empty point table and outline')
    a=w.project.spectrum(expected[0]); c=w.project.spectrum(expected[1])
    click_xy(997.,float(w.transform(a,np.interp(997.,a.data.x,a.data.y))))
    click_xy(970.,float(w.transform(c,np.interp(970.,c.data.x,c.data.y))))
    w.find_along_guide()
    check(w.draft()['view']=='result' and w.point_table.rowCount()==3, 'guide finding populates the five-row-window result table with missing placeholders')
    guide_table=second_track['result_table']
    w.point_mark_button.click()
    check([n['id'] for n in w.draft_rows()]==point_ids and w.method_scope.method=='points', 'switching methods restores the independent point draft')
    w.lock_draft_point(w.draft_rows()[0]['id'])
    check(w.all_point_lock.checkState()==QC.Qt.PartiallyChecked, 'point header displays a rounded partial-lock state')
    w.lock_all_points(True)
    check(w.all_point_lock.checkState()==QC.Qt.Checked, 'point header locks every row')
    w.lock_all_points(False)
    w.draft()['selected']=w.draft_rows()[1]['id']; left=w.draft_rows()[0]['x']; right=w.draft_rows()[1]['x']; w.add_draft_row(True)
    check(np.isclose(w.draft_rows()[1]['x'],(left+right)/2), 'inserting above a selected row uses the neighbouring midpoint')
    QtTest.QTest.keyClick(w.point_table,QC.Qt.Key_Delete)
    check(w.point_table.rowCount()==2, 'Delete removes the selected table point')
    w.undo(); check(w.point_table.rowCount()==3, 'table deletion can be undone')
    w.redo(); check(w.point_table.rowCount()==2, 'table deletion can be redone')
    check(w.current_draft_table(second_track)[1]==['峰序号','X','Y'], 'active initial draft exports initial coordinates rather than another method result')
    original_get=QW.QInputDialog.getText
    QW.QInputDialog.getText=lambda *args,**kwargs:('合成独立追踪表',True)
    try:snapshot=w.save_trace_snapshot()
    finally:QW.QInputDialog.getText=original_get
    check(snapshot['source']['kind']=='speake_track_snapshot' and 'track' not in snapshot['source'], 'saved trace snapshot has no editable live link to its source track')
    w.open_figure(w.figures()[0]['id']); w.activate_track(second_track['id']); w.set_mode('idle'); w.resize(1600,1260); pump()
    w.grab().save(str(folder/'04_正式点表与双页.png'))
    w.collect_settings(); w.project.save(folder/'合成示例_双页点表.spectra'); restored=Project.load(folder/'合成示例_双页点表.spectra')
    drafts=restored.tracks[1]['editor']['drafts']
    check(len(drafts['points']['initial'])==2 and len(drafts['guide']['initial'])==2 and drafts['guide']['result_table']==guide_table, 'complete project embeds both drafts and the guide result document')
    return dict(status='passed', count=len(checks), checks=checks, synthetic_data_only=True)


def verify_order(app, window, runtime):
    folder = Path(runtime) / '共享排序与锁定验证'
    folder.mkdir(parents=True, exist_ok=True)
    try:
        report = exercise(app, window, folder)
        code = 0
    except Exception:
        report = dict(status='failed', traceback=traceback.format_exc())
        code = 1
    (folder / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    window.dirty = False
    window.close()
    app.exit(code)
