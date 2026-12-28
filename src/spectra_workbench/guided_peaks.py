"""Display guides and sparse peak predictions; never turn interpolation into a peak."""
import numpy as np
from scipy.interpolate import PchipInterpolator


def sampled_path(nodes, kind='curve', samples=240):
    points = np.asarray(nodes, dtype=float).reshape((-1, 2))
    if len(points) < 2:
        return points
    # Remove coincident neighbours before constructing a monotonic parameter.
    scale = np.maximum(np.ptp(points, axis=0), 1.)
    distance = np.linalg.norm(np.diff(points, axis=0) / scale, axis=1)
    points = points[np.r_[True, distance > 1e-12]]
    if len(points) < 2:
        return points
    t = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0) / scale, axis=1))]
    if kind == 'straight' or len(points) == 2:
        tnew = np.unique(np.r_[t, np.linspace(t[0], t[-1], samples)])
        return np.column_stack([np.interp(tnew, t, points[:, i]) for i in range(2)])
    return PchipInterpolator(t, points, axis=0)(np.unique(np.r_[t, np.linspace(t[0], t[-1], samples)]))


def crossing_x(path, x, displayed_y):
    """Intersections with the actual displayed finite curve; no gap bridging."""
    if len(path) < 2:
        return []
    x, y = np.asarray(x), np.asarray(displayed_y)
    gx, gy = np.asarray(path).T
    curve = np.interp(gx, x, y, left=np.nan, right=np.nan)
    d = gy - curve
    hits = []
    for i in range(len(gx)-1):
        if not np.isfinite(d[i:i+2]).all():
            continue
        # A sampled segment must not jump across a masked interval.
        a, b = sorted((gx[i], gx[i+1]))
        inside = (x >= a) & (x <= b)
        if not np.isfinite(y[inside]).all():
            continue
        if abs(d[i]) < 1e-10:
            hits.append(float(gx[i]))
        elif d[i]*d[i+1] < 0:
            fraction = d[i] / (d[i]-d[i+1])
            hits.append(float(gx[i] + fraction*(gx[i+1]-gx[i])))
    if np.isfinite(d[-1]) and abs(d[-1]) < 1e-10:
        hits.append(float(gx[-1]))
    return hits


def nearest_peak(peaks, predictions, radius):
    choices = [(min(abs(p['x']-x) for x in predictions), p) for p in peaks] if predictions else []
    choices = [(d, p) for d, p in choices if d <= radius]
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


def point_path_distance(point, path, y_scale=1.):
    """Circular on-screen distance expressed in X units, independent of canvas zoom."""
    point = np.asarray(point, float) * [1., y_scale]
    path = np.asarray(path, float).reshape((-1, 2)) * [1., y_scale]
    if not len(path):
        return np.inf
    if len(path) == 1:
        return float(np.linalg.norm(point-path[0]))
    a, delta = path[:-1], np.diff(path, axis=0)
    fraction = np.clip(np.sum((point-a)*delta, axis=1)/np.maximum(np.sum(delta*delta, axis=1), 1e-30), 0, 1)
    return float(np.linalg.norm(point-a-fraction[:, None]*delta, axis=1).min())


def horizontal_distance(point, path):
    """Minimum horizontal translation of the guide at this point's displayed Y."""
    if len(path) < 2:
        return np.inf
    x, y = point
    hits = []
    for a, b in zip(path[:-1], path[1:]):
        if min(a[1], b[1])-1e-12 <= y <= max(a[1], b[1])+1e-12:
            if abs(b[1]-a[1]) < 1e-12:
                hits.append(max(min(a[0], b[0])-x, 0., x-max(a[0], b[0])))
            else:
                at = a[0] + (b[0]-a[0])*(y-a[1])/(b[1]-a[1])
                hits.append(abs(x-at))
    return min(hits) if hits else np.inf
