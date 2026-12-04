#!/usr/bin/env python3
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess,sys,tempfile
from datetime import datetime
from zoneinfo import ZoneInfo
root=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description='Replay baseline and supplementary RTL in a temporary directory and compare retained CSV bytes.')
parser.add_argument('--ghdl',default=shutil.which('ghdl') or str(root/'.tools/ghdl/bin/ghdl'))
parser.add_argument('--record-date',default=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat())
args=parser.parse_args()
with tempfile.TemporaryDirectory(prefix='thesis-review-') as temp:
    copied=Path(temp)/'python_test';copied.mkdir()
    for name in ('rtl','models','testbenches'):
        shutil.copytree(root/name,copied/name,ignore=shutil.ignore_patterns('__pycache__'))
    for name in ('run.py','cases.py','vcd_utils.py','source_manifest.json','runtime_aba.py'):
        shutil.copy2(root/name,copied/name)
    for name in ('data','vectors','reports'): (copied/name).mkdir()
    ghdl=Path(args.ghdl).resolve()
    proc=subprocess.run([sys.executable,str(copied/'run.py'),'--no-plots','--ghdl',str(ghdl)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (root/'reports/revision_baseline_replay.log').write_text(proc.stdout)
    if proc.returncode: print(proc.stdout[-6000:]);raise SystemExit(proc.returncode)
    summary=json.loads((copied/'reports/summary.json').read_text())
    identical=[]
    for result in summary['results']:
        name=result['name'];fresh=copied/'data'/(name+'.csv');original=root/'data'/(name+'.csv')
        if fresh.read_bytes()!=original.read_bytes(): raise AssertionError('Replayed CSV differs: '+name)
        identical.append({'case':name,'sha256':hashlib.sha256(fresh.read_bytes()).hexdigest()})
    proc=subprocess.run([sys.executable,str(copied/'runtime_aba.py'),'--ghdl',str(ghdl)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (root/'reports/revision_aba_replay.log').write_text(proc.stdout)
    if proc.returncode: print(proc.stdout[-6000:]);raise SystemExit(proc.returncode)
    if (copied/'data/runtime_aba.csv').read_bytes()!=(root/'data/runtime_aba.csv').read_bytes(): raise AssertionError('Supplementary CSV differs')
    result={'date':args.record_date,'scope':'Isolated temporary-directory RTL replay; existing archived data unchanged.',
      'baseline':{k:summary[k] for k in ('source_commit','ghdl','cases','passed','compared_port_samples','compared_internal_samples')},
      'baseline_csv_files_byte_identical':len(identical),'baseline_csv_sha256':identical,
      'supplementary_aba':json.loads((copied/'reports/runtime_aba.json').read_text()),'supplementary_csv_byte_identical':True}
    (root/'reports/revision_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('baseline_csv_sha256','supplementary_aba')},ensure_ascii=False,indent=2))
