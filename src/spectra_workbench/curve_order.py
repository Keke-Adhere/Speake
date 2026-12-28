"""One raw-data order shared by groups, figures and identity-based tracks.

Only presentation and membership order change. Spectrum objects, source values,
column IDs, hidden inputs and peak records stay attached to their original IDs.
"""
import copy

from .tracking_data import ordered_track_ids


VIEW_KEYS = ('free_offsets', 'color_ids')


def workspace_ids(project, workspace, project_id):
    groups = {g['id'] for g in project.groups if g.get('speake_project') == project_id}
    return [s.id for s in project.spectra if s.metadata.get('group_id') in groups]


def order_snapshot(project, workspace, project_id):
    ids = set(workspace_ids(project, workspace, project_id))
    return dict(
        spectra=[s.id for s in project.spectra],
        columns={g['id']: [c['id'] for c in g['worksheet']['columns']]
                 for g in project.groups
                 if g.get('speake_project') == project_id and 'worksheet' in g},
        figures={f['id']: dict(inputs=list(f['inputs']), view={
            key: copy.deepcopy(f.get('view', {})[key])
            for key in VIEW_KEYS if key in f.get('view', {})})
                 for f in workspace['figures'] if f['project'] == project_id},
        tracks={t['id']: copy.deepcopy(t.get('display_order'))
                for t in project.tracks if ids.intersection(t.get('order', []))})


def reorder_slots(values, preferred, key):
    """Reorder known members in place, leaving unrelated objects in their slots."""
    lookup = {key(v): v for v in values}
    chosen = [identifier for identifier in dict.fromkeys(preferred) if identifier in lookup]
    members = set(chosen)
    ordered = iter(lookup[identifier] for identifier in chosen)
    return [next(ordered) if key(value) in members else value for value in values]


def restore_order(project, workspace, state):
    project.spectra[:] = reorder_slots(project.spectra, state['spectra'], lambda s: s.id)
    for group in project.groups:
        if group['id'] in state['columns'] and 'worksheet' in group:
            columns = group['worksheet']['columns']
            columns[:] = reorder_slots(columns, state['columns'][group['id']], lambda c: c['id'])
    for figure in workspace['figures']:
        saved = state['figures'].get(figure['id'])
        if saved is None:
            continue
        figure['inputs'] = list(saved['inputs'])
        view = figure.setdefault('view', {})
        for key in VIEW_KEYS:
            if key in saved['view']:
                view[key] = copy.deepcopy(saved['view'][key])
            else:
                view.pop(key, None)
    for track in project.tracks:
        if track['id'] in state['tracks']:
            saved = state['tracks'][track['id']]
            if saved is None:
                track.pop('display_order', None)
            else:
                track['display_order'] = list(saved)


def apply_raw_order(project, workspace, project_id, preferred):
    project.spectra[:] = reorder_slots(project.spectra, preferred, lambda s: s.id)
    canonical = workspace_ids(project, workspace, project_id)
    rank = {sid: i for i, sid in enumerate(canonical)}
    for group in project.groups:
        if group.get('speake_project') != project_id or 'worksheet' not in group:
            continue
        sheet = group['worksheet']
        columns = sheet['columns']
        x_columns = [c for c in columns if c.get('kind') == 'X']
        # A shared X retains its identity and values. Independent XY pairs move
        # together; manually inserted independent columns keep their slots.
        common_x = x_columns[0]['id'] if sheet.get('merge_x', True) and len(x_columns) == 1 else None
        movable = [c for c in columns if c.get('sid') in rank and c['id'] != common_x]
        movable.sort(key=lambda c: rank[c['sid']])
        columns[:] = reorder_slots(columns, [c['id'] for c in movable], lambda c: c['id'])
    for figure in workspace['figures']:
        if figure['project'] != project_id:
            continue
        old = list(figure['inputs'])
        fallback = {sid: len(rank) + i for i, sid in enumerate(old)}
        new = sorted(old, key=lambda sid: rank.get(sid, fallback[sid]))
        if old == new:
            continue
        view = figure.setdefault('view', {})
        view.setdefault('color_ids', list(old))
        offsets = view.get('free_offsets', {})
        if offsets:
            gap = float(figure.get('style', {}).get('offset', 0.))
            slots = [offsets.get(sid, i * gap) for i, sid in enumerate(old)]
            view['free_offsets'] = dict(zip(new, slots))
        figure['inputs'] = new
    ids = set(canonical)
    for track in project.tracks:
        if ids.intersection(track.get('order', [])):
            track['display_order'] = ordered_track_ids(track, canonical)
