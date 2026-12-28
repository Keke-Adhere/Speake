"""Build offline manual and executable icon from local assets and real captures."""
from pathlib import Path
import base64,html,re
from build_brand_assets import build_brand_assets

ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parent.parent
MANUAL=ROOT/'manual';MANUAL.mkdir(exist_ok=True)
ASSETS=ROOT/'src'/'spectra_workbench'/'assets'
build_brand_assets(ASSETS)

def figure(name,caption):
    file=ROOT/'runtime'/'Speake验证'/name
    data=base64.b64encode(file.read_bytes()).decode()
    return f'<figure><img alt="{html.escape(caption)}" src="data:image/png;base64,{data}"><figcaption>{html.escape(caption)}。图中使用合成验证数据。</figcaption></figure>'

def worksheet_figure(name,caption):
    file=MANUAL/name
    if not file.exists():return ''
    data=base64.b64encode(file.read_bytes()).decode()
    return f'<figure><img alt="{html.escape(caption)}" src="data:image/png;base64,{data}"><figcaption>{html.escape(caption)}。合成样例，非用户实验数据。</figcaption></figure>'

def tracking_figure(name,caption):
    file=ROOT/'runtime'/'追踪序列验证'/name
    if not file.exists():return ''
    data=base64.b64encode(file.read_bytes()).decode()
    return f'<figure><img alt="{html.escape(caption)}" src="data:image/png;base64,{data}"><figcaption>{html.escape(caption)}。合成验证数据。</figcaption></figure>'

def guided_figure():
    file=ROOT/'runtime'/'引导线三步验证'/'引导线三步工作区.png'
    if not file.exists():return ''
    data=base64.b64encode(file.read_bytes()).decode()
    return f'<figure><img alt="引导线三步原生工作区" src="data:image/png;base64,{data}"><figcaption>合成验证数据；半径/横向搜索与独立结果表。</figcaption></figure>'

def control_figure(name,caption,width=350):
    file=MANUAL/name
    if not file.exists():return ''
    data=base64.b64encode(file.read_bytes()).decode()
    return f'<figure style="max-width:{width}px"><img style="width:100%" alt="{html.escape(caption)}" src="data:image/png;base64,{data}"><figcaption>{html.escape(caption)}</figcaption></figure>'

content='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Speake 1.0.0 · 图文使用说明</title><style>
*{box-sizing:border-box}body{margin:0;font:16px/1.9 "Microsoft YaHei","Segoe UI",sans-serif;background:#f1f2f3;color:#30343b}nav{position:fixed;width:230px;inset:0 auto 0 0;overflow:auto;padding:28px 20px;background:#303030;color:#eee}nav a{display:block;color:#ddd;text-decoration:none;padding:6px 0}nav b{font-size:27px}main{max-width:1460px;margin-left:230px;padding:35px 45px}header,section{background:white;border:1px solid #ddd;border-radius:10px;padding:26px 32px;margin-bottom:24px}h1{font-size:35px;margin:0}h2{font-size:25px;margin:0 0 14px;color:#59503c}h3{font-size:19px}a{color:#755d27}p{margin:12px 0}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;text-align:left;padding:10px}th{background:#eeeae2}code,pre{background:#f1f1f1;border-radius:4px;padding:3px 6px;font-family:Consolas,"Microsoft YaHei",monospace}pre{padding:18px;overflow:auto}figure{margin:24px 0;background:#f5f5f5;border:1px solid #ddd}figure img{width:100%;display:block}figcaption{font-size:13px;color:#666;padding:10px 14px}.flow{display:flex;gap:8px;flex-wrap:wrap}.flow span{background:#eee9df;padding:12px 16px;border-radius:22px}.tip{border-left:4px solid #aa8c4d;background:#f7f4ee;padding:12px 20px}li{margin:9px 0}section{scroll-margin-top:20px}kbd{border:1px solid #bbb;background:#eee;border-radius:3px;padding:2px 6px}@media(max-width:800px){nav{position:relative;width:100%}main{margin:0;padding:15px}section,header{padding:22px}}@media print{nav{display:none}main{margin:0;padding:0}figure{break-inside:avoid}}
</style></head><body><nav><b>Speake</b><p>1.0.0 · 离线图文教程</p>'''
chapters=[('start','快速开始'),('workspace','项目与三栏'),('import','导入与 X/Y 指定'),('copy','共享数据与版本'),('screen','单点与区域屏蔽'),('stitch','拼谱强度校正'),('table','数据表与来源框'),('graph','交互绘图'),('pagezoom','两种放大与缩小'),('fit','多峰拟合与背底'),('track','峰位追踪与锁定'),('modules','分析模块与共享数据'),('save','保存与恢复'),('export','高清图形与模板'),('example','完整练习'),('faq','常见问题')]
chapters=[(key,'移除坏点' if key=='screen' else title) for key,title in chapters]+[('documents','项目中的结果表与图件'),('editable','编辑导入表与曲线排序')]
content+=''.join(f'<a href="#{key}">{title}</a>' for key,title in chapters)
logo=base64.b64encode((ASSETS/'speake.png').read_bytes()).decode()
content+=f'''<hr><a href="分析模块详细说明.html">分析模块详细说明 ↗</a></nav><main><header><img src="data:image/png;base64,{logo}" alt="Speake 软件 logo" style="width:112px;height:112px;object-fit:contain"><h1>Speake 使用说明</h1><p>从原始数据、清洗到拟合、追踪和绘图的桌面工作台。</p></header>'''
def section(key,title,body):
    if key=='fit' and (MANUAL/'拟合更新片段.html').exists():body=(MANUAL/'拟合更新片段.html').read_text(encoding='utf-8')
    if key=='track':body+='<p>当前原生页面采用两页独立草稿：建立峰值点与建立引导线，外侧淡色轮廓随所选页变化。初始点可在图内自由放置，表格提供逐点锁定、整列锁定、X/Y 编辑、右键添加行/删除/上下移动；加号在末尾添加，右键在选中行上方插入并使用相邻点中点。表格显示五行并可滚动。表格标题菜单可切换初始点与寻峰结果，两种方法的草稿、结果和锁定状态分别随完整项目保留。</p><p>显示点大小的 pt 写在数值框外，并提供点样式。搜索方式和半径/长度同排；横向模式输入完整搜索长度，即左右各一半，首末锚点仍按半径搜索。逐点锁定的数据不被自动寻峰覆盖。表格底部的最终结果勾选与加号同行；新数据或坐标修改清除确认，纯显示样式与锁定不清除。</p><p>保存为追踪结果生成独立快照，保存在项目左侧，不覆盖原始光谱或原轨迹。CSV 导出当前方法、当前表格：初始点输出峰序号与图面坐标；寻峰结果输出谱线名称和峰位 X，缺失留空。初始坐标保留为草稿，不冒充自动寻峰结果。</p>'
    if key=='track':body+='<p>锁定轨迹后，图中该轨迹的峰位编号隐藏，点及辅助线自动变为淡灰色，点适当缩小；解锁后恢复正常显示。数据和已确认峰位保留。追踪页面的“本图曲线”只负责显示，不提供排序箭头。</p>'
    if key=='workspace':body+='<p>仅在“原始数据”的“本图曲线”中提供上移、下移排序。此顺序同步到数据组、汇总列、其他图件及追踪结果；首个列表项仍对应堆叠图最下面的曲线。排序不改写 X/Y 或峰位，可撤销、重做并随项目保存。</p>'
    global content
    if key=='import':body='''<p>一次选择多个文件，在同一个导入窗口中查看。上方为当前文件预览，下方每行是一个文件，名称列可拖动边界调宽，Y 列可逐项或通过列头复选框整列勾选。点某一行，上方预览随之切换；Excel 文件可选择该文件的工作表。</p><table><tr><th>模式</th><th>X 的来源</th><th>Y 的选择</th></tr><tr><td>共用 X 列</td><td>当前第一行文件的第一列，锁定使用；其他文件的 X 灰显。</td><td>每个文件从第二列起均为 Y，可取消不需要的列。</td></tr><tr><td>单独 XY</td><td>每个文件各用自己的第一列。</td><td>其余列默认都是 Y，可逐项勾选。</td></tr></table><p>选中多行后用上下箭头调换文件顺序；共用模式的 X 来源随第一行改变。共用模式要求数据行数一致，行数不一致时请选单独 XY。空白 Y 保留，重复 X 停止并提示，不在窗口内放重复的处理选项。</p><p>点“确定”后导入；各文件原始字节与完整导入表嵌入项目。项目内导入表可以编辑，原始字节与最初数据版本仍保留。</p>'''+worksheet_figure('workflow-import.png','批量导入矩阵：文件排序、共用 X 与 Y 勾选')
    if key=='copy':body=body.replace('取消图件下某条曲线的勾','在右侧“本图曲线”取消某条曲线的勾')
    if key=='import':body+='<p>导入预览数字和矩阵数据区复选框居中；列头复选框靠左，X 列也有总开关。未勾选 X 时会提示，避免产生没有横轴的数据。识别到实际表头时显示原名称，否则预览使用 X、Y1、Y2。上下箭头已加粗放大。</p>'
    if key=='table':body=body.replace('原始导入表只读，原文件字节和处理步骤保留。','导入表可编辑、粘贴、插行和插列；原文件字节、导入快照与处理步骤保留。').replace('原始源表编辑及完整链式同步规则仍待确定，本轮不做双向写回。','导入表的修改单向更新仍关联的曲线，并重算已存的处理步骤；解除链接后的汇总列保持独立值。不写回磁盘原文件，也不反向覆盖导入表。')
    if key=='faq':body=body.replace('原始备份和 X 只读。切换到清洗，选择当前工作数据，双击 Y 编辑或留空。','点左侧导入表可编辑 X/Y 或粘贴二维数据，原始快照保留。汇总关联列通过来源更新；新增独立列可以直接编辑。')
    if key=='workspace':body='<p>界面基准字号为 11pt；自动显示模式不因高 DPI 的逻辑分辨率而缩小文字。右侧参数允许纵向滚动，左右栏可拖动调整宽度。数据表与图像使用不同的工具栏：漏斗筛选、列角色和列格式只在数据表中显示。</p><p>左栏“项目管理器”“项目内容”使用加粗的大标题。右键项目列表可新建子项目；右键内容列表可新建数据组、文件夹或保存当前图件。标题旁不再放加号和文件夹快捷按钮。数据范围缩放用标尺标记，画布视区缩放用带曲线的白色画页标记，放大镜位于小标记上方。</p>'+body
    if key=='screen':
        title='移除坏点：先选择，再确认'
        body='''<div class="flow"><span>启用移除坏点</span><span>选点或圈选</span><span>核对待移除点</span><span>确定移除</span></div><p>清洗右侧提供单点、矩形、圆或椭圆、多边形四个图标。单点选中后按 Delete 或空格提交；区域选择后点击“确定移除”。选择本身不改数据，可在确认前取消。</p><p>确认后将工作 Y 置空（NaN），保留 X 和总行数；原始备份独立保留。拟合、寻峰与统计跳过空值。撤销/重做可恢复或重新应用。移除记录也可以释放并重放后续步骤。</p><p>左侧文字、线条、圆或椭圆、矩形、多边形只添加绘图对象，与右侧移除坏点的工具分开。当前图可见曲线与处理范围共同决定可操作的数据。</p>'''+figure('03_clean.png','原生清洗工作区与坏点移除记录')
    if key=='graph':body=body.replace('文字、线条、圆形、正方形、自由多边形和自由闭合图形。绘图对象与清洗屏蔽区域分别记录。','文字、线条、圆或椭圆、矩形、多边形。绘图对象和坏点移除分别记录。按住 Shift 拖线可按主要方向约束为水平或竖直线。')
    if key=='fit':body='<p>右侧最上方“本图曲线”与左侧图件勾选联动。先选参与拟合的谱，再在“当前添峰谱”明确选一条曲线，最后指定峰附近的 X 范围与初值。堆叠抬升和显示归一化都不作为峰高，计算始终使用所选数据版本的实际 X/Y。</p>'+body
    if key=='track':body='''<p>右侧依次为本图曲线、追踪列表、引导线与寻峰。轨迹前有小锁头，后有配色色块；点色块可选默认、单色或渐变色谱。新增轨迹自动锁定上一条，锁定后默认为淡灰色。</p><ol><li><b>标记峰位：</b>“建立峰值点”逐谱标记粗略峰位，仅显示点大小；“建立引导线”显示曲线/直线选择。一个节点可单独寻峰，两个节点形成直线，多个节点可组成平滑曲线。可拖动节点或引导线；粗略位置与实际峰位分开保存。</li><li><b>寻峰：</b>默认“搜索半径”，数值为 12，可输入小数。半径以横轴单位表达，纵向按当前图面的横纵比例换算为圆形邻域；画布放大不改变此换算。引导线还可选“横向搜索”，数值为引导线左右可移动的距离，不提供纵向搜索。不论选哪一种方式，首尾标记始终使用半径搜索，单节点视为首尾同一点。点标记只对标记的谱寻峰；引导线只对邻近的谱寻找实际局部峰。点整行“寻峰”执行，每条谱最多一个结果；没有附近有效峰时保留空值，不用插值制造结果。</li><li><b>结果查看与保存：</b>寻峰后在左侧创建与当前图件同名的追踪数据条目。两列为谱线名称、峰位 X，缺失留空。解锁后双击结果 X 可修改，图上对应峰点同步移动；拖动寻到的峰点也更新结果表。可导出 CSV，整个项目仍用 Ctrl+S 保存。</li></ol><p>只对当前选中的未锁定轨迹进行编辑。Delete、Ctrl+Z、追踪撤销回退最近一个点；退到零点后保持空轨迹。Esc 或再次点击工具退出。锁定阻止标记、拖动、寻峰和表格修改；新建下一条轨迹会自动锁住前一条。谱线重排保持固定身份和峰 X，结果行及连线跟随显示顺序。</p><p>追踪中不再提供堆叠设置。清洗、拟合、追踪阶段不允许图上上下拖动谱线；原始数据与绘图的自由堆叠保留。所有图都禁用滚轮缩放。画布缩放用矢量显示副本，点和线的屏幕粗细保持不变；导出图与科学数据不变。</p>'''
    if key=='track':body+=guided_figure()
    if key=='workspace':body+='<p>只有最左侧项目栏提供向左的折叠按钮，收起后通过向右箭头恢复。中央与右侧保持打开，三栏分隔线仍可拖动调宽。</p>'
    if key=='track':body=body.replace('“建立峰值点”逐谱标记粗略峰位，仅显示点大小；“建立引导线”显示曲线/直线选择。','“建立峰值点”先选点样式，再设点大小；“建立引导线”先选曲线/直线，下一行设置线宽和实线、虚线、点线或点划线。显示样式与寻峰坐标分别保存。')
    if key=='table':body+='<p>选中列后点添加新列，会插在选中列左侧；点击空白处清除选择，再添加则放在末尾。表格和右侧列来源都可右键删除列，操作可撤销。删除表列不会清除现有图件中的历史科学数据；删除来源列时将相关曲线保留为独立版本。汇总可合并公共 X，每个导入表保留完整的列。</p>'
    if key=='pagezoom':body+='<p>上方数据范围工具只保留放大、缩小。下方画布工具依次为放大、缩小、视区平移、复原 100%。纸张放大镜先选中，再点击图像：每次宽高各缩至原视区一半，即查看原面积的四分之一；拖动矩形适配框选画布。视区平移只拖动画布视角，不改倍率、X/Y 范围、原始数据或导出图。画布复原 100% 也在白色画布的右键菜单中提供。</p>'
    if key=='export':body=body.replace('左侧最上保存图标打开统一导出','白色画布右键 → 导出高清图形，打开统一导出')
    if key=='example':body=body.replace('圈一个杂点区。','圈一个杂点区，核对后点“确定移除”。')
    if key=='faq':body=body.replace('检查区域已闭合、谱可见且在作用范围内。','检查已启用移除坏点、区域已闭合、谱可见且在作用范围内，并已点击“确定移除”。')
    if key=='documents':body='''<pre>项目 1
├─ 数据组：完整来源表与工作数据
├─ 图件：各自的视角、样式、曲线输入
├─ 拟合数据：峰位 / FWHM / 峰高 / 面积
└─ 与图件同名的追踪数据：谱线名称、峰位 X</pre><p>追踪结果每条轨迹保存为一个两列表。寻峰时生成，亦可从“峰位序列表”打开；修改解锁后的轨迹或调整图件曲线顺序时，对应结果表按谱线身份更新。缺失位置以空值占位，源数据版本过期或尚未确认的结果不作为有效数值输出。拟合结果表与旧版按轨迹分列的批量导出仍保留。</p>'''
    if key=='start':body=body.replace('展开“堆叠预览”或“单谱检查”，在该图件下勾选要显示的曲线；','点击独立图件，在右侧“本图曲线”勾选要显示的曲线；')
    if key=='workspace':body=body.replace('+ 新建，双击重命名。','右键新建，双击重命名。').replace('图件下才有。','当前图件的显隐在右侧“本图曲线”管理。').replace('左右分隔线可拖宽，不再提供折叠箭头。','分隔线可拖宽，仅左侧项目栏提供折叠箭头。')
    if key=='editable':body=body.replace('Shift / Ctrl 多选曲线，再点上下箭头调整顺序。','仅在“原始数据”中 Shift / Ctrl 多选曲线，再点上下箭头调整共享顺序。')
    if key=='faq':body=body.replace('点击 A 全图重置','点击方框中的横纵双向箭头自动适配全部数据')
    if key=='pagezoom':body='''<p>左侧工具条上方提供自动适配全部数据、横向适配与纵向适配。原来的 A 标识改为方框内横纵双向箭头。</p><table><tr><th>工具组</th><th>顺序与用途</th></tr><tr><td>数据范围</td><td>放大、缩小，改变 X/Y 观察范围。</td></tr><tr><td>画布视区</td><td>放大、缩小、视区平移、恢复 100%。移动视角或观察局部，不改变科学坐标范围、数据或导出图。</td></tr></table><p>启用画布放大后点击图像，每次查看原面积的四分之一；拖出矩形则放大所选视区。使用视区平移拖动，检查其他位置；恢复 100% 返回原画布。工作台不使用滚轮缩放。视区操作可以撤销、重做。</p><p>添加文字及下方箭头、线条、形状使用相同的图标绘制区域。复合工具主按钮选择操作，右侧小箭头展开其他类型；选中后再次点击或按 Esc 退出。普通绘图对象与右侧移除坏点分开。</p>'''+control_figure('toolbar-icons.png','T 与绘图工具对齐，右侧独立展开',175)
    if key=='track':body='''<p>先在右侧选择需要编辑的未锁定轨迹。新增轨迹会锁定上一条；锁定后隐藏编号并淡灰显示，点适度缩小，数据保留。</p><h3>① 初始峰位</h3><p>“建立峰值点”与“建立引导线”各自保留草稿和结果。峰值点页先选点样式，再设点大小；引导线页先选曲线或直线，再设线宽和线型。样式只改变显示，不修改坐标或已确认结果。初始标记与实际寻峰结果分别保存。</p><div style="display:flex;gap:20px;flex-wrap:wrap">'''+control_figure('point-controls.png','峰值点：点样式与点大小')+control_figure('guide-controls.png','引导线：连线方式、线宽与线型')+'''</div><h3>② 寻峰</h3><p>搜索方式与数值同排，默认半径 12，可输入小数。引导线还可选横向搜索，长度为整个 X 窗口，左右各一半；首尾锚点仍按半径搜索。点击“寻峰”后检查候选峰，无有效结果留空。横向窗口最大值回退需要人工核查，不能直接视为物理峰。</p><h3>③ 结果查看与保存</h3><p>表标题菜单切换初始点或寻峰结果。五行视窗可滚动，支持逐点锁定、坐标编辑、添加、插入、删除与顺序调整；锁定点不被寻峰覆盖。底部加号追加，右键在所选行上方插入，Delete 删除所选行；图上追踪的撤销回退最近添加的点。</p><p>“以此表为最终结果”确认当前方法与表格，后续数据变化会取消确认；样式变化保留确认。寻峰自动建立的结果表与图上峰点联动。“保存为追踪结果”留存独立快照，后续编辑原轨迹不会改掉快照；CSV 导出当前打开的方法和表格，缺失留空。Ctrl+S 另行保存整个项目。</p><p>曲线共享顺序只在“原始数据”调整，清洗、拟合和追踪不提供上下移动谱线。追踪中只查看本图曲线，不提供顺序调整。</p>'''
    content+=f'<section id="{key}"><h2>{title}</h2>{body}</section>'

section('start','快速开始','''<div class="flow"><span>导入并确认 X/Y</span><span>组织共享数据组</span><span>清洗或直接查看</span><span>拟合 / 追踪</span><span>独立图件与保存</span></div><ol><li>编辑 → 导入数据，核对共用 X 或独立 XY 列。</li><li>左侧数据组保存全部谱；点击组查看数值。切换五个功能区时，数据组和当前图件保持一致。</li><li>展开“堆叠预览”或“单谱检查”，在该图件下勾选要显示的曲线；不影响数据组及其他图件。</li><li>进入清洗，在当前工作版本中屏蔽异常点或校正强度。v0 原始备份始终可查看。</li><li>拟合可跳过。可直接追踪峰顶，或在分析模块中复用结果。</li><li>Ctrl+S 保存包含原文件、各步数值、图件和分析工作区的 .spectra 项目。</li></ol>'''+figure('01_raw.png','共享数据、独立图件与原生三栏工作台'))

section('workspace','项目与三栏','''<table><tr><th>位置</th><th>用途</th></tr><tr><td>标题与导航</td><td>一个深色标题行；原始数据/清洗与拟合/追踪/绘图分组排列。空白导航区域与整行同色。</td></tr><tr><td>左上</td><td>子项目名称。+ 新建，双击重命名。</td></tr><tr><td>左下</td><td>当前子项目的共享数据组、普通文件夹和多个独立图件。数据组中的谱没有显隐勾选；图件下才有。</td></tr><tr><td>中间</td><td>点击数据组看表格，点击图件看交互图。没有额外的图像/数据表切换行。</td></tr><tr><td>右侧</td><td>当前工具与当前图件的显示设置；内容多时向下滚动。</td></tr></table><p>三栏保留，左右分隔线可拖宽，不再提供折叠箭头。功能导航随窗口宽度按比例调整；图件自身横纵比独立设置。</p><pre>.spectra 完整项目
└─ 子项目 A
   ├─ 数据组 down_temperature
   │  ├─ 230 K：v0 原始备份 + 当前版本 + 全部历史步骤
   │  └─ 280 K：v0 原始备份 + 当前版本 + 全部历史步骤
   ├─ 堆叠预览：独立显隐、颜色、偏移、视角
   ├─ 单谱检查：独立当前谱、显隐与视角
   └─ 其他文件夹和图件</pre>''')

section('import','导入与 X/Y 指定','''<p>支持 CSV、TXT、DAT、XY、TSV、CHI、Excel（XLSX / XLSM / XLS）。CSV 支持常见分隔符和 UTF-8、UTF-16、GB18030 编码；Excel 可切换工作表预览。</p><table><tr><th>表结构</th><th>映射方式</th></tr><tr><td><code>X, Y1, Y2, Y3</code></td><td>勾选 Y1～Y3，指定同一 X。</td></tr><tr><td><code>X1, Y1, X2, Y2</code></td><td>每个 Y 单独指定 X；不要把 X2 当 Y。</td></tr><tr><td><code>X, Y, Fit X, Fit Y, Peak 1 Y</code></td><td>只勾选需要的 Y，核对它对应的网格。</td></tr></table><p>程序按列名先推测，导入前可改。空白 Y 保留；没有有限 X 的行无法定位，在元数据记录移除数。X 自动排序；重复 X 默认停止，也可明确选择均值合并。</p><p>原文件完整字节、原始多列表和列映射嵌入项目。以后可通过“指定 X/Y…”重新解释原表并生成新原始组，原组保留。原始备份 Y 与 X 不可直接改写。</p>''')

section('copy','共享数据组、版本与图件','''<p>五个功能区是工具选择，共用同一组科学数据，不再要求复制五套数据。原始数据区管理原始分组；清洗追加工作数据步骤，拟合与轨迹记录具体源数据版本。</p><p>“当前工作数据”显示最新的工作版本；“v0 原始备份”只读预览最初导入值，不能直接修改。每个处理步骤均随项目保存，撤销回到之前的工作版本。旧项目已有的独立副本仍保留各自 ID 和来源，升级时不擅自合并或删除。</p><div class="tip">图件显隐与科学数据分开。取消图件下某条曲线的勾，只隐藏这张图中的曲线；数据组和其他图件仍保留它。图件中看不到的谱，不会因此从数据表消失。</div><p>同一项目可保存多个图件、查看全部数据，关闭后恢复上次子项目、工具、文档类型和树展开状态。</p>''')

section('screen','单点与区域屏蔽：X 不变，Y 置空','''<p>右侧“点/区域”先选单点或区域。单点模式显示点线，点击要排除的点；区域模式选择矩形、正方形、圆形、椭圆、多边形或自由圈选。</p><ul><li>矩形/圆形等：按住左键拖动。</li><li>多边形：逐点添加顶点，点击首点或双击闭合，Esc 退出。</li><li>自由圈选：按住左键画封闭区域后松开。</li><li>堆叠、叠合和单谱均按图面实际位置选择，仅修改可见且属于处理范围的谱。</li></ul><p>圈内点立即变成空白 Y（计算中为 NaN），曲线在此断开。X 与总行数保持不变；0 是有效数字，不能代替缺失。拟合与寻峰跳过空值。</p><p>区域列表勾选启用/释放；右键可切换轮廓或移除。释放时重放其后的列计算、归一化等步骤。撤销/重做也可恢复。</p>'''+figure('03_clean.png','区域绘画工具与屏蔽记录'))

section('stitch','拼谱强度校正','''<p>适用于 CCD 谱段边缘响应造成的台阶。切换“强度校正”，输入各段最后一个采样点 X，或在主图点击接缝；可逐段指定可信中心，留空取中点。</p><ol><li>选作用范围，确认分段适用于所有目标。</li><li>例如两段 X=0～10 与 10.1～20，填写第一段末尾 <code>10</code>。</li><li>预览原曲线、校正曲线、乘法因子与接缝前后参考差值。</li><li>核对后应用。预览本身不写入数据。</li></ol><p>每段中心倍率为 1，左右分别作二次过渡。默认倍率 0～1，把较强边缘衰减到共同参考；取消限制允许升高。接缝 X 为相邻末尾/开头 X 的中点。</p><div class="tip">参考区有空值、零附近或非正强度会停止提示。参考点数大于 1 时请查看实际校正差值。应用前需核对真实峰与背底。</div>''')

section('table','数据表、来源框与独立列','''<p>点击左侧数据组，查看 A(X) 与多列 Y 的汇总；点击组内某一数据项，查看嵌入项目的完整原始导入表。原始导入表只读，原文件字节和处理步骤保留。点与数据组平级的同名图件可返回堆叠图。</p><p>列头及长名称、单位、注释、F(x) 四行加粗居中，黄色固定；数值和行号右对齐。数据区底色、字体颜色与加粗可从数据工具栏设置，不能改变特殊表头的黄色。F(x) 默认空白。列头右上角的小锁链与右侧列来源对应。</p><h3>多列选择和解除链接</h3><ol><li>点击列头选择整列数值，按住左键横向拖动可连续选择多列；Ctrl 可追加选择。</li><li>在已选列头右键 → 解除链接（保留数值）。只移除上游来源关联，不删除当前工作数据或现有图件，可撤销和重做。</li><li>特殊表头可单独选中复制；整列选择默认从第一行数值开始，不混入四行特殊表头。</li></ol><h3>扩展来源框</h3><ol><li>点击左侧原始数据项。已参与汇总的列从列头到最后一行有完整粗框；相邻列共用外边界。</li><li>右键 → 更改框选数据范围。此时才启用边界拖动；也可在临时编辑栏输入左右列号。</li><li>将右边界扩展到所需列后，点“应用扩展”。新增列插入原来源块之后，后面的显示字母顺移，已有列固定标识与图件引用不变。</li><li>当前操作只扩展，不通过缩小框隐式删除旧列。未纳入现有图件的新数据不自动增加曲线，可另存新图件使用。</li></ol><p>原始源表编辑及完整链式同步规则仍待确定，本轮不做双向写回。保留的旧版 X/Y 公式可在数据清洗等工具的汇总表中，选 Y 列后右键“工作 Y 列计算”，例如 <code>Y * 2</code>；处理追加步骤并保留空值。新列引用语法和表格漏斗表达式仍待确定，既有分析筛选在分析模块中保留。</p>'''+worksheet_figure('worksheet-summary.png','新工作表：六列汇总、固定黄色特殊表头及列来源')+worksheet_figure('worksheet-source.png','原始导入表与来源框：仅显式进入后编辑范围')+worksheet_figure('worksheet-expanded.png','来源框扩展后插入新列，旧列按固定标识保留'))

section('graph','图形交互与对象编辑','''<table><tr><th>操作</th><th>效果</th></tr><tr><td>双击轴标题或注释文字</td><td>在图面原位输入，Enter 确认，Esc 取消；单击有选择框，可拖动。</td></tr><tr><td>双击其他图面 / 右侧图形属性</td><td>打开范围、轴、曲线、图例与画布参数。</td></tr><tr><td>自由堆叠</td><td>直接拖动曲线上下移动；Ctrl 多选曲线可一起移动。只改显示偏移，不改原始 X/Y 或峰位。</td></tr><tr><td>指定距离堆叠</td><td>统一间距，停止单条拖动；“自动”重新分布曲线。</td></tr><tr><td>左侧文字与绘图工具</td><td>文字、线条、圆形、正方形、自由多边形和自由闭合图形。绘图对象与清洗屏蔽区域分别记录。</td></tr><tr><td>A / 横向 / 纵向适配</td><td>全图重置，或保持另一方向重算当前可见方向范围。</td></tr><tr><td>放大 / 缩小 / 平移</td><td>框选放大、点击缩小、平移及围绕指针滚轮缩放。</td></tr><tr><td>撤销 / 重做</td><td>屏蔽、数值处理、文字、颜色、偏移、绘图对象与视图变化可回退。</td></tr><tr><td>右键适配画布</td><td>保持图件横纵比尽量填满可用空间。</td></tr></table><h3>坐标轴</h3><p>图形属性 → 坐标轴与范围：分别调整 X/Y 刻度方向（向内、向外、双向）、主刻度数（0 为自动）、每格次刻度数、数字显示间隔、刻度长度、轴线宽度。四边边框与刻度、X/Y 数字与标题可分别隐藏。</p><p>数字支持普通、科学计数法和指定小数位。Y 默认科学计数法，避免大强度数值挤占绘图区。图例和谱名标注默认关闭，需要时在“曲线与图例”中打开。各图件设置互相独立。</p>''')

section('pagezoom','两种放大与缩小','''<table><tr><th>工具标记</th><th>用途</th><th>是否改变 X/Y 范围</th></tr><tr><td>放大镜 + 数据小标记</td><td>框选查看某个数据区间，或缩小回更大数据范围</td><td>改变坐标范围</td></tr><tr><td>放大镜 + 纸张小标记</td><td>把当前画布在屏幕上放大或缩小，滚动查看局部</td><td>不改变坐标范围</td></tr><tr><td>纸张复原</td><td>回到 100% 画布视区</td><td>不改变坐标范围</td></tr></table><p>例如先用数据放大镜选定 1000–1400 cm⁻¹，再用纸张放大镜检查局部线条和文字：坐标范围仍为 1000–1400 cm⁻¹。纸张视区缩放不是新的科学处理步骤，不改谱值、峰位或导出图尺寸与 DPI。</p>'''+worksheet_figure('page-zoom.png','画布视区放大：屏幕可滚动查看，科学坐标范围保持不变'))

section('fit','多峰拟合与可选手工背底','''<p>切到拟合，使用同一数据组的当前工作版本。原有高斯、洛伦兹、伪 Voigt、多峰与约束保留。</p><ol><li>单谱选当前图；堆叠先勾选谱，检查“选择拟合谱与峰轨迹”。</li><li>自动寻峰、点击添峰、从轨迹生成或复制初值。拖三角改峰位/峰高，拖方块改 FWHM。</li><li>可逐峰或统一固定峰位、宽度、强度。未选中谱不拟合；未选中或已锁定轨迹峰固定在模型内。</li><li>选独立拟合或顺序延续初值，再运行当前谱或批量。</li></ol><p>减背底可选。勾选后先编辑并确认折线或自然三次样条锚点，预览保存，再拟合扣背底数据；未勾选沿用背景模型。数据版本改变后需重新确认背底。</p><p>空值不进入最小二乘，有效点不足会提示。参数、残差、源版本和诊断保留；可继续统计与分段趋势。</p>'''+figure('04_fit.png','原生拟合工作区：验证合成峰中心'))

section('track','不拟合也能追踪峰位','''<p>新建峰轨迹，在第一谱点目标峰，逐谱审核。尖峰可直接吸附附近峰顶，无需拟合。</p><ul><li>引导线是粗略路径：先拖节点或整线，再沿线在附近寻峰。</li><li>自动建议与人工确认分别保存，猜错可拖动或点击修正。</li><li>每条右侧锁头独立锁定/释放。锁定确认当前有效结果，阻止拖动、自动寻峰和拟合回写。</li><li>可隐藏、灰显、改符号；虚线连接默认关。</li><li>可记录未出现/消失，导出每条轨迹一列，缺失留空。</li></ul><p>锁定提交到项目内存，落盘仍需保存完整项目。</p>''')

section('modules','分析模块与内部共享数据','''<p>顶部“分析模块”提供原有真实计算窗口。<a href="分析模块详细说明.html">打开原有模块图文详细教程</a>。</p><table><tr><th>模块</th><th>用途</th></tr><tr><td>原始数据加和</td><td>母项目/子项目/拟合文件夹/curves 扫描，指定 X/Y；默认 X 四位小数可改。公共范围、自定范围或并集补零，对齐后加和。</td></tr><tr><td>通用曲线</td><td>外部表或项目内部表，列计算、分段拟合。</td></tr><tr><td>峰参数处理/统计</td><td>Dioptas、Raman、其他来源；汇总池保留初始数据，筛选确认后选择、统计、追加系列、绘图，保留均值/加权重心与各参数自身总体 SD。</td></tr><tr><td>P–V</td><td>内部或外部表指定 P、V，状态方程拟合与导出。</td></tr><tr><td>项目数据表/列计算</td><td>从原始曲线、峰结果、统计表和计算结果生成共享表，后续模块复用。</td></tr></table><p>统计结果可创建新的峰参数项目，供跨压力/温度比较、二次统计和绘图，不必先导出再导入。共享表是明确提交的快照，源数据变更后可重新提取。</p><p>误差棒使用所选 Y 自身的总体 SD：峰位配峰位 SD、FWHM 配 FWHM SD。FWHM 是谱峰半高全宽，与统计 SD 不同；作为谱宽范围时上下各半个 FWHM。</p>''')

section('save','保存、版本与恢复','''<p><kbd>Ctrl+S</kbd> 保存完整 .spectra，包括原始文件、工作数据、所有步骤、列映射、分组、图件、轨迹、拟合、分析区和导出偏好。</p><p>另存为创建独立文件；“保存版本副本”保留带时间的版本。已有正式文件保存时维护 .bak。关闭有未保存修改时询问保存/放弃/取消。</p><p>自动恢复在编辑菜单，作为补充；日志、恢复和验证文件集中在上级 <code>z_过程文件/Speake_1.0.0_source/runtime</code>。</p><p>Delete 或右键移除为归档，可撤销，也可在编辑菜单的恢复与版本入口找回。原有 SpectraWorkbench 发布不覆盖。Speake 可读取旧 .spectra；含新缺失数据的项目请用 Speake 打开。</p>''')

section('export','高清导出与模板','''<p>左侧最上保存图标打开统一导出：PNG、TIFF、BMP、JPEG、PDF、SVG。输入厘米尺寸与 DPI，直接渲染图件，不截屏。</p><p>18 × 13 cm、600 DPI 约为 4252 × 3071 像素。BMP 并不天然比 PNG 高清，相同像素与 DPI 下均可无损；PDF/SVG 供矢量排版。</p><p>同一项目记住成功导出的格式、DPI、尺寸和目录。模板保留配色、坐标轴、显示、图例与注释，单条样式按曲线顺序复用；模板保存在项目和软件模板目录。</p><p>编辑 → 导出数据可选列与轨迹，输出当前与各步数据、拟合和统计。屏蔽 Y 导出空白，X 保留。</p>''')

section('example','完整练习：两组压力序列','''<ol><li>帮助 → 示例项目，载入合成数据，或导入 <code>40GPa.csv</code>、<code>71GPa.csv</code>。</li><li>原始区建升压/降压组，批量命名可用正则提取压力或手动填实验条件。</li><li>进入清洗，选择当前工作版本，堆叠看走势，单谱检查个别点。</li><li>勾选待处理谱，圈一个杂点区。打开表格核对 Y 空白、X 与行数不变。</li><li>拼谱台阶用强度校正：填段尾、预览因子、检查接缝再应用。</li><li>直接切换到追踪，建峰 1，沿线找峰、审核锁定；需要拟合时再切换到拟合区。</li><li>绘图区使用同一数据组，新建堆叠、单谱或不同配色的多个图件，改轴、图例、参考线并存模板。</li><li>保存项目，导出峰位序列和高清图。</li></ol>''')

section('faq','常见问题','''<details open><summary>为什么曲线显示不全？</summary><p>图件保存当前视角，数据修改通常保留视角。点击 A 全图重置，或横/纵适配；也可拖动分隔线调整图面宽度。</p></details><details><summary>圈了却没有消失？</summary><p>检查区域已闭合、谱可见且在作用范围内。堆叠按偏移后的位置圈选，空白圈不会改数据。</p></details><details><summary>表格不能修改？</summary><p>原始备份和 X 只读。切换到清洗，选择当前工作数据，双击 Y 编辑或留空。</p></details><details><summary>拟合不动或轨迹不能拖？</summary><p>检查谱勾选、峰选择、统一锁和轨迹锁头。数据版本改变后旧结果会标记对应旧步骤。</p></details><details><summary>旧功能在哪里？</summary><p>分析模块中保留加和、通用曲线、峰参数统计、P–V 与列计算，详见保留的离线详细教程。</p></details>''')
practical=ROOT/'runtime'/'交互追踪验证'
def practical_figure(name,caption):
    file=practical/name
    if not file.exists():return ''
    encoded=base64.b64encode(file.read_bytes()).decode()
    return f'<figure><img alt="{html.escape(caption)}" src="data:image/png;base64,{encoded}"><figcaption>{html.escape(caption)}。合成验证数据。</figcaption></figure>'
section('documents','项目中的拟合数据、追踪数据与独立图件','''<pre>项目 1\n├─ 数据组：完整来源表与工作数据\n├─ 图件：各自的视角、样式、曲线输入\n├─ 拟合数据：峰位 / FWHM / 峰高 / 面积\n└─ 追踪数据：原文件名、X、每条轨迹一列</pre><p>编辑 → 保存当前图件到项目，可建立独立图件。编辑 → 保存拟合结果表到项目，或保存追踪结果表到项目，将当前结果作为独立表列入左侧项目内容，随完整 .spectra 保存。也可在图面右键保存图件到项目。</p><p>结果表按原文件名、第 1 列设置的 X、数据组等组织；轨迹缺失值留空。结果表为明确保存的数值快照，源数据和计算版本同时保留，不因后续调整显示而改写。拟合本身可选，不拟合也能保存追踪峰位序列。</p>'''+practical_figure('追踪工作区.png','追踪工作区、参与曲线与独立锁头')+practical_figure('独立结果表.png','项目中的独立追踪结果表'))
section('editable','编辑导入表与曲线排序','''<h3>导入表的编辑范围</h3><p>在项目内双击 X/Y 单元格修改，或按 Ctrl+V 粘贴二维区域；最后空行可继续填写，右键可插入空行。磁盘原文件、嵌入的原文件字节、导入快照和旧科学数据版本都保留。</p><p>导入表修改单向更新仍有关联的曲线；已保存的清洗公式等按原顺序重算。解除列链接后，汇总值独立保存，源表修改不再影响该列。改变 X 网格时，如果已存在按行移除坏点或单元格操作，会停止并说明，避免把操作错配到其他点。共用 X 追加或插入行时，其他关联 Y 以空值补齐。</p><h3>曲线只在右侧管理</h3><p>左侧图件是与数据组平级的叶条目。点图件后，右侧“本图曲线”显示图件及其曲线；Shift / Ctrl 多选曲线，再点上下箭头调整顺序。隐藏不会重排颜色或其余曲线位置；重新勾选回到原位置。</p><p>堆叠模式不显示逐谱前后按钮；只有单谱模式显示。自由堆叠的间距输入禁用，指定间距堆叠时才启用；原始数据预览不显示处理范围和数据版本选择。</p>'''+worksheet_figure('workflow-source.png','可编辑导入表、固定黄色表头和统一来源框')+worksheet_figure('workflow-curves.png','右侧曲线树与多选排序'))
content+='</main></body></html>'
(MANUAL/'使用说明.html').write_text(content,encoding='utf-8')
if (PROJECT/'使用说明.html').is_file():
    legacy=(PROJECT/'使用说明.html').read_text(encoding='utf-8').replace('谱析','Speake')
    legacy=re.sub(r'<p>项目目录为 <code>.*?</p>','<p>分析模块的入口统一在顶部“分析模块”。教程中的示例用于说明操作；项目保存位置由使用者选择。</p>',legacy,count=1,flags=re.S)
    legacy=legacy.replace('<main>','<main><section><h2>分析模块详细参考</h2><p>主工作台已改版，原始数据与清洗请参照 <a href="使用说明.html">Speake 新版说明</a>。此页保留分析模块的方法、图解和例子；入口统一在顶部“分析模块”。</p></section>',1)
else:legacy=(MANUAL/'分析模块详细说明.html').read_text(encoding='utf-8')
(MANUAL/'分析模块详细说明.html').write_text(legacy,encoding='utf-8')
(ROOT/'发布说明.txt').write_text('''Speake 1.0.0
启动：Speake_1.0.0.exe。无需安装 Python，整个文件夹需一起保留。
原生三栏：原始数据 / 数据清洗 / 拟合 / 追踪 / 绘图。
旧加和、通用曲线、峰参数统计、P–V 和共享数据均在“分析模块”。
点数据组看表格，点图件看图；双击图编辑属性。
五工具共享数据组；坏点先选择后确认，保留 X 和行数，工作 Y 置空。
Ctrl+S 保存完整 .spectra，包含原文件与各步数据。
旧程序未覆盖。使用说明.html 为新版教程，分析模块详细说明.html 为详细参考。
源代码、构建、验证和日志放在上级 z_过程文件/Speake_1.0.0_source。
验证使用合成数据，不代表真实实验结论。
本轮新增完整导入表、固定黄色特殊表头、列来源标记、多列解除链接、可撤销的来源框扩展，以及不改变坐标范围的画布视区放大/缩小/复原。完整列引用语法与上游编辑同步规则仍待确定。
本轮交互：本图曲线在右侧最上方；追踪提供 +、独立开合锁头和双页点表；可在编辑菜单保存拟合/追踪结果表及独立图件到完整项目。拟合先指定曲线，显示抬升不计入真实峰高。画布放大支持点击和拖框，图形工具与坏点选择互相独立。
导入和表格更新：批量文件共用 X / 单独 XY 矩阵；文件排序与预览联动；项目导入表支持编辑、粘贴与插行列；原文件不写回。新列插在选中列左侧，未选时追加；右侧列来源可删除。图件曲线统一在右侧管理，原始数据支持多选排序，隐藏保留颜色与位置。
显示更新：界面基准字号增至 11pt，功能区与标题适度增大；自动模式使用可读字号，右侧内容用滚动显示。漏斗等数据工具仅在数据表视图显示，图像视图使用绘图工具。
2026-12-27 更新（版本仍为 1.0.0）：锁定轨迹后隐藏峰位编号，点与辅助线变为淡灰色、点略缩小。排序箭头只在原始数据保留，顺序同步到数据组、汇总列、图件与追踪结果；原始 X/Y、峰位与曲线颜色不变，可撤销、重做和保存。
追踪点表：建立峰值点 / 建立引导线分别保留草稿和结果，带所选页的淡色包围轮廓。点可自由放置，大小与形状分别设置；点表支持逐点/整列锁定、坐标编辑、右键插行/删除/上下移动，五行窗口可滚动。
表格标题菜单可切换初始点与寻峰结果。搜索方式与数值同排，横向搜索使用完整长度，首末锚点仍按半径搜索。已锁定的点不被寻峰覆盖。
最终结果勾选与加号同排；首次仅一种方法有数据时默认确认，数据修改清除确认。保存为追踪结果生成独立项目表；CSV 导出当前方法和当前表格。完整项目保留双页数据、逐点锁定与来源版本。
工具条更新：数据缩放只保留放大、缩小；画布依次为放大、缩小、视区平移和恢复 100%。视区平移不改变坐标范围或数据，可撤销重做。Auto 图标改为方框内横纵双向箭头。
点与线设置：点样式在上，点大小在下；引导线先选连线方式，再设置线宽和线型。图标与文字分别居中，线型用图形预览，样式随方法草稿保存。
绘图工具按 T 的内容范围统一并跟随窗口缩放，右侧独立展开箭头；使用 SVG 图标，保留 qsvgicon 插件和 assets/toolbar。
''',encoding='utf-8')
print('Prepared offline manual and icon:',MANUAL)

