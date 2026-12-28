import copy
import numpy as np


def carry_initials(peaks, previous):
    """Carry free parameters by trajectory identity, or unassigned peak order."""
    rows=copy.deepcopy(peaks)
    tracked={r.get('track_id'):r for r in previous if r.get('track_id')}
    unassigned=iter([r for r in previous if not r.get('track_id')])
    for row in rows:
        old=tracked.get(row.get('track_id')) if row.get('track_id') else next(unassigned,None)
        if old is None:continue
        for key in ('center','height','width','eta'):
            if row.get('lock_'+key) or (key=='center' and row.get('track_id')):continue
            if key not in old:continue
            bounds={'center':(row['min'],row['max']),'width':(row['wmin'],row['wmax']),'height':(0,np.inf),'eta':(0,1)}[key]
            row[key]=float(np.clip(old[key],*bounds))
    return rows
