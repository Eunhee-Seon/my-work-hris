"""Check extension CSV referential integrity and selected date/state rules."""
from pathlib import Path
import csv,json
P=Path(__file__).resolve().parent
def load(name,folder='data_extension'):
    with (P/folder/f'{name}.csv').open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
E={r['employee_id']:r for r in load('employees','data')}; O={r['org_id'] for r in load('organizations','data')}; R={r['review_id']:r for r in load('performance_reviews')}; PT={r['patent_id']:r for r in load('patents')}; PB={r['publication_id']:r for r in load('publications')}; PJ={r['project_id']:r for r in load('research_projects')}
checks=[]
def check(name,ok):checks.append({'rule':name,'pass':bool(ok)})
def active(eid,d):
    e=E[eid];return e['hire_date']<=d and (not e['exit_date'] or d<e['exit_date'])
for n,keys in {'organization_history':['org_version_id'],'performance_reviews':['review_id'],'performance_goals':['goal_id'],'bonus_payments':['payment_id'],'patents':['patent_id'],'patent_inventors':['patent_id','employee_id'],'publications':['publication_id'],'publication_authors':['publication_id','employee_id'],'research_projects':['project_id'],'project_members':['project_id','employee_id','start_date'],'employee_skills':['employee_id','skill'],'training_history':['training_id'],'certifications':['certification_id'],'military_service':['service_id'],'attendance_monthly':['employee_id','month']}.items():
    rows=load(n); ids=[tuple(r[k] for k in keys) for r in rows];check(n+' unique key',len(ids)==len(set(ids)));check(n+' employee FK',all(r.get('employee_id',next(iter(E))) in E for r in rows))
check('organization history FK',all(r['org_id'] in O and (not r['parent_org_id'] or r['parent_org_id'] in O) for r in load('organization_history')))
check('goals review FK',all(r['review_id'] in R for r in load('performance_goals')))
check('bonus employee matches finalized review',all(r['review_id'] in R and R[r['review_id']]['employee_id']==r['employee_id'] and R[r['review_id']]['status']=='FINAL' and r['payment_date']<= '2026-12-12' for r in load('bonus_payments')))
check('inventor FK and employment dates',all(r['patent_id'] in PT and active(r['employee_id'],PT[r['patent_id']]['filed_date']) for r in load('patent_inventors')))
check('author FK and employment dates',all(r['publication_id'] in PB and active(r['employee_id'],PB[r['publication_id']]['published_date']) for r in load('publication_authors')))
check('project FK and employment dates',all(r['project_id'] in PJ and active(r['employee_id'],r['start_date']) and r['start_date']>=PJ[r['project_id']]['start_date'] for r in load('project_members')))
check('registered patent dates',all((r['status']=='REGISTERED' and r['filed_date']<=r['registered_date']<='2026-12-12') or (r['status']=='PENDING' and not r['registered_date']) for r in PT.values()))
check('final grade only after finalized',all((r['status']=='FINAL')==bool(r['final_grade']) for r in R.values()))
check('attendance day reconciliation',all(int(r['worked_days'])+int(r['leave_days'])==int(r['scheduled_weekdays']) for r in load('attendance_monthly')))
result={'scope':'extension seed basic integrity only; not full operational or SQL tests','passed':sum(x['pass'] for x in checks),'total':len(checks),'checks':checks}
(P/'output'/'verify_extension.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(result['passed'],'/',result['total']);assert all(x['pass'] for x in checks),[x for x in checks if not x['pass']]
