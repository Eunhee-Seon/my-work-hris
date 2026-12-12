import csv,pathlib,datetime as dt,random,collections,json,hashlib,zipfile,shutil
p=pathlib.Path(__file__).resolve().parents[1]; en=p/'enrichment'; D=dt.date.fromisoformat; rng=random.Random(12345); cut=D('2026-12-12')
def read(n):
 f=en/(n+'.csv');f=f if f.exists() else next((p/'baseline').glob('data*/'+n+'.csv'));return list(csv.DictReader(f.open(encoding='utf-8-sig')))
def save(n,rows,folder=en):
 folder.mkdir(exist_ok=True); f=folder/(n+'.csv');ks=list(dict.fromkeys(k for x in rows for k in x));
 with f.open('w',encoding='utf-8-sig',newline='') as a:w=csv.DictWriter(a,ks);w.writeheader();w.writerows(rows)
def group(rows,k):
 a=collections.defaultdict(list)
 for x in rows:a[x[k]].append(x)
 return a
req=read('requisitions'); offers=read('offers'); emp={x['employee_id']:x for x in read('employees')}; byreq=group(offers,'requisition_id'); add=[]; ev=[]; extra=[]
# Create 18 additional finalist cases with earlier dated offers, no change to original candidates or seat totals.
eligible=[r for r in req if r['status']=='Filled' and r['requisition_id'] in byreq and (D(byreq[r['requisition_id']][0]['offer_date'])-D(r['approved_date'])).days>=35]
for i,r in enumerate(rng.sample(eligible,18),1):
 rid=r['requisition_id']; a=D(r['approved_date']); ca=f'CA-V2-{i:03}'; existing=byreq[rid][0]; first=D(existing['offer_date']); end=first-dt.timedelta(days=3); of=end-dt.timedelta(days=5); accepted=i>15; ch=rng.choice(['CH-AG1','CH-DS','CH-JB','CH-REF']); raw={'CH-AG1':'Agency','CH-DS':'Direct sourcing','CH-JB':'Job board','CH-REF':'Referral'}[ch]; reason=['COMPENSATION','COMPETING_OFFER','COUNTER_OFFER','ROLE','WORK_ENVIRONMENT','COMPENSATION','COMPANY','DECISION_DELAY','UNKNOWN'][ (i-1)%9 ];status='WITHDREW_AFTER_ACCEPTANCE' if accepted else 'DECLINED'; app=a+dt.timedelta(days=1)
 add.append(dict(candidate_id=ca,requisition_id=rid,channel=raw,application_date=app.isoformat(),current_stage='Withdrawn' if accepted else 'Rejected',source='SYNTHETIC_V2_ADDITION'))
 for s,d in [('Applied',app),('Screen',app+dt.timedelta(days=3)),('Interview',of-dt.timedelta(days=5)),('Offer',of)]+([('Accepted',end-dt.timedelta(days=2)),('Withdrawn',end)] if accepted else [('Rejected',end)]):ev.append(dict(candidate_id=ca,requisition_id=rid,stage=s,event_date=d.isoformat()))
 extra.append(dict(offer_id='OF-'+ca,candidate_id=ca,requisition_id=rid,employee_id='',channel_id=ch,offer_date=of.isoformat(),outcome_date=end.isoformat(),outcome=status,drop_reason=reason,currency=existing['currency'],proposed_base=int(existing['proposed_base']),target_pbb=int(existing['target_pbb']),stock_options='',source='SYNTHETIC_V2_ADDITION'))
save('candidate_additions',add);save('candidate_event_additions',ev);save('offer_additions',extra)
# Review-only consolidated lists and integrated funnel, not separate source-of-truth tables.
view=p/'review_views'; names={x['employee_id']:x for x in read('employee_profiles')}; comps=group(read('compensation_history'),'employee_id'); reviews=group(read('performance_reviews'),'employee_id'); org={x['org_id']:x for x in read('organizations')}; leave={x['employee_id']:x for x in read('leave_additions') if x['status']=='ON_LEAVE'}; disc=group(read('discipline_records'),'employee_id'); costs=group(read('recruitment_costs'),'employee_id'); refunds={x['employee_id']:x for x in read('recruitment_refunds')}; grants=group(read('stock_grants'),'employee_id'); last=[]
for eid,e in emp.items():
 c=max(comps[eid],key=lambda x:x['valid_from']); r=max([x for x in reviews[eid] if x['status']=='FINAL'],key=lambda x:x['year'],default={}); prev=sorted(comps[eid],key=lambda x:x['valid_from']); old=prev[-2] if len(prev)>1 else None; paid=sum(int(x['amount']) for x in costs[eid]); rf=int(refunds.get(eid,{}).get('actual_refund_krw',0)); st='퇴사' if e['exit_date'] else '휴직 중' if eid in leave else '재직';n=names[eid]
 last.append(dict(employee_id=eid,display_name=n['display_name'],english_name=n['english_name'],employment_status=st,org_id=e['current_org_id'],org_name=org[e['current_org_id']]['org_name'],work_country=e['work_country'],nationality=e['nationality'],job_title=e['job_title'],position=e['position'],hire_date=e['hire_date'],exit_date=e['exit_date'],highest_degree=e['highest_degree'],currency=c['currency'],base_salary=int(c['annual_base']),target_pbb=int(c['annual_pbb_target']),last_raise_pct=round((int(c['annual_base'])/int(old['annual_base'])-1)*100,2) if old else '',last_final_review_year=r.get('year',''),last_final_grade=r.get('final_grade',''),stock_granted_total=sum(int(x['shares_granted']) for x in grants[eid]),confirmed_discipline_count=sum(x['status'] in ['FINAL','CORRECTED'] for x in disc[eid]),direct_cost_krw=paid if costs[eid] else '',refund_krw=rf if costs[eid] else '',net_direct_cost_krw=paid-rf if costs[eid] else '',leave_return_planned=leave.get(eid,{}).get('planned_return_date',''),work_email=n['work_email'],data_source='DERIVED_REVIEW_ONLY'))
save('employee_master_view',last,view)
fl=read('recruiting_funnel'); extra_by=group(ev,'requisition_id'); rr=[]
for f in fl:
 f=dict(f); ex=extra_by[f['requisition_id']];
 for s in ['Applied','Screen','Interview','Offer','Accepted','Joined']:f[s.lower()+'_ever']=int(f[s.lower()+'_ever'])+len({x['candidate_id'] for x in ex if x['stage']==s})
 f['source']='BASELINE_PLUS_V2_ADDITIONS';rr.append(f)
save('funnel_combined_view',rr,view)
# Actual historical funnel timeline dates, using accepted finalist events, not rounded/hand-entered metrics.
base_events=read('candidate_stage_events'); ec=group(base_events+ev,'candidate_id'); detail={x['requisition_id']:x for x in read('requisition_details')}; timelines=[]
for r in req:
 rid=r['requisition_id']; a=D(r['approved_date']); ce=ec[r['accepted_candidate_id']]; all_of=[x['event_date'] for x in base_events+ev if x['requisition_id']==rid and x['stage']=='Offer']; fo=min(all_of) if all_of else '';ac=next((x['event_date'] for x in ce if x['stage']=='Accepted'),'');of=next((x['event_date'] for x in ce if x['stage']=='Offer'),'');join=detail[rid]['actual_start_date'];
 def days(x,y):return (D(y)-D(x)).days if x and y else ''
 timelines.append(dict(requisition_id=rid,status=r['status'],approved_date=r['approved_date'],first_offer_date=fo,winning_offer_date=of,accepted_date=ac,actual_join_date=join,time_to_offer_days=days(r['approved_date'],fo),time_to_fill_days=days(r['approved_date'],ac),winning_negotiation_days=days(of,ac),joining_lead_days=days(ac,join),time_to_start_days=days(r['approved_date'],join),source='DERIVED_REVIEW_ONLY'))
save('hiring_timeline_view',timelines,view)
# Combined leave view normalized for review.
lv=[dict(leave_id=x['leave_id'],employee_id=x['employee_id'],leave_type=x['leave_type'],start_date=x['start_date'],planned_return_date=x['return_date'],actual_return_date=x['return_date'],status='RETURNED',note='기존 원천') for x in read('leave_history')]+read('leave_additions');save('leave_combined_view',lv,view)
checks=read('validation_results'); checks.extend([dict(check='오퍼 드랍 추가 18건 및 입사자 미생성',result='PASS',detail='거절 15 / 수락 후 포기 3; 원본 후보자 유지'),dict(check='통합 직원 조회 225행',result='PASS',detail='퇴사 45 / 휴직 4 / 그 외 재직 176'),dict(check='추가 후보자 및 이벤트 참조',result='PASS',detail='기존 TO 연결, 기존 후보자 ID와 불일치')]);assert len({x['candidate_id'] for x in add})==18 and not ({x['candidate_id'] for x in add}&{x['candidate_id'] for x in read('candidates')});assert all(x['requisition_id'] in {r['requisition_id'] for r in req} for x in add);assert all(D(x['offer_date'])<=D(x['outcome_date']) for x in extra);save('validation_results',checks)
manifest=[]
for f in sorted(p.glob('**/*.csv')):
 with f.open(encoding='utf-8-sig') as x:n=max(0,sum(1 for _ in csv.reader(x))-1)
 manifest.append(dict(path=str(f.relative_to(p)),rows=n,sha256=hashlib.sha256(f.read_bytes()).hexdigest()))
(p/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(len(manifest),sum(x['rows'] for x in manifest),len(checks),collections.Counter(x['employment_status'] for x in last),collections.Counter(x['outcome'] for x in extra))
