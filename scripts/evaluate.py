"""Deterministic baseline evaluator for the first 25 supplied intents."""
import json,sys,time,statistics
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.main import app
DATA=Path(__file__).resolve().parents[1]/'dataset'/'1797832421911-twiggy_genie_v1'/'twiggy_genie_v1'/'intents.json'
client=TestClient(app); intents=json.loads(DATA.read_text())[:25]
rows=[]
for item in intents:
    start=time.perf_counter(); p=item['profile']; payload={**p,'budget':item['expect'].get('max_total',500)}
    token=client.post('/api/eval/token',json=payload).json()['token']; h={'Authorization':'Bearer '+token}
    # Search with declared price bound; filters remain enforced in backend.
    r=client.post('/api/search',headers=h,json={'max_price':item['expect'].get('max_total',payload['budget'])})
    results=r.json(); violations=0
    for x in results:
        d=x['dish']; allergens=set(a.lower() for a in p.get('allergens',[]))
        if allergens.intersection(a.lower() for a in d.get('allergens',[])): violations+=1
        if p['diet'] in ('veg','jain') and d['veg_type']!='veg': violations+=1
        if p['diet']=='jain' and not d.get('jain_friendly'): violations+=1
    success=bool(results) and violations==0
    rows.append({'id':item['id'],'success':success,'violations':violations,'tool_calls':1,'latency_ms':round((time.perf_counter()-start)*1000,2)})
print(json.dumps({'intents_run':len(rows),'task_success_rate':None, 'candidate_coverage_rate':round(sum(x['success'] for x in rows)/len(rows),3),'constraint_violations':sum(x['violations'] for x in rows),'average_tool_calls':statistics.mean(x['tool_calls'] for x in rows),'average_latency_ms':round(statistics.mean(x['latency_ms'] for x in rows),2),'estimated_llm_cost_usd':0.0,'note':'Task success is not claimed: this is a deterministic catalogue-coverage and guardrail baseline, not a full end-to-end natural-language agent evaluation.','cases':rows},indent=2))
