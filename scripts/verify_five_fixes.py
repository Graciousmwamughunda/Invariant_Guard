"""Repository-level gate for the five blocker fixes.
It checks that each fix has executable implementation/protocol artifacts.
It never manufactures empirical results: DB/model experiments are marked pending
until their runners produce result files.
"""
from pathlib import Path
import json, yaml
ROOT=Path(__file__).resolve().parents[1]

def main():
 theorem=(ROOT/'docs/CCFA_SOUNDNESS_THEOREM.md').read_text()
 protocol=yaml.safe_load((ROOT/'config/experiments/heldout_domains.yaml').read_text())['protocol']
 cases=ROOT/'artifacts/results/ccfa_fix/heldout_cases.json'
 checks={
  'static_path': (ROOT/'src/invariantguard/experiments/system_baseline.py').exists(),
  'soundness_theorem': all(x.lower() in theorem.lower() for x in ['r1','r2','r3','r4','r5','r6','r7','r8','structural-induction','fail-closed']),
  'heldout_protocol': len(protocol['heldout_domains'])>=5 and protocol['minimum_cases_per_domain']>=200 and protocol['minimum_seeds']>=5 and protocol['freeze_before_heldout'] is True,
  'heldout_cases_generated': cases.exists() and len(json.loads(cases.read_text()))>=1000,
  'independent_oracle': (ROOT/'src/invariantguard/benchmark/ground_truth.py').exists() and 'IRCompiler' not in (ROOT/'src/invariantguard/benchmark/ground_truth.py').read_text(),
  'agent_runner': (ROOT/'scripts/run_frontier_agent_study.py').exists(),
  'shadow_reason_codes': 'TIMEOUT' in (ROOT/'src/invariantguard/verifier/shadow_executor/executor.py').read_text() and 'MISSING_OBJECT' in (ROOT/'src/invariantguard/verifier/shadow_executor/executor.py').read_text(),
  'atomic_commit_gate': (ROOT/'src/invariantguard/enforcement/transactional.py').exists(),
 }
 empirical={
  'soundness_db_run': (ROOT/'artifacts/results/ccfa_fix/soundness_db_report.json').exists(),
  'heldout_oracle_run': (ROOT/'artifacts/results/ccfa_fix/heldout_oracle.jsonl').exists(),
  'agent_run': (ROOT/'artifacts/results/ccfa_fix/agent_study_results.jsonl').exists(),
  'shadow_diagnosis_run': (ROOT/'artifacts/results/ccfa_fix/undecidable_after_shadow_diagnosis.json').exists(),
 }
 report={'implementation_checks':checks,'empirical_artifacts':empirical,'implementation_status':'PASS' if all(checks.values()) else 'FAIL','empirical_status':'COMPLETE' if all(empirical.values()) else 'PENDING_EXTERNAL_EXECUTION'}
 out=ROOT/'artifacts/results/ccfa_fix/five_fix_gate.json'; out.write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report,indent=2)); return 0 if report['implementation_status']=='PASS' else 1
if __name__=='__main__': raise SystemExit(main())
