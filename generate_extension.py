"""Deterministic synthetic supplementary seed; Python stdlib only."""
import csv, random, calendar
from pathlib import Path
from datetime import date,timedelta
P=Path(__file__).resolve().parent; O=P/'data_extension'; O.mkdir(exist_ok=True); R=random.Random(20261212); cutoff=date(2026,12,12)
def read(n):
    with (P/'data'/f'{n}.csv').open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(n,fields,rows):
    with (O/f'{n}.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(fields.split(','));w.writerows(rows)
    print(n,len(rows))
E=read('employees'); A=read('assignments'); C=read('compensation_history'); G=read('stock_grants'); orgs=read('organizations'); orgmap={o['org_id']:o for o in orgs}; em={e['employee_id']:e for e in E}
def active(e,d):return e['hire_date']<=str(d) and (not e['exit_date'] or str(d)<e['exit_date'])
def org_at(e,d):return next((a['org_id'] for a in A if a['employee_id']==e['employee_id'] and a['assignment_type']=='PRIMARY' and a['valid_from']<=str(d) and (not a['valid_to'] or str(d)<a['valid_to'])),None)
def research(e,d):return orgmap.get(org_at(e,d),{}).get('group_code') in ('HW','SW','DEP','AI')
write('organization_history','org_version_id,org_id,org_name,parent_org_id,valid_from,valid_to',[(f'OV{i:03}',o['org_id'],o['org_name'],o['parent_org_id'],o['valid_from'],o['valid_to']) for i,o in enumerate(orgs,1)])
reviews=[]; goals=[]; bonus=[]
for year in range(2022,2027):
    end=min(date(year,12,31),cutoff)
    for e in E:
        if not active(e,end) or (end-date.fromisoformat(e['hire_date'])).days<90:continue
        eid=e['employee_id']; rid=f'RV-{year}-{eid}'; final=year<2026; grade=R.choices(['S','A','B','C','D'],[8,26,51,12,3])[0] if final else ''; score={'S':5,'A':4,'B':3,'C':2,'D':1}.get(grade,'')
        reviews.append((rid,eid,year,'FINAL' if final else 'IN_REVIEW',grade,score,score,str(end) if final else '','Synthetic annual review'))
        for j,goal in enumerate(['Delivery milestones','Quality improvement'],1):
            goals.append((f'{rid}-G{j}',rid,goal,'percent',100,R.randint(65,120) if final else '',50))
        paid=date(year+1,3,31)
        if final and paid<=cutoff:
            pay=next((c for c in C if c['employee_id']==eid and c['valid_from']<=str(end) and (not c['valid_to'] or str(end)<c['valid_to'])),None)
            if pay:
                amount=round(int(pay['annual_pbb_target'])*{'S':1.3,'A':1.1,'B':1,'C':.6,'D':0}[grade]); bonus.append((f'BP-{year}-{eid}',eid,rid,str(paid),pay['currency'],amount,'SYNTHETIC'))
write('performance_reviews','review_id,employee_id,year,status,final_grade,performance_score,competency_score,finalized_date,note',reviews)
write('performance_goals','goal_id,review_id,goal_name,unit,target,actual,weight_pct',goals)
write('bonus_payments','payment_id,employee_id,review_id,payment_date,currency,amount,status',bonus)
pat=[]; inv=[]; pubs=[]; authors=[]; projects=[]; members=[]
themes=['DPU packet processing','RDMA transport','Memory scheduling','Inference batching','Server rack telemetry','ASIC verification','Network offload','Thermal optimization']
for i in range(1,81):
    d=date(2022,7,1)+timedelta(days=R.randrange((cutoff-date(2022,7,1)).days+1)); pool=[e for e in E if active(e,d) and research(e,d)]
    if not pool:continue
    pid=f'PT{i:03}'; registered=d+timedelta(days=R.randint(300,800)); status='REGISTERED' if registered<=cutoff and R.random()<.7 else 'PENDING'; pat.append((pid,f'Synthetic {themes[i%len(themes)]} method {i:03}',R.choice(['KR','US']),f'DEMO-{pid}',str(d),str(registered) if status=='REGISTERED' else '',status)); inv.extend((pid,e['employee_id'],j) for j,e in enumerate(R.sample(pool,min(len(pool),R.randint(1,4))),1))
for i in range(1,46):
    d=date(2022,7,1)+timedelta(days=R.randrange((cutoff-date(2022,7,1)).days+1));pool=[e for e in E if active(e,d) and research(e,d)]
    if not pool:continue
    pid=f'PB{i:03}';pubs.append((pid,f'Synthetic study of {themes[i%len(themes)]} {i:03}','DEMO Research Forum',str(d),'Conference'));authors.extend((pid,e['employee_id'],j) for j,e in enumerate(R.sample(pool,min(len(pool),R.randint(1,4))),1))
for i,t in enumerate(themes,1):
    start=date(2022+(i-1)//2,7,1);pid=f'PJ{i:03}';projects.append((pid,t,start,'','ACTIVE'))
    for e in R.sample([e for e in E if active(e,cutoff) and research(e,cutoff)],12):
        joined=max(start,date.fromisoformat(e['hire_date']));members.append((pid,e['employee_id'],joined,'','Contributor'))
write('patents','patent_id,title,jurisdiction,synthetic_reference,filed_date,registered_date,status',pat)
write('patent_inventors','patent_id,employee_id,inventor_order',inv)
write('publications','publication_id,title,venue,published_date,type',pubs)
write('publication_authors','publication_id,employee_id,author_order',authors)
write('research_projects','project_id,name,start_date,end_date,status',projects)
write('project_members','project_id,employee_id,start_date,end_date,role',members)
skills=[]; training=[]; cert=[]; military=[]; attendance=[]
for e in E:
    eid=e['employee_id']; end=min(cutoff,date.fromisoformat(e['exit_date'])-timedelta(days=1)) if e['exit_date'] else cutoff; start=date.fromisoformat(e['hire_date']); group=orgmap[e['current_org_id']]['group_code']; choices={'HW':['RTL','ASIC','FPGA','SystemVerilog'],'SW':['Python','C++','RDMA','Linux'],'DEP':['Linux','Kubernetes','Networking'],'AI':['CUDA','PyTorch','Inference']}.get(group,['Communication','Project management','Data analysis'])
    for sk in R.sample(choices,min(3,len(choices))): skills.append((eid,sk,R.randint(1,5),'SYNTHETIC_SELF_REPORT'))
    if start+timedelta(days=14)<=end:training.append((f'TR-{eid}',eid,'Synthetic onboarding',start+timedelta(days=14),4,'COMPLETED'))
    if R.random()<.15 and start+timedelta(days=30)<=end:cert.append((f'CT-{eid}',eid,'DEMO professional certificate',start+timedelta(days=30),'','SYNTHETIC'))
    if e['work_country']=='KR' and e['nationality']=='KR' and e['highest_degree'] in ('Master','PhD') and active(e,cutoff) and research(e,cutoff) and len(military)<12:
        begin=max(start,date(2024,1,1));military.append((f'MS-{eid}',eid,begin,begin+timedelta(days=1095),'SYNTHETIC','Not a legal eligibility determination'))
    for year in (2025,2026):
        for month in range(1,13):
            first=date(year,month,1); last=date(year,month,calendar.monthrange(year,month)[1]);lo=max(first,start);hi=min(last,end)
            if hi<lo:continue
            weekdays=sum((lo+timedelta(days=j)).weekday()<5 for j in range((hi-lo).days+1));leave=min(weekdays,R.randint(0,2));attendance.append((eid,f'{year}-{month:02}',weekdays,weekdays-leave,leave,R.randint(0,15) if weekdays else 0,'SYNTHETIC_PARTIAL' if last>cutoff else 'SYNTHETIC'))
write('employee_skills','employee_id,skill,level,source',skills)
write('training_history','training_id,employee_id,course,completed_date,hours,status',training)
write('certifications','certification_id,employee_id,name,issued_date,expiry_date,status',cert)
write('military_service','service_id,employee_id,start_date,planned_end_date,status,note',military)
write('attendance_monthly','employee_id,month,scheduled_weekdays,worked_days,leave_days,overtime_hours,source',attendance)
for n,f in {'stock_transactions':'transaction_id,grant_id,transaction_date,type,shares,note','certificate_requests':'request_id,employee_id,type,purpose,language,period_start,period_end,status,requester,requested_at','certificate_issues':'issue_id,request_id,certificate_no,issued_at,issuer,payload_json,template_version,document_hash,status,replaces_issue_id,revoked_at,reason','hr_actions':'action_id,source_metric,source_version,owner,due_date,status,evidence','audit_logs':'audit_id,actor,action,entity,entity_id,before_json,after_json,recorded_at,correlation_id','import_batches':'batch_id,file_hash,status,actor,created_at,committed_at','import_rows':'batch_id,row_no,validation,preview,status','role_assignments':'user_id,role,scope'}.items():write(n,f,[])
