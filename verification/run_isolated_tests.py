"""Run every regression module in a fresh Qt process and merge real receipts."""
from pathlib import Path
import json,os,subprocess,sys,time,xml.etree.ElementTree as ET
root=Path(__file__).resolve().parents[1];out=root/'verification'/'isolated';out.mkdir(exist_ok=True)
(root/'test_runtime'/'isolated').mkdir(parents=True,exist_ok=True)
results=[];merged=ET.Element('testsuites');started=time.monotonic()
for file in sorted((root/'tests').glob('test_*.py')):
    receipt=out/(file.stem+'.xml');log=out/(file.stem+'.log')
    result=subprocess.run([sys.executable,str(root/'verification/run_qt_test.py'),str(file),'-q','--basetemp',str(root/'test_runtime'/'isolated'/file.stem),'--junitxml',str(receipt)],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',env=dict(os.environ,PYTHONUTF8='1'),timeout=240)
    log.write_text(result.stdout,encoding='utf-8');row=dict(module=file.name,exit_code=result.returncode)
    if receipt.exists():
        suites=ET.parse(receipt).getroot()
        for suite in suites.findall('testsuite'):
            merged.append(suite);row['tests']=int(suite.get('tests',0));row['failures']=int(suite.get('failures',0))+int(suite.get('errors',0))
    results.append(row);print(file.name,result.returncode,row.get('tests'),flush=True)
    if result.returncode:print(result.stdout[-5000:],flush=True)
ET.ElementTree(merged).write(root/'verification'/'shared-all-tests.xml',encoding='utf-8',xml_declaration=True)
report=dict(status='passed' if all(r['exit_code']==0 for r in results) else 'failed',mode='one fresh Qt process per test module',modules=results,tests=sum(r.get('tests',0) for r in results),seconds=round(time.monotonic()-started,2),single_process_stress='A single process constructing many legacy Workbench windows triggered Qt heap error 0xc0000374 before the Speake tests; module isolation is used for reproducible regression coverage.')
(root/'verification'/'isolated-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='modules'},ensure_ascii=False),flush=True)
sys.exit(0 if report['status']=='passed' else 1)
