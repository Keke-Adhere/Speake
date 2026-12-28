"""Exercise the approved toolbar, screen-only pan and tracking display controls."""
import copy,json,sys,traceback
from pathlib import Path
import numpy as np
from PyQt5 import QtCore as QC,QtGui as QG,QtWidgets as QW,QtTest
from matplotlib.backend_bases import MouseEvent
from .core import Project


def exercise(app,w,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);checks=[]
    def check(value,label):
        if not value:raise AssertionError(label)
        checks.append(label)
    def pump():
        for _ in range(3):app.processEvents()
    def center():
        p=w.page_view.mapToScene(w.page_view.viewport().rect().center());return np.array([p.x(),p.y()])
    def click(x,y):
        w.plot.canvas.draw();p=w.plot.ax.transData.transform((x,y));w.canvas_click(MouseEvent('button_press_event',w.plot.canvas,*p,button=1));pump()
    w.timer.stop();w.resize(1440,1060);pump()
    x=np.linspace(500,1600,1101);ys=[5+80*np.exp(-.5*((x-c)/12)**2) for c in (997,1024,970)]
    source=folder/'synthetic.csv';np.savetxt(source,np.column_stack([x]+ys),delimiter=',',header='X,A,B,C',comments='')
    w.import_paths([source],[(0,1),(0,2),(0,3)],'合成数据');w.open_figure(w.figures()[0]['id']);pump()
    snapshots=[(s.data.x.copy(),s.data.y.copy(),s.data.id) for s in w.visible]
    for height in (600,800,1060):
        w.resize(1440,height);pump();reference=w.text_tool_button;cx=reference.x()+reference.width()/2
        check(all(b.iconSize()==reference.iconSize() and abs(b.x()+b.width()/2-cx)<.5 for b in w.drawing_groups),f'tool glyph size and centre match T at height {height}')
    toolbar=w.plot.toolbar;check('data_pan' not in w.operative_actions and 'page_pan' in w.operative_actions,'data pan is replaced by screen viewport pan')
    observed=[a.text() for a in toolbar.actions() if a.text() in ('数据范围放大','数据范围缩小','画布放大','画布缩小','视区平移','画布复原 100%')]
    check(observed==['数据范围放大','数据范围缩小','画布放大','画布缩小','视区平移','画布复原 100%'],'two data zoom tools followed by four viewport tools')
    w.set_mode('browse');QtTest.QTest.mouseClick(w.text_tool_button,QC.Qt.LeftButton,pos=w.text_tool_button.rect().center());pump();check(w.mode=='draw_text','T activates text placement')
    for button,expected in zip(w.drawing_groups,('draw_arrow','draw_line','draw_rect')):
        w.set_mode('browse');QtTest.QTest.mouseClick(button,QC.Qt.LeftButton,pos=button.rect().center());pump();check(w.mode==expected,expected+' primary button works')
        seen=[];menu=button.menu()
        def close_menu():seen.append(menu.isVisible());menu.close()
        QC.QTimer.singleShot(40,close_menu);QtTest.QTest.mouseClick(button,QC.Qt.LeftButton,pos=QC.QPoint(button.width()-3,button.height()//2));QtTest.QTest.qWait(60)
        check(any(seen),expected+' separate dropdown works')
    vector_folder=Path(__file__).resolve().parent/'assets/toolbar'
    assets=list(vector_folder.glob('*.svg'));check(len(assets)==11,'all eleven toolbar SVG resources are bundled')
    check(all(not QG.QIcon(str(p)).pixmap(QC.QSize(64,64)).isNull() for p in assets),'SVG icon engine renders every bundled toolbar glyph')
    w.set_mode('browse');pump();toolbar.grab().save(str(folder/'工具栏.png'))
    ref=w.text_tool_button;last=w.drawing_groups[-1];top=ref.y();bottom=last.y()+last.height()
    toolbar.grab(QC.QRect(0,top,toolbar.width(),bottom-top)).save(str(folder/'T与绘图工具.png'))
    w.page_view.set_zoom(2.);pump();limits=(w.plot.ax.get_xlim(),w.plot.ax.get_ylim());size=w.plot.figure.get_size_inches().copy();start=center()
    w.set_mode('page_pan');view=w.page_view;point=view.viewport().rect().center();end=point+QC.QPoint(70,40)
    QtTest.QTest.mousePress(view.viewport(),QC.Qt.LeftButton,pos=point);QtTest.QTest.mouseMove(view.viewport(),end);QtTest.QTest.mouseRelease(view.viewport(),QC.Qt.LeftButton,pos=end);pump();moved=center()
    check(np.linalg.norm(moved-start)>10 and view.factor==2.,'viewport drag changes camera centre without changing zoom')
    check((w.plot.ax.get_xlim(),w.plot.ax.get_ylim())==limits and np.array_equal(w.plot.figure.get_size_inches(),size),'viewport pan preserves axes limits and figure geometry')
    check(all(s.data.id==step and np.array_equal(s.data.x,a) and np.array_equal(s.data.y,b) for s,(a,b,step) in zip(w.visible,snapshots)),'viewport pan preserves scientific arrays and data versions')
    w.undo();check(np.allclose(center(),start,atol=1),'viewport pan can be undone');w.redo();check(np.allclose(center(),moved,atol=1),'viewport pan can be redone')
    w.set_mode('page_pan');check(w.mode=='browse' and view.tool is None,'reclicking viewport pan returns to pointer');view.reset()
    w.set_stage('track');track=w.create_track('轨迹 1');w.point_mark_button.click();middle=float(np.mean(w.plot.ax.get_ylim()));click(900,middle);click(1250,middle+10)
    w.point_shape.setCurrentIndex(w.point_shape.findData('s'));pump();w.method_scope.grab().save(str(folder/'峰值点设置.png'))
    w.grab().save(str(folder/'峰值点工作区.png'));w.guide_button.click();click(997,middle);click(1250,middle+10)
    check(len(w.draft()['initial'])==2,'guide page retains its own initial nodes')
    coordinates=copy.deepcopy(w.draft()['initial']);w.final_table.setChecked(True);w.guide_line_width.setValue(1.2);w.guide_line_style.setCurrentIndex(w.guide_line_style.findData('-.'))
    check(w.draft()['initial']==coordinates and w.draft()['final'],'guide display edits preserve coordinates and final confirmation')
    lines=[a for a in w.plot.ax.lines if a.get_gid()=='track-guide:'+track['id']]
    check(bool(lines) and lines[0].get_linestyle()=='-.' and lines[0].get_linewidth()==1.2,'guide line width and dash style are rendered')
    w.point_mark_button.click();check(w.point_shape.currentData()=='s','point shape restores independently');w.guide_button.click()
    check(w.guide_line_width.value()==1.2 and w.guide_line_style.currentData()=='-.','guide display style restores after switching methods')
    check(all(s.horizontalScrollBar().maximum()==0 for s in w.right_stack.findChildren(QW.QScrollArea)),'right parameter panes have no horizontal overflow')
    w.set_mode('idle');pump();w.method_scope.grab().save(str(folder/'引导线设置.png'));w.grab().save(str(folder/'引导线工作区.png'))
    w.toggle_track_lock(track['id']);check(not w.guide_line_width.isEnabled() and not w.guide_line_style.isEnabled(),'trajectory lock disables guide display editors')
    w.collect_settings();saved=folder/'合成示例_视区与样式.spectra';w.project.save(saved);loaded=Project.load(saved);draft=loaded.tracks[0]['editor']['drafts']['guide']
    check(draft['line_width']==1.2 and draft['line_style']=='-.','complete project preserves guide display style')
    return dict(status='passed',count=len(checks),checks=checks,dpr=w.devicePixelRatioF(),synthetic_data_only=True)


def verify_toolbar(app,window,runtime):
    folder=Path(runtime)/'工具条与视区验证';folder.mkdir(parents=True,exist_ok=True);previous=sys.excepthook;errors=[]
    sys.excepthook=lambda kind,value,tb:errors.append(''.join(traceback.format_exception(kind,value,tb)))
    try:
        report=exercise(app,window,folder)
        if errors:raise RuntimeError('\n'.join(errors))
        code=0
    except Exception:report=dict(status='failed',traceback=traceback.format_exc(),callback_errors=errors);code=1
    finally:sys.excepthook=previous
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    window.dirty=False;window.maybe_save=lambda:True;window.close();app.exit(code)
