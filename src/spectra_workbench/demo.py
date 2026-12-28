import numpy as np
from .core import Project,Spectrum,profile,fit_peaks,suggest_peak,uid,now,bm_pressure,fit_pv

def make_demo():
    p=Project();rng=np.random.default_rng(20261128);x=np.linspace(800,1250,1401)
    all_checked=[]
    for group_index,name in enumerate(['合成示例 A · 升压','合成示例 B · 对照']):
        group=p.add_group(name);members=[];truth=[]
        for i,pressure in enumerate([96,130,156,180,200,209]):
            center=905+i*31+group_index*7
            centers=[center,center+28,center+62] if i<5 else [center,center+28]
            heights=[65+8*i,90-5*i,36]
            y=12+.025*(x-800)+sum(profile(x,'Gaussian',h,c,16+3*j) for j,(c,h) in enumerate(zip(centers,heights)))
            y+=rng.normal(0,.75,len(x))
            sp=Spectrum.create(f'J-{pressure}GPa',x,y,dict(group_id=group['id'],source_file=f'J-{pressure}GPa.txt',sequence_value=pressure,sequence_unit='GPa',sequence_label='压力',synthetic=True))
            peaks=[dict(id=uid(),track_id=None,center=c,height=h,width=16+3*j,min=c-12,max=c+12,wmin=2.,wmax=60.,eta=.5,lock_center=False,lock_width=False,lock_height=False) for j,(c,h) in enumerate(zip(centers,heights))]
            sp.metadata['initial_peaks']=peaks;sp.metadata['initial_step']=sp.data.id;p.spectra.append(sp);members.append(sp);truth.append(centers)
            fit=fit_peaks(x,y,peaks);fit.update(spectrum_id=sp.id,step_id=sp.data.id);p.fits.append(fit)
        for k in (0,2):
            tr=dict(id=uid(),name=f'{"A" if group_index==0 else "B"} · 峰 {k+1}',order=[s.id for s in members],points={},visible=True,connect=False,symbol='^' if k==0 else 's',locked=False,gray=False,show_guides=False,created=now())
            for i,sp in enumerate(members):
                if k>=len(truth[i]):entry=dict(x=None,y=None,status='确认缺失')
                else:
                    fitted=p.fits[-6+i]['peaks'][k]
                    entry=dict(x=fitted['center'],y=float(np.interp(fitted['center'],sp.data.x,sp.data.y)),width=fitted['fwhm'],status='已确认',confidence=None)
                    sp.metadata['initial_peaks'][k]['track_id']=tr['id']
                entry['step_id']=sp.data.id;tr['points'][sp.id]=entry
            p.tracks.append(tr)
        if group_index==0:all_checked=[s.id for s in members]
    group=p.add_group('合成示例 C · CCD 接谱')
    xx=np.linspace(100,1000,901);yy=30+profile(xx,'Gaussian',100,300,40)+profile(xx,'Gaussian',80,800,45)
    yy[:301]*=1.5;yy[601:]*=.65
    for i in range(3):
        sp=Spectrum.create(f'拼谱示例_{i+1}',xx,yy*(1+i*.2),dict(group_id=group['id'],synthetic=True,sequence_value=i+1,sequence_unit=''))
        p.spectra.append(sp)
    vv=np.linspace(30,23,18);pp=bm_pressure(vv,30,140,4.5)+rng.normal(0,.08,len(vv))
    p.analyses.append(fit_pv(vv,pp,30))
    p.style.update(offset=135,legend=False,left_labels=True,components=True,title='合成示例 · 非实验数据',width=7.2,height=7.0)
    p.settings.update(checked=all_checked,current=all_checked[0],scope=2,sequence_label='压力',breaks='',radius=15,model='Gaussian',background=2)
    p.record('生成合成示例',seed=20261128,notice='用于软件演示与测试，不代表实验测量。')
    return p
