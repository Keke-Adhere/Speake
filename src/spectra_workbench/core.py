"""Numerical operations and self-contained, non-executable project archives."""
from __future__ import annotations

import copy
import io
import json
import os
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import find_peaks, savgol_filter
from scipy.sparse import diags
from scipy.sparse.linalg import spsolve


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat()


def json_ready(obj):
    if isinstance(obj, np.ndarray):
        return json_ready(obj.tolist())
    if isinstance(obj, np.generic):
        return json_ready(obj.item())
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {str(k): json_ready(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list)):
        return [json_ready(v) for v in obj]
    return obj


def validate_xy(x, y, allow_missing=False):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if x.ndim != 1 or y.shape != x.shape or len(x) < 3:
        raise ValueError('每条曲线至少需要 3 个 X/Y 数据点。')
    if not np.all(np.isfinite(x)) or np.isinf(y).any() or (not allow_missing and not np.all(np.isfinite(y))):
        raise ValueError('数据包含 NaN 或无穷值。')
    if np.any(np.diff(x) <= 0):
        raise ValueError('X 必须严格递增；请在导入时排序并明确处理重复 X。')
    return x.copy(), y.copy()


@dataclass(eq=False)
class Step:
    x: np.ndarray
    y: np.ndarray
    label: str = '导入原始数据'
    params: dict = field(default_factory=dict)
    id: str = field(default_factory=uid)
    parent: str | None = None
    created: str = field(default_factory=now)


@dataclass(eq=False)
class Spectrum:
    name: str
    steps: list[Step]
    id: str = field(default_factory=uid)
    current: int = 0
    metadata: dict = field(default_factory=dict)
    redo_stack: list[int] = field(default_factory=list)

    @classmethod
    def create(cls, name, x, y, metadata=None, allow_missing=False):
        x, y = validate_xy(x, y, allow_missing=allow_missing)
        return cls(name, [Step(x, y)], metadata=copy.deepcopy(metadata) if metadata else {})

    @property
    def data(self):
        return self.steps[self.current]

    def add(self, x, y, label, params=None):
        x, y = validate_xy(x, y, allow_missing=True)
        self.steps.append(Step(x, y, label, params or {}, parent=self.data.id))
        self.current = len(self.steps) - 1
        self.redo_stack.clear()

    def undo(self):
        parent = self.data.parent
        if parent:
            self.redo_stack.append(self.current)
            self.current = next(i for i, s in enumerate(self.steps) if s.id == parent)

    def redo(self):
        if self.redo_stack:
            self.current = self.redo_stack.pop()


DEFAULT_STYLE = dict(palette='科学蓝红', colors=['#2864AE', '#DC6257', '#3A9D80', '#9467BD', '#D69A32', '#56A9B9'],
                     offset=0.0, normalized=False, linewidth=1.3, fontsize=11,
                     xlabel=r'Raman shift (cm$^{-1}$)', ylabel='Intensity (a.u.)', title='',
                     legend=True, grid=False, width=7.2, height=5.0, dpi=600)


@dataclass
class Project:
    spectra: list[Spectrum] = field(default_factory=list)
    groups: list[dict] = field(default_factory=list)
    tracks: list[dict] = field(default_factory=list)
    fits: list[dict] = field(default_factory=list)
    analyses: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    peak_projects: list[dict] = field(default_factory=list)
    style: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_STYLE))
    settings: dict = field(default_factory=dict)
    audit: list[dict] = field(default_factory=list)
    sources: dict[str, bytes] = field(default_factory=dict)
    templates: dict = field(default_factory=dict)
    dioptas: dict = field(default_factory=dict)
    id: str = field(default_factory=uid)

    def record(self, action, **details):
        self.audit.append(dict(time=now(), action=action, details=json_ready(details)))

    def spectrum(self, sid):
        return next(s for s in self.spectra if s.id == sid)

    def add_group(self, name):
        name = name.strip()
        if not name:
            raise ValueError('组名不能为空。')
        group = dict(id=uid(), name=name, archived=False, created=now())
        self.groups.append(group)
        return group

    def group_name(self, sp):
        return next((g['name'] for g in self.groups if g['id']==sp.metadata.get('group_id')), '未分组')

    def active_spectra(self):
        return [s for g in self.groups if not g.get('archived') for s in self.spectra
                if s.metadata.get('group_id')==g['id'] and not s.metadata.get('archived')]

    def save(self, path):
        """Write to a sibling temporary file then replace; no pickle or path extraction."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.' + uid()[:8] + '.tmp')
        manifest = dict(format='spectra-workbench', schema=1, version='1.0.0', id=self.id,
                        saved=now(), spectra=[], groups=self.groups, tracks=self.tracks, fits=self.fits,
                        analyses=self.analyses, style=self.style, settings=self.settings,
                        audit=self.audit, templates=self.templates, dioptas=self.dioptas, tables=self.tables, peak_projects=self.peak_projects, sources=list(self.sources))
        try:
            with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                for sp in self.spectra:
                    record = dict(id=sp.id, name=sp.name, current=sp.current, metadata=sp.metadata,
                                  redo_stack=sp.redo_stack, steps=[])
                    for step in sp.steps:
                        key = f'data/{sp.id}/{step.id}.npz'
                        b = io.BytesIO()
                        np.savez(b, x=step.x, y=step.y)
                        z.writestr(key, b.getvalue())
                        record['steps'].append(dict(id=step.id, parent=step.parent, created=step.created,
                                                    label=step.label, params=step.params, data=key))
                    manifest['spectra'].append(record)
                for key, data in self.sources.items():
                    z.writestr('sources/' + key, data)
                z.writestr('project.json', json.dumps(json_ready(manifest), ensure_ascii=False, allow_nan=False))
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()

    @classmethod
    def load(cls, path):
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 2_000_000_000:
                raise ValueError('项目解压大小超过 2 GB，请拆分项目。')
            m = json.loads(z.read('project.json'))
            if m.get('format') != 'spectra-workbench' or m.get('schema') != 1:
                raise ValueError('不支持此项目格式或版本。')
            p = cls(id=m['id'])
            for key in ('groups', 'tracks', 'fits', 'analyses', 'tables', 'peak_projects', 'settings', 'audit', 'templates', 'dioptas'):
                setattr(p, key, m.get(key, getattr(p, key)))
            p.style.update(m.get('style', {}))
            for r in m['spectra']:
                steps = []
                for t in r['steps']:
                    with np.load(io.BytesIO(z.read(t['data'])), allow_pickle=False) as a:
                        x, y = validate_xy(a['x'], a['y'], allow_missing=True)
                    steps.append(Step(x, y, t['label'], t['params'], t['id'], t['parent'], t['created']))
                if not 0 <= r['current'] < len(steps):
                    raise ValueError('项目步骤索引损坏。')
                ids = {s.id for s in steps}
                if len(ids) != len(steps) or any(s.parent is not None and s.parent not in ids for s in steps):
                    raise ValueError('项目历史关系损坏。')
                p.spectra.append(Spectrum(r['name'], steps, r['id'], r['current'], r['metadata'], r.get('redo_stack', [])))
            p.sources = {key: z.read('sources/' + key) for key in m.get('sources', [])}
        return p


def quality(x, y):
    x,y=validate_xy(x,y,allow_missing=True)
    good=np.isfinite(y)
    if not good.any():raise ValueError('此谱的 Y 全为空值，没有可统计的强度。')
    dx = np.diff(x)
    dy = np.diff(y)[good[:-1]&good[1:]]
    if not len(dy):dy=np.array([0.])
    noise = 1.4826 * np.median(np.abs(dy - np.median(dy))) / np.sqrt(2)
    candidates = np.flatnonzero(np.isfinite(np.diff(y))&(np.abs(np.diff(y)) > max(12 * noise, .08 * np.ptp(y[good]), 1e-15)))
    return dict(points=len(x), valid=int(good.sum()), missing=int((~good).sum()), xmin=float(x[0]), xmax=float(x[-1]), ymin=float(y[good].min()), ymax=float(y[good].max()),
                negative=int(np.sum(y < 0)), noise=float(noise), jump_x=x[candidates].tolist(),
                uniform=bool(np.allclose(dx, np.median(dx), rtol=.02, atol=1e-12)))


def stitch(x, y, breaks, edge_points=1, outer='unchanged'):
    """Piecewise multiplicative taper: segment center fixed at 1, junction endpoints matched."""
    x, y = validate_xy(x, y)
    boundaries = np.asarray(sorted(breaks), float)
    if not len(boundaries) or not np.all(np.isfinite(boundaries)):
        raise ValueError('请点击或填写至少一个有限接缝 X 值。')
    if np.any(boundaries <= x[0]) or np.any(boundaries >= x[-1]):
        raise ValueError('接缝必须严格位于每条曲线的 X 范围内。')
    cuts = [int(np.argmin(abs(x - b))) + 1 for b in boundaries]
    edges = [0] + cuts + [len(x)]
    if len(set(cuts)) != len(cuts) or min(np.diff(edges)) < 3:
        raise ValueError('接缝过近；每段至少保留 3 个点。')
    n = len(edges) - 1
    multipliers = np.ones((n, 2))
    warnings = []
    for j in range(n - 1):
        cut = cuts[j]
        k = min(int(edge_points), cut - edges[j], edges[j + 2] - cut)
        if k < 1:
            raise ValueError('边缘统计点数至少为 1。')
        left, right = float(np.median(y[cut-k:cut])), float(np.median(y[cut:cut+k]))
        eps = max(np.max(np.abs(y)) * 1e-12, 1e-15)
        if abs(left) < eps or abs(right) < eps or left * right <= 0:
            raise ValueError(f'接缝 {x[cut-1]:g} 附近为零或异号，不能可靠做乘法强度校正。')
        target = (left + right) / 2
        multipliers[j, 1], multipliers[j + 1, 0] = target / left, target / right
    if outer == 'sample':
        multipliers[0, 0] = np.mean(multipliers[1:, 0])
        multipliers[-1, 1] = np.mean(multipliers[:-1, 1])
    if np.max(multipliers) > 3 or np.min(multipliers) < .33:
        warnings.append('接缝缩放较大，请确认接缝不在真实峰或陡变处。')
    corrected = y.copy()
    for j, (start, stop) in enumerate(zip(edges[:-1], edges[1:])):
        xx = x[start:stop]
        corrected[start:stop] *= np.interp(xx, [xx[0], (xx[0] + xx[-1]) / 2, xx[-1]],
                                          [multipliers[j, 0], 1., multipliers[j, 1]])
    return corrected, dict(requested=boundaries.tolist(), actual=x[np.array(cuts)-1].tolist(),
                           multipliers=multipliers.tolist(), edge_points=int(edge_points), outer=outer, warnings=warnings)


def normalize(x, y, mode):
    if mode == 'minmax':
        scale = np.ptp(y)
        out = y - y.min()
    elif mode == 'area':
        scale, out = np.trapezoid(abs(y), x), y
    elif mode == 'max':
        scale, out = np.max(abs(y)), y
    else:
        raise ValueError('未知归一化方式。')
    if scale <= np.finfo(float).eps:
        raise ValueError('常数或全零曲线不能采用此归一化方式。')
    return out / scale


def smooth(x, y, window, order=2):
    if window % 2 != 1 or window <= order or window > len(y):
        raise ValueError('平滑窗口须为奇数，大于阶数，且不超过数据点数。')
    if not np.allclose(np.diff(x), np.median(np.diff(x)), rtol=.02, atol=1e-12):
        raise ValueError('SG 平滑要求近似等间距 X；请先重采样。')
    return savgol_filter(y, int(window), int(order))


def baseline_als(y, lam=1e5, asymmetry=.01):
    if not (lam > 0 and 0 < asymmetry < 1):
        raise ValueError('基线参数应满足 λ>0 且 0<p<1。')
    n = len(y)
    d = diags([np.ones(n-2), -2*np.ones(n-2), np.ones(n-2)], [0, 1, 2], shape=(n-2, n), format='csc')
    w = np.ones(n)
    for _ in range(15):
        z = spsolve(diags(w, format='csc') + lam * (d.T @ d), w * y)
        w = np.where(y > z, asymmetry, 1 - asymmetry)
    return z


def candidates(x, y, prominence=0., xmin=None, xmax=None):
    """Detect raw sample maxima; widths evaluated using real X interpolation."""
    x,y=validate_xy(x,y,allow_missing=True)
    if not np.isfinite(y).all():
        valid=np.isfinite(y);edges=np.diff(np.r_[False,valid,False].astype(int));result=[]
        for a,b in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
            if b-a<3:continue
            rows=candidates(x[a:b],y[a:b],prominence,xmin,xmax)
            for row in rows:row['index']+=int(a)
            result.extend(rows)
        return result
    low, high = x[0] if xmin is None else xmin, x[-1] if xmax is None else xmax
    noise = quality(x, y)['noise']
    ids, props = find_peaks(y, prominence=max(float(prominence), noise*3, np.ptp(y)*.003), width=(None, None))
    result = []
    for j, i in enumerate(ids):
        if low <= x[i] <= high:
            width = np.interp(props['right_ips'][j], np.arange(len(x)), x) - np.interp(props['left_ips'][j], np.arange(len(x)), x)
            result.append(dict(x=float(x[i]), y=float(y[i]), width=float(width),
                               prominence=float(props['prominences'][j]), index=int(i)))
    return result


def suggest_peak(x, y, predicted, radius, feature=None, prominence=0):
    if not np.isfinite(radius) or radius <= 0:
        raise ValueError('搜索半径必须为正数。')
    peaks = candidates(x, y, prominence, predicted-radius, predicted+radius)
    if not peaks:
        return dict(x=None, y=None, status='待审核缺失', confidence=0., predicted=float(predicted))
    for p in peaks:
        cost = abs(p['x'] - predicted) / radius
        if feature and feature.get('width', 0) > 0:
            cost += .2 * min(3., abs(np.log(max(p['width'], 1e-15) / feature['width'])))
        if feature and feature.get('prominence', 0) > 0:
            cost += .1 * min(3., abs(np.log(max(p['prominence'], 1e-15) / feature['prominence'])))
        p['cost'] = float(cost)
    peaks.sort(key=lambda p: p['cost'])
    best = peaks[0]
    margin = peaks[1]['cost'] - best['cost'] if len(peaks) > 1 else 1.
    return dict(**best, status='待审核', predicted=float(predicted),
                confidence=float(np.clip((1-best['cost'])*min(1, margin*3), 0, 1)), alternatives=peaks[1:4])


def profile(x, model, height, center, fwhm, eta=.5):
    t = (x-center) / fwhm
    g = np.exp(-4*np.log(2)*t*t)
    l = 1/(1+4*t*t)
    return height * (g if model == 'Gaussian' else l if model == 'Lorentzian' else (1-eta)*g+eta*l)


def fit_peaks(x, y, peaks, model='Gaussian', background=1, xmin=None, xmax=None):
    """Bounded unweighted least squares. Each row has center, height, width, bounds and locks."""
    if model=='Voigt':model='Pseudo-Voigt'  # UI name; preserve the established mixture algorithm.
    x, y = validate_xy(x, y, allow_missing=True)
    finite=np.isfinite(y);x,y=x[finite],y[finite]
    if len(x)<12:raise ValueError('拟合至少需要 12 对有限 X/Y 数据；空值已排除。')
    keep = (x >= (x[0] if xmin is None else xmin)) & (x <= (x[-1] if xmax is None else xmax))
    x, y = x[keep], y[keep]
    if len(x) < 12 or not 1 <= len(peaks) <= 20:
        raise ValueError('拟合范围内至少 12 个点；峰数为 1–20。')
    if model not in ('Gaussian', 'Lorentzian', 'Pseudo-Voigt') or background not in (-1, 0, 1, 2):
        raise ValueError('未知峰形或背景阶数。')
    span = np.ptp(x)
    dx = np.median(np.diff(x))
    scale = max(np.ptp(y), np.max(abs(y))*1e-6, 1e-12)
    z = (x - x.mean()) / span
    edge = max(2, len(x)//10)
    e = np.r_[0:edge, len(x)-edge:len(x)]
    base = np.polynomial.polynomial.polyfit(z[e], y[e], background) if background >= 0 else []
    initial, lo, hi, slots, constants = [], [], [], [], {}
    for j, row in enumerate(peaks):
        center = float(row['center'])
        values = dict(height=float(row.get('height', max(np.interp(center, x, y)-np.median(y[e]), scale*.1))),
                      center=center, width=float(row.get('width', span/30)), eta=float(row.get('eta', .5)))
        limits = dict(height=(0., np.inf), center=(float(row.get('min', x[0])), float(row.get('max', x[-1]))),
                      width=(float(row.get('wmin', dx*.1)), float(row.get('wmax', span))), eta=(0., 1.))
        limits['center'] = (max(x[0], limits['center'][0]), min(x[-1], limits['center'][1]))
        for name in ['height', 'center', 'width'] + (['eta'] if model == 'Pseudo-Voigt' else []):
            value, (a, b) = values[name], limits[name]
            if not np.isfinite(value) or a >= b or not a <= value <= b or (name == 'width' and value <= 0):
                raise ValueError(f'峰 {j+1} 的 {name} 初值或边界无效。')
            if row.get('lock_'+name, False):
                constants[j, name] = value
            else:
                slots.append((j, name)); initial.append(value); lo.append(a); hi.append(b)
        if model != 'Pseudo-Voigt':
            constants[j, 'eta'] = .5
    for j, b in enumerate(base):
        slots.append(('base', j)); initial.append(b); lo.append(-np.inf); hi.append(np.inf)
    if len(x) <= len(initial):
        raise ValueError('自由参数数目必须小于数据点数。')

    def evaluate(v):
        values = dict(constants)
        values.update(zip(slots, v))
        bg = sum(values['base', j]*z**j for j in range(len(base))) if len(base) else np.zeros_like(x)
        components = [profile(x, model, values[j, 'height'], values[j, 'center'], values[j, 'width'], values[j, 'eta']) for j in range(len(peaks))]
        return bg + np.sum(components, axis=0), bg, components, values

    if initial:
        opt = least_squares(lambda v: (evaluate(v)[0]-y)/scale, initial, bounds=(lo, hi),
                            x_scale='jac', max_nfev=4000, ftol=1e-10, xtol=1e-10, gtol=1e-10)
    else:
        from types import SimpleNamespace
        opt = SimpleNamespace(x=np.array([]),fun=(evaluate([])[0]-y)/scale,jac=np.empty((len(x),0)),active_mask=np.array([]),success=True)
    if not opt.success:
        raise ValueError('拟合未收敛：' + opt.message)
    total, bg, components, values = evaluate(opt.x)
    residual = y-total
    rank = np.linalg.matrix_rank(opt.jac) if initial else 0
    bound_hit = bool(np.any(opt.active_mask))
    warnings = []
    errors = {}
    if initial and rank == len(initial) and not bound_hit:
        cov = np.linalg.pinv(opt.jac.T @ opt.jac) * np.sum(opt.fun**2)/(len(x)-len(initial))
        errors = dict(zip(slots, np.sqrt(np.maximum(np.diag(cov), 0))))
    else:
        cov = None
        warnings.append('所有参数已固定：仅评估固定模型，不执行优化。' if not initial else '参数触及边界或雅可比矩阵秩不足；不报告可信的参数标准差。')
    if initial and np.linalg.cond(opt.jac) > 1e8:
        warnings.append('参数相关性较强，需检查重叠峰和初值。')
    output = []
    for j in range(len(peaks)):
        h, c, w, eta = [values[j, name] for name in ('height', 'center', 'width', 'eta')]
        area_g, area_l = h*w*np.sqrt(np.pi)/(2*np.sqrt(np.log(2))), h*w*np.pi/2
        area = area_g if model == 'Gaussian' else area_l if model == 'Lorentzian' else (1-eta)*area_g+eta*area_l
        output.append(dict(peak=j+1, center=c, height=h, fwhm=w, area=area, eta=eta if model == 'Pseudo-Voigt' else None,
                           center_se=errors.get((j, 'center')), height_se=errors.get((j, 'height')),
                           fwhm_se=errors.get((j, 'width')), locked={k: bool(peaks[j].get('lock_'+k, False)) for k in ('center','width','height')}))
    ss = np.sum((y-y.mean())**2)
    return json_ready(dict(id=uid(), created=now(), model=model, peaks=output, x=x, y=y, fitted=total,
                           baseline=bg, components=components, residual=residual, rmse=np.sqrt(np.mean(residual**2)),
                           r2=1-np.sum(residual**2)/ss if ss > 0 else None, warnings=warnings, covariance=cov,
                           parameter_order=[list(s) for s in slots], options=dict(peaks=peaks, model=model, background=background, xmin=xmin, xmax=xmax)))


def bm_pressure(volume, v0, b0, bp=4.):
    ratio = np.asarray(volume)/v0
    return 1.5*b0*(ratio**(-7/3)-ratio**(-5/3))*(1+.75*(bp-4)*(ratio**(-2/3)-1))


def fit_pv(volume, pressure, v0, order=3, fit_v0=False):
    v, p = np.asarray(volume, float), np.asarray(pressure, float)
    if len(v) < 5 or v.shape != p.shape or not np.all(np.isfinite(v)) or not np.all(np.isfinite(p)) or np.any(v <= 0) or v0 <= 0:
        raise ValueError('P–V 拟合需要至少 5 对有限数据，V 和 V₀ 必须为正。')
    if np.ptp(v) < 1e-10 or np.ptp(p) < 1e-10:
        raise ValueError('体积或压力变化不足。')
    if order not in (2, 3):
        raise ValueError('仅支持 BM2 和 BM3。')
    keys, init, low, high = ['B0'], [100.], [1e-6], [1e5]
    if order == 3:
        keys.append('Bprime'); init.append(4.); low.append(-50.); high.append(100.)
    if fit_v0:
        keys.append('V0'); init.append(v0); low.append(v0*.2); high.append(v0*5.)
    def unpack(a):
        d = dict(zip(keys, a))
        return d.get('V0', v0), d['B0'], d.get('Bprime', 4.)
    opt = least_squares(lambda a: bm_pressure(v, *unpack(a))-p, init, bounds=(low, high), x_scale='jac', max_nfev=5000)
    if not opt.success:
        raise ValueError('P–V 拟合未收敛。')
    fitted = bm_pressure(v, *unpack(opt.x))
    warnings = []
    cov = None
    if np.linalg.matrix_rank(opt.jac) == len(keys) and not np.any(opt.active_mask):
        cov = np.linalg.pinv(opt.jac.T@opt.jac)*np.sum(opt.fun**2)/(len(v)-len(keys))
    else:
        warnings.append('拟合秩不足或触及边界；标准差不可用。')
    vv = np.linspace(v.min(), v.max(), 500)
    params = dict(V0=unpack(opt.x)[0], B0=unpack(opt.x)[1], Bprime=unpack(opt.x)[2])
    return json_ready(dict(id=uid(), kind='PV', model=f'BM{order}', created=now(), volume=v, pressure=p,
                          fitted=fitted, residual=p-fitted, curve_v=vv, curve_p=bm_pressure(vv, *unpack(opt.x)),
                          params=params, standard_errors=dict(zip(keys, np.sqrt(np.maximum(np.diag(cov),0)))) if cov is not None else {},
                          covariance=cov, free_parameters=keys, fixed_v0=not fit_v0, initial_v0=v0,
                          rmse=np.sqrt(np.mean((p-fitted)**2)), warnings=warnings))
