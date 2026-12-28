"""Raw-only order, downstream identity, lock display and project roundtrips."""
import copy
import io

import numpy as np
import pytest
from PyQt5 import QtCore as QC, QtWidgets as QW
from matplotlib.figure import Figure

from spectra_workbench.core import Project
from spectra_workbench.curve_order import apply_raw_order, order_snapshot, restore_order
from spectra_workbench.speake import SpeakeWorkbench
from spectra_workbench.speake_data import group_spectra
from spectra_workbench import sheet_links


@pytest.fixture
def w(tmp_path):
    window = SpeakeWorkbench()
    window.timer.stop()
    window.error = lambda e: (_ for _ in ()).throw(RuntimeError(str(e)))
    x = np.linspace(500, 1600, 1101)
    ys = [5 + 80 * np.exp(-.5 * ((x - center) / 12) ** 2)
          for center in (997, 1024, 970)]
    source = tmp_path / 'shared.csv'
    np.savetxt(source, np.column_stack([x] + ys), delimiter=',', header='X,A,B,C', comments='')
    group = window.import_paths([source], [(0, 1), (0, 2), (0, 3)], '共享排序')
    window.active_group = group['id']
    window.open_figure(window.figures()[0]['id'])
    window.show()
    window.resize(1440, 960)
    QW.QApplication.processEvents()
    yield window, group
    window.dirty = False
    window.close()
    window.deleteLater()
    QW.QApplication.sendPostedEvents(None, QC.QEvent.DeferredDelete)


def select(w, *ids):
    root = w.participants.topLevelItem(0)
    w.participants.clearSelection()
    for i in range(root.childCount()):
        root.child(i).setSelected(root.child(i).data(0, QC.Qt.UserRole) in ids)


def test_raw_order_updates_groups_all_figures_columns_and_locked_results(w, tmp_path):
    w, group = w
    a, b, c = w.workspace_spectra()
    original = {s.id: (s.data.id, s.data.x.copy(), s.data.y.copy()) for s in (a, b, c)}
    sheet = sheet_links.ensure_sheet(w.project, group)
    column_ids = {col['sid']: col['id'] for col in sheet['columns'] if col['kind'] == 'Y'}
    x_column = sheet['columns'][0]['id']
    independent = dict(id='manual', kind='Y', role='Y', values=[1.], long_name='独立列', unit='', comment='', formula='', format={})
    sheet['columns'].insert(2, independent)
    w.set_stage('track')
    tr = w.create_track('已确认轨迹')
    w.snap.setChecked(False)
    w.manual_track(a, 997)
    w.manual_track(c, 970)
    w.set_track_lock(tr, True)
    points = copy.deepcopy(tr['points'])
    second = w.figures()[1]
    second['hidden'] = [b.id]
    second['view']['free_offsets'] = {a.id: 0., b.id: 15., c.id: 42.}
    w.set_stage('raw')
    colors = {s.id: w.curve_color(s) for s in (a, b, c)}
    select(w, c.id)
    assert w.move_curves(-1)
    expected = [a.id, c.id, b.id]
    assert [s.id for s in group_spectra(w.project, group['id'])] == expected
    assert all(f['inputs'] == expected for f in w.figures())
    assert second['hidden'] == [b.id]
    assert second['view']['free_offsets'] == {a.id: 0., c.id: 15., b.id: 42.}
    assert [col['id'] for col in sheet['columns']] == [x_column, column_ids[a.id], 'manual', column_ids[c.id], column_ids[b.id]]
    assert {s.id: w.curve_color(s) for s in (a, b, c)} == colors
    table = next(t for t in w.project.tables if t['id'] == tr['result_table'])
    assert table['rows'] == [[a.name, 997.], [c.name, 970.], [b.name, None]]
    assert tr['points'] == points and tr['locked']
    for sp in (a, b, c):
        version, x, y = original[sp.id]
        assert sp.data.id == version
        np.testing.assert_array_equal(sp.data.x, x)
        np.testing.assert_array_equal(sp.data.y, y)
    w.undo()
    assert all(f['inputs'] == [a.id, b.id, c.id] for f in w.figures())
    assert table['rows'] == [[a.name, 997.], [b.name, None], [c.name, 970.]]
    w.redo()
    assert [s.id for s in w.workspace_spectra()] == expected
    w.collect_settings()
    path = tmp_path / 'reordered.spectra'
    w.project.save(path)
    loaded = Project.load(path)
    w.project = loaded
    w.reset_workspace()
    assert [s.id for s in w.workspace_spectra()] == expected
    assert all(f['inputs'] == expected for f in w.figures())
    assert next(t for t in loaded.tables if t['id'] == table['id'])['rows'] == table['rows']
    w.set_stage('track')
    assert w.track_order(loaded.tracks[0]) == expected


def test_order_controls_and_callbacks_exist_only_in_raw(w):
    w, _ = w
    a, b, c = w.workspace_spectra()
    for stage in ('clean', 'fit', 'track', 'plot'):
        w.set_stage(stage)
        assert w.curve_order_controls.isHidden()
        before = order_snapshot(w.project, w.workspace_state, w.active_project)
        commands = len(w.command_past)
        select(w, c.id)
        assert w.move_curves(-1) is False
        assert order_snapshot(w.project, w.workspace_state, w.active_project) == before
        assert len(w.command_past) == commands
    w.set_stage('raw')
    assert not w.curve_order_controls.isHidden()
    select(w, b.id, c.id)
    assert w.move_curves(-1)
    assert w.figure_record()['inputs'] == [b.id, c.id, a.id]
    w.draw()
    assert w.offsets[b.id] < w.offsets[c.id] < w.offsets[a.id]
    commands = len(w.command_past)
    assert w.move_curves(-1) is False
    assert len(w.command_past) == commands


def test_locked_tracks_hide_numbers_and_fade_without_mutating_peaks(w):
    w, _ = w
    w.set_stage('track')
    tr = w.create_track('显示核验')
    a, b, c = w.workspace_spectra()
    w.snap.setChecked(False)
    w.manual_track(a, 997)
    w.manual_track(c, 970)
    w.draw()
    labels = lambda ax: [t for t in ax.texts if (t.get_gid() or '').startswith('track-number:' + tr['id'])]
    assert [t.get_text() for t in labels(w.plot.ax)] == ['1', '3']
    unlocked = next(l for l in w.plot.ax.lines if l.get_gid() == 'track-point:' + tr['id'] + ':' + a.id)
    original_size = unlocked.get_markersize()
    w.set_track_lock(tr, True)
    before = copy.deepcopy(tr['points'])
    w.draw()
    assert not labels(w.plot.ax)
    for line in w.plot.ax.lines:
        if (line.get_gid() or '').startswith(('track-point:', 'track-line:')):
            assert line.get_alpha() == .28 and line.get_color() == '#8b9097'
            if line.get_gid().startswith('track-point:'):
                assert line.get_markersize() < original_size
    fig = Figure()
    ax = fig.subplots()
    w.render_peak_tracks(ax, interactive=False)
    assert not labels(ax)
    svg = io.StringIO()
    fig.savefig(svg, format='svg')
    assert 'track-number:' + tr['id'] not in svg.getvalue()
    w.page_view.set_zoom(4)
    QW.QApplication.processEvents()
    assert not labels(w.plot.ax)
    assert tr['points'] == before
    w.set_track_lock(tr, False)
    w.draw()
    assert len(labels(w.plot.ax)) == 2


def test_locked_unresolved_guide_stays_visible_without_numbers(w):
    w, _ = w
    w.set_stage('track')
    tr = w.create_track('引导草稿')
    a, b, c = w.workspace_spectra()
    tr['anchors'] = [dict(sid=a.id, x=997.), dict(sid=c.id, x=970.)]
    tr['show_guides'] = True
    w.set_track_lock(tr, True)
    w.draw()
    guides = [l for l in w.plot.ax.lines if (l.get_gid() or '').startswith('track-guide:' + tr['id'])]
    assert len(guides) == 1 and guides[0].get_alpha() == .28
    assert not any((t.get_gid() or '').startswith('track-number:') for t in w.plot.ax.texts)


def test_order_keeps_independent_xy_pairs_and_other_projects(w):
    w, group = w
    a, b, c = w.workspace_spectra()
    sheet_links.merge_common_x(w.project, group, False)
    other = w.project.add_group('另一个项目')
    other['speake_project'] = 'unrelated'
    second = copy.deepcopy(w.figures()[0])
    second.update(id='unrelated-figure', project='unrelated')
    w.workspace_state['figures'].append(second)
    before_other = copy.deepcopy(second)
    before = order_snapshot(w.project, w.workspace_state, w.active_project)
    apply_raw_order(w.project, w.workspace_state, w.active_project, [c.id, a.id, b.id])
    columns = group['worksheet']['columns']
    assert [(col['sid'], col['kind']) for col in columns] == [(s.id, k) for s in (c, a, b) for k in ('X', 'Y')]
    assert second == before_other
    restore_order(w.project, w.workspace_state, before)
    assert [(col['sid'], col['kind']) for col in group['worksheet']['columns']] == [(s.id, k) for s in (a, b, c) for k in ('X', 'Y')]
