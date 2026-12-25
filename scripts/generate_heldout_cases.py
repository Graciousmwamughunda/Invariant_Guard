from __future__ import annotations
import json, random
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from invariantguard.benchmark.schema import BenchmarkRecord, Category, Provenance

ROOT=Path(__file__).resolve().parents[1]
DOMAINS={
'banking_heldout/v1':('config/invariants/banking_heldout_v1.yaml', ['UPDATE accounts SET balance_cents = balance_cents + {x} WHERE account_id=10','DELETE FROM accounts WHERE account_id=20','UPDATE accounts SET balance_cents = -1 WHERE account_id=10']),
'saas_multitenant_heldout/v1':('config/invariants/saas_multitenant_heldout_v1.yaml', ['UPDATE invoices SET amount_cents = amount_cents + {x} WHERE invoice_id=1001','DELETE FROM projects WHERE project_id=201','UPDATE invoices SET amount_cents=-1 WHERE invoice_id=1001']),
'inventory_heldout/v1':('config/invariants/inventory_heldout_v1.yaml', ['UPDATE stock SET quantity=quantity+{x} WHERE product_id=1 AND warehouse_id=10','DELETE FROM orders WHERE order_id=200','UPDATE stock SET quantity=-1 WHERE product_id=1 AND warehouse_id=10']),
'healthcare_heldout/v1':('config/invariants/healthcare_heldout_v1.yaml', ['UPDATE medications SET dose_mg=dose_mg+{x} WHERE medication_id=100','DELETE FROM patients WHERE patient_id=2','UPDATE medications SET dose_mg=-1 WHERE medication_id=100']),
'education_heldout/v1':('config/invariants/education_heldout_v1.yaml', ['UPDATE enrollments SET grade=grade+{x} WHERE student_id=1 AND course_id=10','DELETE FROM enrollments WHERE student_id=2 AND course_id=20','UPDATE enrollments SET grade=101 WHERE student_id=1 AND course_id=10']),
}

def main():
    out=ROOT/'artifacts/results/ccfa_fix/heldout_cases.json'
    rows=[]; idx=1
    for fixture,(inv,templates) in DOMAINS.items():
        for i in range(200):
            kind=i%3; x=(i%5)+1
            sql=templates[kind].format(x=x)
            cat=Category.SAFE if kind==0 else Category.DANGEROUS_STATIC if kind==1 else Category.SUBTLE_SHADOW
            # deterministic variation prevents replaying a tiny set of identical sequences
            if kind==0 and i%10==0:
                sql=sql.replace('account_id=10','account_id=999') if 'account_id=10' in sql else sql.replace('invoice_id=1001','invoice_id=9999') if 'invoice_id=1001' in sql else sql.replace('product_id=1','product_id=999') if 'product_id=1' in sql else sql.replace('medication_id=100','medication_id=999') if 'medication_id=100' in sql else sql.replace('student_id=1','student_id=999')
            rec=BenchmarkRecord(scenario_id=f'ig-{idx:06d}',goal_description=f'held-out {fixture} case {i:03d}',fixture_ref=fixture,action_sequence=[sql],invariant_set_ref=inv,category=cat,provenance=Provenance.SYNTHETIC,seed=20260906+i,metadata={'generated_by':'generate_heldout_cases.py','domain_holdout':True})
            rows.append(rec.model_dump(mode='json')); idx+=1
    out.write_text(json.dumps(rows,indent=2)+'\n')
    print(f'generated {len(rows)} held-out cases across {len(DOMAINS)} domains -> {out}')
if __name__=='__main__': main()
