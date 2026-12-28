"""Sparse, identity-based peak tracks and ordered result tables.

Guide anchors are display aids. Only entries in ``points`` are scientific
peak results; interpolation never fills a missing result row.
"""
import copy
import math


def prepare_track(track):
    track.setdefault('points', {})
    track.setdefault('order', [])
    track.setdefault('guides', {})
    if 'anchors' not in track:
        track['anchors'] = [dict(sid=sid, x=float(x)) for sid, x in track['guides'].items()
                            if x is not None and math.isfinite(float(x))]
    track.setdefault('point_order', list(track['points']))
    track.setdefault('connect', True)
    track.setdefault('color_mode', 'auto')
    track.setdefault('color', '#3b87d4')
    track.setdefault('color_ramp', 'viridis')
    track.setdefault('method', 'guide')
    track.setdefault('marks', [])
    track.setdefault('guide_kind', 'curve')
    track.setdefault('search_mode', 'radius')
    track.setdefault('search_radius', 12.)
    track['symbol'] = 'o'
    return track


def ordered_track_ids(track, preferred=None):
    """Reorder existing members only, preserving hidden and missing rows."""
    scope = list(dict.fromkeys(track.get('order', [])))
    result = [sid for sid in dict.fromkeys(preferred or []) if sid in scope]
    return result + [sid for sid in scope if sid not in result]


def rebuild_guides(track, preferred=None):
    prepare_track(track)
    order = ordered_track_ids(track, preferred)
    anchors = [a for a in track['anchors'] if a['sid'] in order]
    guides = {a['sid']: float(a['x']) for a in anchors}
    for first, last in zip(anchors, anchors[1:]):
        a, b = order.index(first['sid']), order.index(last['sid'])
        if a == b:
            continue
        for i in range(min(a, b), max(a, b) + 1):
            guides[order[i]] = float(first['x'] + (last['x'] - first['x']) * (i - a) / (b - a))
    track['guides'] = guides
    track['show_guides'] = bool(anchors)
    return guides


def add_anchor(track, sid, x, preferred=None):
    prepare_track(track)
    if track.get('locked'):
        raise ValueError('此轨迹已锁定。')
    if sid not in track['order'] or not math.isfinite(float(x)):
        raise ValueError('引导点必须属于当前轨迹并具有有效 X。')
    track['anchors'] = [a for a in track['anchors'] if a['sid'] != sid]
    track['anchors'].append(dict(sid=sid, x=float(x)))
    rebuild_guides(track, preferred)


def record_point(track, sid):
    prepare_track(track)
    track['point_order'] = [key for key in track['point_order'] if key != sid] + [sid]


def finite_point(entry):
    try:
        return entry.get('x') is not None and math.isfinite(float(entry['x']))
    except (TypeError, ValueError, OverflowError):
        return False


def rewind_point(track, guide=False, preferred=None):
    """Delete/point-undo: remove the latest point, never the track row."""
    prepare_track(track)
    if track.get('locked'):
        return None
    valid = [sid for sid in track['point_order'] if finite_point(track['points'].get(sid, {}))]
    # Old projects can contain entries added without an insertion-order list.
    valid += [sid for sid, p in track['points'].items() if finite_point(p) and sid not in valid]
    if track['anchors'] and (guide or not valid):
        removed = track['anchors'].pop()['sid']
        track['points'] = {}
        track['point_order'] = []
        rebuild_guides(track, preferred)
    elif valid:
        removed = valid[-1]
        track['points'].pop(removed, None)
        track['point_order'] = [sid for sid in track['point_order'] if sid != removed]
        if not any(finite_point(p) for p in track['points'].values()):
            track['points'] = {}
            track['anchors'] = []
            track['guides'] = {}
            track['show_guides'] = False
    else:
        return None
    return removed


def result_rows(project, track, preferred=None, reviewed_only=True):
    """Two columns in display order; unconfirmed/stale/missing X is null."""
    spectra = {s.id: s for s in project.active_spectra()}
    rows, ids = [], []
    for sid in ordered_track_ids(track, preferred if preferred is not None else track.get('display_order')):
        sp = spectra.get(sid)
        if sp is None:
            continue
        p = track.get('points', {}).get(sid, {})
        valid = finite_point(p) and p.get('step_id') == sp.data.id
        valid = valid and (not reviewed_only or p.get('status') in ('人工确认', '已确认', '寻峰结果'))
        rows.append([sp.name, float(p['x']) if valid else None])
        ids.append(sid)
    return rows, ids


def track_snapshot(track):
    prepare_track(track)
    return copy.deepcopy({k: track[k] for k in ('points', 'point_order', 'anchors', 'guides', 'show_guides', 'marks', 'method', 'guide_kind') if k in track})
