"""Per-figure tick geometry and numeric formatting, independent of data."""
import numpy as np
from matplotlib import ticker

class EveryNthFormatter(ticker.Formatter):
    def __init__(self,base,n):self.base,self.n=base,max(1,int(n))
    def set_axis(self,axis):super().set_axis(axis);self.base.set_axis(axis)
    def set_locs(self,locs):super().set_locs(locs);self.base.set_locs(locs)
    def __call__(self,x,pos=None):
        return self.base(x,pos) if pos is None or pos%self.n==0 else ''
    def get_offset(self):return self.base.get_offset()

def apply_axes(ax,settings):
    width=float(settings.get('axis_width',1.))
    for edge in ('left','right','top','bottom'):
        ax.spines[edge].set_visible(settings.get('border_'+edge,True));ax.spines[edge].set_linewidth(width)
    for key,axis,getlim in [('x',ax.xaxis,ax.get_xlim),('y',ax.yaxis,ax.get_ylim)]:
        scale=ax.get_xscale() if key=='x' else ax.get_yscale()
        count=int(settings.get(key+'_major',0));minor=int(settings.get(key+'_minor',0))
        if count>=2:
            lo,hi=getlim();values=np.geomspace(lo,hi,count) if scale=='log' and lo>0 else np.linspace(lo,hi,count);axis.set_major_locator(ticker.FixedLocator(values))
        elif scale=='log':axis.set_major_locator(ticker.LogLocator())
        else:axis.set_major_locator(ticker.MaxNLocator(nbins=6))
        if minor>0:
            if scale=='log':axis.set_minor_locator(ticker.LogLocator(subs=np.linspace(1,10,minor+2)[1:-1]))
            else:axis.set_minor_locator(ticker.AutoMinorLocator(minor+1))
        else:axis.set_minor_locator(ticker.NullLocator())
        mode=settings.get(key+'_format','scientific' if key=='y' else 'plain')
        if scale=='log':formatter=ticker.LogFormatterSciNotation()
        elif mode=='decimal':formatter=ticker.FormatStrFormatter('%.'+str(int(settings.get(key+'_decimals',3)))+'f')
        else:
            formatter=ticker.ScalarFormatter(useOffset=False,useMathText=True);formatter.set_scientific(mode=='scientific')
            if mode=='scientific':formatter.set_powerlimits((0,0))
        axis.set_major_formatter(EveryNthFormatter(formatter,settings.get(key+'_labels_every',1)))
        ax.tick_params(axis=key,which='both',direction=settings.get(key+'_direction','in'),width=width)
        ax.tick_params(axis=key,which='major',length=float(settings.get(key+'_length',4)))
        ax.tick_params(axis=key,which='minor',length=float(settings.get(key+'_length',4))*.55)
    ax.tick_params(which='both',left=settings.get('tick_left',True),right=settings.get('tick_right',True),top=settings.get('tick_top',True),bottom=settings.get('tick_bottom',True))
    ax.tick_params(labelleft=settings.get('numbers_y',True),labelbottom=settings.get('numbers_x',True))
    ax.yaxis.get_offset_text().set_visible(settings.get('numbers_y',True));ax.xaxis.get_offset_text().set_visible(settings.get('numbers_x',True))
    if not settings.get('title_x',True):ax.set_xlabel('')
    if not settings.get('title_y',True):ax.set_ylabel('')
