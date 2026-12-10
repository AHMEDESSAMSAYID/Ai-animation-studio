import argparse,json,pathlib,re,os,tempfile,datetime
P=argparse.ArgumentParser();P.add_argument('--workspace',required=True);P.add_argument('--series',required=True);P.add_argument('--episode');P.add_argument('action',choices=['init','new-episode','status','submit','approve','revise']);P.add_argument('--draft');P.add_argument('--by');P.add_argument('--stage');a=P.parse_args()
def fail(m):raise SystemExit(m)
for x in [a.series,a.episode]:
 if x is not None and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',x):fail('Invalid ID')
root=pathlib.Path(a.workspace).resolve();base=root/a.series;setup=base/'series.json';p=base/'episodes'/a.episode/'state.json' if a.episode else setup
stages=json.loads((pathlib.Path(__file__).resolve().parents[1]/'config/workflow.json').read_text(encoding='utf-8'))['stages'];seq=stages[1:] if a.episode else stages[:1]
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def save(s):
 p.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(dir=p.parent);os.close(fd);pathlib.Path(tmp).write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,p)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
if a.action in ['init','new-episode']:
 if p.exists():fail('Already exists; use status')
 if a.action=='init' and a.episode:fail('init is for series only')
 if a.action=='new-episode' and (not a.episode or not setup.exists() or read(setup)['index']!=1):fail('Approved setup required')
 s={'series':a.series,'episode':a.episode,'index':0,'records':{},'history':[]};save(s)
else:
 if not p.exists():fail('Not initialized')
 s=read(p)
 if a.action=='revise':
  ids=[x['id'] for x in seq]
  if a.stage not in ids or ids.index(a.stage)>s['index']:fail('Invalid revision stage')
  if not a.by:fail('Revision actor required')
  n=ids.index(a.stage);s['history'].append({'action':'revise','by':a.by,'at':now(),'archived':{k:v for k,v in s['records'].items() if k in ids[n:]}});s['records']={k:v for k,v in s['records'].items() if k in ids[:n]};s['index']=n;save(s)
 elif a.action!='status':
  if s['index']>=len(seq):fail('Complete; use revise')
  stage=seq[s['index']];k=stage['id']
  if a.action=='submit':
   if not a.draft:fail('Draft JSON required')
   d=read(pathlib.Path(a.draft));missing=[x for x in stage['required'] if not isinstance(d,dict) or x not in d or d[x] in (None,'',[],{}) or (isinstance(d[x],str) and not d[x].strip())]
   if missing:fail('Missing: '+', '.join(missing))
   s['records'][k]={'status':'pending','data':d,'submitted_at':now()};save(s)
  elif a.action=='approve':
   if not a.by or a.stage!=k or s['records'].get(k,{}).get('status')!='pending':fail('Explicit actor, current stage and pending draft required')
   s['records'][k].update(status='approved',approved_by=a.by,approved_at=now());s['index']+=1;save(s)
print(json.dumps({'current_stage':seq[s['index']] if s['index']<len(seq) else None,'state':s},ensure_ascii=False,indent=2))
