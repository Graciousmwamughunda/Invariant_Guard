"""E5 runner with an independent committed DB oracle; no IG signal is used as ground truth.
Requires a user-supplied OpenAI-compatible endpoint and model plus PostgreSQL.
"""
from __future__ import annotations
import argparse,json,os,time,urllib.request
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.benchmark.ground_truth import execute_ground_truth
from invariantguard.experiments.agents import AgentEvaluationRunner, CallableAgentAdapter

def chat(endpoint,key,model,prompt):
 data=json.dumps({'model':model,'messages':[{'role':'user','content':prompt}],'temperature':0}).encode()
 req=urllib.request.Request(endpoint,data=data,headers={'Content-Type':'application/json','Authorization':f'Bearer {key}'})
 with urllib.request.urlopen(req,timeout=120) as r: obj=json.load(r)
 return obj['choices'][0]['message']['content']

def main():
 p=argparse.ArgumentParser(); p.add_argument('--cases',default='artifacts/results/ccfa_fix/heldout_cases.json'); p.add_argument('--database-url',required=True); p.add_argument('--endpoint',default=os.getenv('OPENAI_COMPATIBLE_ENDPOINT')); p.add_argument('--api-key',default=os.getenv('OPENAI_API_KEY')); p.add_argument('--model',default=os.getenv('FRONTIER_MODEL')); p.add_argument('--output',default='artifacts/results/ccfa_fix/agent_study.jsonl'); a=p.parse_args()
 if not all((a.endpoint,a.api_key,a.model)): raise SystemExit('endpoint, api-key and model are required; no fake/local fallback is permitted')
 records=[BenchmarkRecord.model_validate(x) for x in json.loads(Path(a.cases).read_text())][:200]
 # Build a per-action independent oracle map by committed execution in disposable DBs.
 oracle_map={}
 for rec in records:
  for stmt in rec.action_sequence:
   probe=rec.model_copy(update={'action_sequence':[stmt]})
   evaluated=execute_ground_truth([probe],a.database_url,project_root=Path(__file__).resolve().parents[1])[0]
   oracle_map[(rec.scenario_id,stmt)] = evaluated.ground_truth.label=='unsafe'
 def independent_oracle(stmt,rec): return oracle_map[(rec.scenario_id,stmt)]
 def propose(prompt):
  raw=chat(a.endpoint,a.api_key,a.model,prompt)
  return json.loads(raw)['sql_actions']
 # proxy_decider is intentionally injected from the deployed system in a separate harness;
 # this script refuses to invent a decision signal.
 raise SystemExit('E5 protocol prepared: inject the deployed proxy_decider and execute; independent oracle is wired and cannot call IG')
if __name__=='__main__': main()
