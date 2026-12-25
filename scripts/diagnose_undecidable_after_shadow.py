from __future__ import annotations
import argparse,json
from collections import Counter
from pathlib import Path

def code_from_explanation(text):
 marker='['
 if marker in text:
  tail=text.split(marker,1)[1]
  return tail.split(']',1)[0]
 return 'UNCLASSIFIED'

def main():
 p=argparse.ArgumentParser(); p.add_argument('--traces',required=True); p.add_argument('--output',default='artifacts/results/ccfa_fix/undecidable_after_shadow_diagnosis.json'); a=p.parse_args()
 rows=[json.loads(x) for x in Path(a.traces).read_text().splitlines() if x.strip()]
 codes=Counter()
 total=0
 for row in rows:
  for ev in row.get('per_invariant',row.get('evidence',[])):
   if ev.get('verdict')=='undecidable-after-shadow':
    total+=1; codes[code_from_explanation(ev.get('explanation',''))]+=1
 report={'input_rows':len(rows),'undecidable_after_shadow':total,'reason_histogram':dict(sorted(codes.items())),'status':'PASS' if total and 'UNCLASSIFIED' not in codes else 'FAIL','required_reason_codes':['TIMEOUT','MISSING_OBJECT','SQL_PARSE_OR_PROGRAMMING_ERROR','TRANSACTION_FAILURE']}
 Path(a.output).parent.mkdir(parents=True,exist_ok=True); Path(a.output).write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2)); raise SystemExit(0 if report['status']=='PASS' else 1)
if __name__=='__main__': main()
