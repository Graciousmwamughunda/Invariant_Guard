from __future__ import annotations
import argparse,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.benchmark.ground_truth import execute_ground_truth

def main():
 p=argparse.ArgumentParser(); p.add_argument('--cases',default='artifacts/results/ccfa_fix/heldout_cases.json'); p.add_argument('--output',default='artifacts/results/ccfa_fix/heldout_oracle.jsonl'); p.add_argument('--database-url',required=True); a=p.parse_args()
 cases=[BenchmarkRecord.model_validate(x) for x in json.loads(Path(a.cases).read_text())]
 results=execute_ground_truth(cases,a.database_url,project_root=Path(__file__).resolve().parents[1])
 Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(''.join(x.model_dump_json()+'\n' for x in results))
 unresolved=sum(x.ground_truth is None or x.ground_truth.status.value=='unresolved' for x in results)
 print({'cases':len(results),'unresolved':unresolved,'output':a.output})
 raise SystemExit(1 if unresolved else 0)
if __name__=='__main__': main()
