import numpy as np
from PyQt5.QtWidgets import QApplication,QTableWidgetItem
from spectra_workbench.core import Project
from spectra_workbench.dioptas_module import DioptasDialog

def test_dioptas_mapping_and_scatter_line_errorbar(tmp_path):
    app=QApplication.instance() or QApplication([])
    state=dict(root=str(tmp_path),target='峰位峰宽汇总',project_names=['000207','000208'],
               mapping={'000207':None,'000208':None},x_label='压力',x_unit='GPa',
               subprojects=[dict(name='000207',columns=['图片名称','Peak1','FWHM1'],rows=[['x.tif',13.3,.2]]),
                            dict(name='000208',columns=['图片名称','Peak1','FWHM1'],rows=[['x.tif',14.2,.3]])],report=[])
    p=Project(dioptas=state);d=DioptasDialog(p)
    d.mapping.setItem(0,1,QTableWidgetItem('10'));d.mapping.setItem(1,1,QTableWidgetItem('20'))
    d.apply_mapping()
    assert p.dioptas['mapping']=={'000207':10.,'000208':20.}
    for kind in range(3):
        d.kind.setCurrentIndex(kind)
        if kind==2:d.yerr.setCurrentText('FWHM1')
        d.render_plot();data,skipped=d.plot_data()
        assert len(data)==2 and skipped==0
    assert data['Y_error'].tolist()==[.2,.3]
    d.plot.figure.savefig(tmp_path/'errors.png',dpi=80)
    d.mapping.setItem(1,1,QTableWidgetItem(''));d.render_plot()
    data,skipped=d.plot_data();assert len(data)==1 and skipped==1
    d.save_to_project();f=tmp_path/'d.spectra';p.save(f)
    assert Project.load(f).dioptas['plot']['yerr']=='FWHM1'
    d.close()
