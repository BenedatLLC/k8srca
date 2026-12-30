"""Step 4 of plan 016: per scenario, sessions that listed pods over every namespace,
and the size of their tool results. Offline, from run files and saved workspaces."""

import json,sys,glob,os,collections
root=sys.argv[1]; runs=sys.argv[2:]  # run files (jsonl) to read session->scenario from
sess={}
for rf in runs:
    for l in open(rf):
        try: r=json.loads(l)
        except Exception: continue
        if isinstance(r,dict) and r.get('session_id') and r.get('scenario_id'):
            sess[r['session_id']]=r['scenario_id']
ev={}
for d in glob.glob(root+'/**/workspaces/sesn_*', recursive=True)+glob.glob('.k8srca/workspaces/sesn_*'):
    ev.setdefault(os.path.basename(d), d)
out=collections.defaultdict(lambda: {'sessions':0,'with_evidence':0,'all_ns_listing':0,'pod_listings':0,'result_kb':[]})
for s,sc in sess.items():
    o=out[sc]; o['sessions']+=1
    d=ev.get(s)
    if not d: continue
    files=glob.glob(d+'/evidence/*/*.json')
    if not files: continue
    o['with_evidence']+=1
    allns=False; size=0
    for f in files:
        size+=os.path.getsize(f)
        if 'get_pod_summaries' in f:
            o['pod_listings']+=1
            try: a=json.load(open(f)).get('arguments') or {}
            except Exception: a={}
            if not a.get('namespace'): allns=True
    o['all_ns_listing']+=allns; o['result_kb'].append(round(size/1024))
res={k:{**v,'result_kb_mean':round(sum(v['result_kb'])/len(v['result_kb'])) if v['result_kb'] else None} for k,v in sorted(out.items())}
for v in res.values(): v.pop('result_kb')
print(json.dumps(res,indent=0))
