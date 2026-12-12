import csv, random, pathlib, datetime as dt, collections, json, hashlib, calendar, zipfile, shutil
from decimal import Decimal, ROUND_HALF_UP
P=pathlib.Path(__file__).resolve().parents[1]/'baseline'; OUT=pathlib.Path(__file__).resolve().parents[1]; OUT.mkdir(exist_ok=True); (OUT/'enrichment').mkdir(exist_ok=True); (OUT/'baseline').mkdir(exist_ok=True)
rng=random.Random(20261212); D=dt.date.fromisoformat; cut=D('2026-12-12'); day=dt.timedelta(days=1)
def read(n):
 f=next(P.glob('data*/'+n+'.csv'));return list(csv.DictReader(f.open(encoding='utf-8-sig')))
def save(n,rows):
 assert rows,n
 f=OUT/'enrichment'/f'{n}.csv'; keys=list(dict.fromkeys(k for r in rows for k in r));
 with f.open('w',encoding='utf-8-sig',newline='') as x:
  w=csv.DictWriter(x,keys);w.writeheader();w.writerows(rows)
 return rows
def group(rows,k):
 a=collections.defaultdict(list)
 for x in rows:a[x[k]].append(x)
 return a
def dateadd(d,n):return d+dt.timedelta(days=n)
def monthadd(d,n):
 y,m=divmod(d.year*12+d.month-1+n,12);return dt.date(y,m+1,min(d.day,calendar.monthrange(y,m+1)[1]))
def valid(e,d):return D(e['hire_date'])<=d and (not e['exit_date'] or d<D(e['exit_date']))
def fmt(d):return d.isoformat() if d else ''
def pick(x):return rng.choice(x)
def money(x):return int(Decimal(str(x)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
E=read('employees'); emp={x['employee_id']:x for x in E}; active=[x for x in E if valid(x,cut)]; A=group(read('assignments'),'employee_id'); O={x['org_id']:x for x in read('organizations')}; L=read('org_leadership'); leaderids={x['employee_id'] for x in L if not x['valid_to']}; ED=group(read('education'),'employee_id'); CA=group(read('career_history'),'employee_id'); C=group(read('compensation_history'),'employee_id'); R=read('performance_reviews'); revs=group(R,'employee_id'); reqs=read('requisitions'); cand=read('candidates'); cands={x['candidate_id']:x for x in cand}; events=group(read('candidate_stage_events'),'candidate_id'); reqc=group(cand,'requisition_id'); term=read('terminations'); restricted={x['employee_id']:x for x in read('restricted_personal')};
def org_at(eid,d):
 return next((x['org_id'] for x in A[eid] if x['assignment_type']=='PRIMARY' and D(x['valid_from'])<=d and (not x['valid_to'] or d<D(x['valid_to']))),'')
def leader(org,d,exclude=''):
 while org:
  a=next((x['employee_id'] for x in L if x['org_id']==org and x['employee_id']!=exclude and D(x['valid_from'])<=d and (not x['valid_to'] or d<D(x['valid_to'])) and valid(emp[x['employee_id']],d)),None)
  if a:return a
  if org in ['CEO','CTO','CFO'] and org!='CEO':
   a=next((e['employee_id'] for e in E if e['current_org_id']==org and e['employee_id']!=exclude and valid(e,d)),None)
   if a:return a
  org=O.get(org,{}).get('parent_org_id','')
 return ''
# plausible names; all contact details intentionally non-routable
surnames=[('김','Kim'),('이','Lee'),('박','Park'),('최','Choi'),('정','Jung'),('강','Kang'),('조','Cho'),('윤','Yoon'),('장','Jang'),('임','Lim'),('한','Han'),('오','Oh'),('서','Seo'),('신','Shin'),('권','Kwon'),('황','Hwang'),('안','Ahn'),('송','Song'),('류','Ryu'),('문','Moon')]
given=[('지훈','Jihoon'),('서연','Seoyeon'),('민재','Minjae'),('현우','Hyunwoo'),('유진','Yujin'),('도현','Dohyun'),('수현','Suhyun'),('서진','Seojin'),('지민','Jimin'),('준혁','Junhyuk'),('민서','Minseo'),('지우','Jiwoo'),('은서','Eunseo'),('하준','Hajun'),('예린','Yerin'),('성민','Seongmin'),('현서','Hyunseo'),('태윤','Taeyoon'),('지원','Jiwon'),('소연','Soyeon'),('재현','Jaehyun'),('수빈','Subin'),('다은','Daeun'),('준서','Junseo'),('유나','Yuna'),('시우','Siwoo'),('정우','Jungwoo'),('하린','Harin'),('예준','Yejun'),('민지','Minji'),('나윤','Nayoon'),('도윤','Doyoon'),('세진','Sejin'),('우진','Woojin'),('다현','Dahyun'),('채원','Chaewon')]
foreign={'US':(['Sarah','Daniel','Michael','Emily','Alex','Jordan','Taylor','Rachel','David','Morgan','Chris','Olivia','Nathan','Sophia','Eric','Maya','Lucas','Avery','Ethan','Grace'],['Miller','Wilson','Chen','Brown','Garcia','Patel','Davis','Reed','Nguyen','Smith','Brooks','Lee']), 'CA':(['Evan','Chloe','Noah','Amelia'],['Martin','Roy','Campbell','Wong']), 'IN':(['Arjun','Priya','Rohan','Ananya','Vikram','Neha','Kiran','Dev'],['Rao','Sharma','Mehta','Iyer','Singh','Nair']), 'DE':(['Lukas','Anna','Felix','Lena','Jonas','Mia'],['Weber','Fischer','Klein','Wagner','Schulz'])}
used=set(); profiles=[]; edplus=[]; caplus=[]
for e in E:
 eid=e['employee_id']; nat=e['nationality'];
 while True:
  if nat=='KR':
   a,b=pick(surnames),pick(given); name=a[0]+b[0]; en=b[1]+' '+a[1]
  else:
   a,b=foreign.get(nat,foreign['US']);name=en=pick(a)+' '+pick(b)
  if name not in used:used.add(name);break
 earliest=min([D(x['start_date']) for x in ED[eid]+CA[eid]]+[D(e['hire_date'])]); birth=dt.date(earliest.year-19,rng.randint(1,12),rng.randint(1,28));
 profiles.append(dict(employee_id=eid,display_name=name,english_name=en,birth_date=fmt(birth),work_email=f'{eid.lower()}@nexora.example.invalid',personal_email=f'{eid.lower()}@personal.example.invalid',mobile=f'TEST-MOBILE-{eid}',emergency_contact_name=f'가상 비상연락인 {eid}',emergency_contact_number=f'TEST-EMERGENCY-{eid}',data_source='SYNTHETIC_V2'))
 for i,x in enumerate(ED[eid],1):
  major=x['major']; school='Nexora Institute of Technology' if any(z in major.lower() for z in ['engineering','computer','electrical','science']) else 'Hanbit International University'; school+=f' (가상 {x["school_code"]})';
  edplus.append(dict(employee_id=eid,degree=x['degree'],school_code=x['school_code'],start_date=x['start_date'],end_date=x['end_date'],school_name=school,lab_name=x['lab_name'] or ('Applied Systems Lab (가상)' if x['degree'] in ['Master','PhD'] else ''),advisor_name=f'가상 지도교수 {eid}-{i}' if x['degree'] in ['Master','PhD'] else '',data_source='SYNTHETIC_V2'))
 for i,x in enumerate(CA[eid],1):
  caplus.append(dict(employee_id=eid,company_code=x['company_code'],start_date=x['start_date'],end_date=x['end_date'],company_name=f'{["Aster Circuits","Vertex Systems","Orion Devices","Cedar Analytics","Mirae Technologies"][i%5]} ({x["company_code"]}, 가상)',responsibility=f'{x["job_family"]} 관련 실무 및 협업 과제 수행',data_source='SYNTHETIC_V2'))
save('employee_profiles',profiles);save('education_details',edplus);save('career_details',caplus); names={x['employee_id']:x['display_name'] for x in profiles}
# Current and historical leave expansion, preserving all baseline leave rows
leaves0=read('leave_history'); blocked={x['employee_id'] for x in leaves0}|leaderids; eligible=[e for e in active if e['employee_id'] not in blocked and D(e['hire_date'])<D('2025-12-01')]; rng.shuffle(eligible); leaveplus=[]
for i,e in enumerate(eligible[:13]):
 if i<4: start=dateadd(cut,-(20+i*12)); planned=monthadd(start,3+i%2); end=''; status='ON_LEAVE'
 elif i<7:start=dateadd(cut,12+(i-4)*21);planned=monthadd(start,2);end='';status='SCHEDULED'
 else:start=dateadd(D('2025-02-03'),(i-7)*53);start=max(start,dateadd(D(e['hire_date']),30));planned=dateadd(start,21+i%3*14);end=fmt(planned);status='RETURNED'
 leaveplus.append(dict(leave_id=f'LV2-{i+1:03}',employee_id=e['employee_id'],leave_type=['PARENTAL','PERSONAL','MEDICAL'][i%3],start_date=fmt(start),planned_return_date=fmt(planned),actual_return_date=end,status=status,note='가상 검수 사례'))
save('leave_additions',leaveplus)
# full replacement proposal for attendance, separate from baseline, working days calendar-only
allleave=group([dict(employee_id=x['employee_id'],start_date=x['start_date'],end=x['return_date']) for x in leaves0]+[dict(employee_id=x['employee_id'],start_date=x['start_date'],end=x['actual_return_date'] or x['planned_return_date']) for x in leaveplus],'employee_id'); att=[]
for x in read('attendance_monthly'):
 eid=x['employee_id']; e=emp[eid]; start=D(x['month']+'-01'); stop=min(monthadd(start,1),cut+day,D(e['exit_date']) if e['exit_date'] else cut+day);start=max(start,D(e['hire_date'])); dates=[start+dt.timedelta(days=i) for i in range(max(0,(stop-start).days)) if (start+dt.timedelta(days=i)).weekday()<5]; nd=len(dates); ld=sum(any(D(l['start_date'])<=d<D(l['end']) for l in allleave[eid]) for d in dates); ot=min(int(x['overtime_hours']), max(0,(nd-ld)*2));att.append(dict(employee_id=eid,month=x['month'],scheduled_weekdays=nd,worked_days=nd-ld,leave_days=ld,overtime_hours=ot,source='SYNTHETIC_V2_CALENDAR_WEEKDAYS'))
save('attendance_reconciled',att)
# meaningful evaluation details, reviewers and goals; no fabricated finalization for in-review rows
GOALS={'HW':[('설계 검증 커버리지','%',95),('설계 일정 준수','%',100),('PPA 개선 목표 달성','%',100)],'SW':[('릴리스 일정 준수','%',100),('자동화 테스트 커버리지','%',90),('성능 최적화 목표 달성','%',100)],'DEP':[('고객 구축 일정 준수','%',95),('장애 대응 SLA 충족','%',95),('운영 문서 개선','건',4)],'AI':[('추론 성능 목표 달성','%',100),('모델 배포 안정성','%',99),('실험 재현성 개선','건',4)],'FIN':[('결산 일정 준수','%',100),('예산 오차 관리 목표','%',100),('내부통제 개선','건',3)],'HR':[('채용 계획 충원 목표','%',100),('인사데이터 정합성','%',99),('운영 프로세스 개선','건',3)],'SAL':[('매출 목표 달성','%',100),('신규 고객 확보','건',5),('파이프라인 목표 달성','%',100)],'MKT':[('유효 리드 목표 달성','%',100),('제품 메시지 및 콘텐츠','건',8),('캠페인 성과 목표 달성','%',100)],'STR':[('사업 검토 일정 준수','%',100),('전략 과제 수행','건',4),('시장 분석 및 제안','건',6)],'EXEC':[('사업 마일스톤 달성','%',100),('조직 운영 목표 달성','%',100),('전략 과제 추진','건',4)]}
review_details=[]; reviewers=[]; goals=[]; evidence=[]
for r in R:
 eid=r['employee_id']; e=emp[eid]; y=int(r['year']); a=max(D(e['hire_date']),dt.date(y,1,1)); b=min(cut,dt.date(y,12,31),D(e['exit_date'])-day if e['exit_date'] else cut); org=org_at(eid,b) if a<=b else ''; grp=O.get(org,{}).get('group_code','EXEC'); gg=GOALS.get(grp,GOALS['EXEC']); grade=r['final_grade']; rid=r['review_id']; rv=leader(org,b,eid) if org else ''
 review_details.append(dict(review_id=rid,employee_id=eid,period_start=fmt(a),period_end=fmt(b),org_id_at_review=org,reviewer_employee_id=rv,final_grade=grade,status=r['status'],strengths=f'{gg[0][0]} 관련 기여와 {gg[1][0]} 수행' if grade else '',development=f'{gg[2][0]}에 대한 진행 기록과 협업 결과를 보완' if grade else '',review_comment=('목표를 안정적으로 수행함. ' if grade in ['S','A'] else '목표별 실적과 개선 필요 사항을 검토함. ')+'가상 평가 의견' if grade else '',source='SYNTHETIC_V2'))
 if rv:reviewers.append(dict(review_id=rid,reviewer_employee_id=rv,role='PRIMARY_REVIEWER',participation_date=r['finalized_date'] or fmt(b)))
 for i,(name,unit,target) in enumerate(gg):
  factor={'S':1.12,'A':1.02,'B':.93,'C':.79,'D':.6}.get(grade,.88); actual=round(target*(factor+rng.uniform(-.07,.07)),1) if grade else ''; actual=round(actual) if unit=='건' and actual!='' else actual
  goals.append(dict(goal_id=f'V2-{rid}-G{i+1}',review_id=rid,goal_name=name,unit=unit,target=target,actual=actual,weight_pct=[40,35,25][i]))
 if grade and a<=b:
  evidence.append(dict(evidence_id=f'EV-{rid}',employee_id=eid,review_id=rid,evidence_type='WORK_ACHIEVEMENT',title=f'{y}년 {gg[0][0]} 업무성과',event_date=fmt(b),description=f'{gg[0][0]} 목표 {target if False else gg[0][2]}{gg[0][1]} 기준 검토 자료',reference_id='',document_ref=f'DEMO-DOC-{rid}',source='SYNTHETIC_V2'))
save('review_details',review_details);save('reviewers',reviewers);save('role_specific_goals',goals)
# Link existing R&D evidence only when dates within both employment and review period
for t,link,key,datekey,typ in [('patents','patent_inventors','patent_id','filed_date','PATENT'),('publications','publication_authors','publication_id','published_date','PUBLICATION')]:
 obj={x[key]:x for x in read(t)}
 for l in read(link):
  x=obj[l[key]]; d=D(x[datekey]); eid=l['employee_id']; r=next((r for r in revs[eid] if int(r['year'])==d.year),None)
  if r and valid(emp[eid],d) and d<=cut:evidence.append(dict(evidence_id=f'EV-{x[key]}-{eid}',employee_id=eid,review_id=r['review_id'],evidence_type=typ,title=x['title'],event_date=fmt(d),description='기존 가상 연구성과 참조',reference_id=x[key],document_ref=f'DEMO-DOC-{x[key]}',source='SYNTHETIC_V2'))
save('performance_evidence',evidence)
# Pay change reasons linked to prior finalized review only if chronologically possible; amounts preserved.
pay=[]
for eid,items in C.items():
 items.sort(key=lambda x:x['valid_from'])
 for old,new in zip(items,items[1:]):
  d=D(new['valid_from']); before=int(old['annual_base']);after=int(new['annual_base']); rv=next((r for r in revs[eid] if int(r['year'])==d.year-1 and r['status']=='FINAL' and r['finalized_date'] and D(r['finalized_date'])<d),None)
  reason='MERIT' if rv and rng.random()<.74 else pick(['GENERAL','MARKET','EQUITY','ROLE_CHANGE','OFF_CYCLE']);linked=rv if reason=='MERIT' else None
  pay.append(dict(comp_id=new['comp_id'],previous_comp_id=old['comp_id'],employee_id=eid,effective_date=fmt(d),currency=new['currency'],previous_base=before,new_base=after,increase_amount=after-before,increase_pct=round((after-before)/before*100,4) if before else '',change_type=reason,review_id=linked['review_id'] if linked else '',approval_status='APPROVED',note='가상 인상 사유 부여; 기존 연봉 금액 보존'))
save('comp_change_details',pay)
# Awards, disciplinary histories (restricted), additional training; select independent of demographics
awards=[]; discipline=[]; training=[]
for i,e in enumerate(rng.sample([e for e in E if (min(cut,D(e['exit_date'])-day if e['exit_date'] else cut)-D(e['hire_date'])).days>180],50)):
 eid=e['employee_id']; a=D(e['hire_date'])+dt.timedelta(days=90); b=min(cut,D(e['exit_date'])-day if e['exit_date'] else cut); d=dateadd(a,rng.randint(0,(b-a).days));awards.append(dict(award_id=f'AW2-{i+1:03}',employee_id=eid,award_date=fmt(d),award_type=pick(['PROJECT_CONTRIBUTION','PROCESS_IMPROVEMENT','TEAM_COLLABORATION','TECHNICAL_CONTRIBUTION']),reason='가상 프로젝트 또는 운영 개선 기여에 대한 포상',amount=0,currency='KRW' if e['work_country']=='KR' else 'USD',document_ref=f'DEMO-AWARD-{i+1:03}',status='FINAL'))
for i,e in enumerate(rng.sample([e for e in active if e['employee_id'] not in leaderids and D(e['hire_date'])<D('2026-05-01')],8)):
 d=max(D(e['hire_date'])+dt.timedelta(days=45),D('2025-09-01')); d=dateadd(d,i*12); status=['FINAL']*5+['REVOKED','UNDER_APPEAL','CORRECTED'];discipline.append(dict(discipline_id=f'DS2-{i+1:03}',employee_id=e['employee_id'],decision_date=fmt(d),effective_date=fmt(d),action_type=pick(['WRITTEN_WARNING','REPRIMAND']),reason='가상 내부 절차 준수 관련 조치 (실제 사건 아님)',policy_reference='DEMO-COC-01',status=status[i],appeal_result='CANCELLED' if i==5 else 'PENDING' if i==6 else 'CORRECTED' if i==7 else '',status_changed_date=fmt(dateadd(d,14)) if i>=5 else '',document_ref=f'DEMO-DISC-{i+1:03}',access_class='RESTRICTED_HR'))
for e in E:
 eid=e['employee_id'];a=D(e['hire_date']);b=min(cut,D(e['exit_date'])-day if e['exit_date'] else cut); n=min(3,max(0,(b-a).days//180));g=O[e['current_org_id']]['group_code'];
 for i in range(n):
  d=dateadd(a,90+i*180); training.append(dict(training_id=f'TR2-{eid}-{i+1}',employee_id=eid,course=pick(['직무 전문성 향상','정보보안 교육','협업 및 커뮤니케이션','면접관 교육' if eid in leaderids else '직무별 실무 교육']),completed_date=fmt(d),hours=pick([2,4,6,8]),status='COMPLETED',source='SYNTHETIC_V2'))
save('awards',awards);save('discipline_records',discipline);save('training_additions',training)
# Versioned organization name change only (preserves headcount and existing assignment IDs); actual org structure cases isolated
orgversions=[]
for oid,newname,eff in [('HWA','ASIC Architecture & IP','2024-04-01'),('SWD','Network Driver Engineering','2025-01-01'),('FPA','FP&A & Business Planning','2025-07-01'),('PMM','Product & Technical Marketing','2026-01-01'),('DSR','Infrastructure Reliability','2026-07-01')]:
 o=O[oid];orgversions.extend([dict(org_id=oid,org_name=o['org_name'],parent_org_id=o['parent_org_id'],valid_from=o['valid_from'],valid_to=eff,change_type='BASELINE_VERSION'),dict(org_id=oid,org_name=newname,parent_org_id=o['parent_org_id'],valid_from=eff,valid_to='',change_type='RENAME')])
save('org_version_proposals',orgversions)
# Exit interview details based on original official reasons; no new actual exits.
exits=[]
reasonmap={'Business needs':'BUSINESS','Relocation':'WORK_ENVIRONMENT','Career opportunity':'CAREER','Personal reasons':'PERSONAL','Role mismatch':'ROLE'}
for i,x in enumerate(term):
 eid=x['employee_id'];e=emp[eid];end=D(x['exit_date']); tenure=(end-D(e['hire_date'])).days; notice=max(D(e['hire_date']),dateadd(end,-min(30,tenure))); status='COMPLETED' if i<38 else ('DECLINED' if i<42 else 'NOT_CONDUCTED'); reason=reasonmap.get(x['exit_reason'],'UNKNOWN') if status=='COMPLETED' else 'UNKNOWN'; text={'BUSINESS':'사업 방향 및 역할의 지속 가능성을 검토했음.','WORK_ENVIRONMENT':'근무 위치 및 개인의 일정 조율이 어려웠다고 설명함.','CAREER':'다른 직무 경험과 성장 기회를 검토한다고 설명함.','PERSONAL':'개인 사유라고 답변함. 세부 내용은 수집하지 않음.','ROLE':'입사 당시 기대한 역할과 실제 업무의 차이를 언급함.','UNKNOWN':''}[reason]
 exits.append(dict(employee_id=eid,exit_effective_date=x['exit_date'],notice_date=fmt(notice),last_working_day=fmt(end-day),exit_type=x['exit_type'],official_reason=x['exit_reason'],interview_status=status,interview_date=fmt(max(notice,end-dt.timedelta(days=3))) if status=='COMPLETED' else '',interviewer_role='HR' if status=='COMPLETED' else '',primary_reason=reason,employee_statement=text,hr_note='가상 면담 기록; 사실과 해석 구분' if text else '',retention_attempt='YES' if status=='COMPLETED' and x['exit_type']=='Voluntary' and i%3==0 else 'NO' if status=='COMPLETED' else 'UNKNOWN',retention_result='DECLINED' if status=='COMPLETED' and x['exit_type']=='Voluntary' and i%3==0 else '',access_class='RESTRICTED_HR'))
save('exit_interviews',exits)
# Recruiting: retain req/candidate IDs, aggregate existing stage events, record actual historical durations. Two explicit channel overrides for rare guarantee examples.
channels=[dict(channel_id='CH-AG1',channel_type='Agency',channel_name='NEX Talent Partners (가상)'),dict(channel_id='CH-AG2',channel_type='Agency',channel_name='Apex Search (가상)'),dict(channel_id='CH-AG3',channel_type='Agency',channel_name='Silicon Executive Search (가상)'),dict(channel_id='CH-DS',channel_type='Direct sourcing',channel_name='Direct Sourcing Demo'),dict(channel_id='CH-JB',channel_type='Job board',channel_name='Career Link (가상)'),dict(channel_id='CH-REF',channel_type='Referral',channel_name='Employee Referral'),dict(channel_id='CH-UNI',channel_type='University',channel_name='University / Lab')];save('recruitment_channels',channels)
contracts=[]; bands=[]
for y in range(2022,2027):
 for k,rate,months,method in [('AG1',18,3,'REFUND'),('AG2',20,3,'REPLACEMENT'),('AG3',25,6,'REFUND'),('JB',0,1,'FIXED'),('DS',0,0,'SUBSCRIPTION')]:
  cid=f'VC-{k}-{y}'; contracts.append(dict(contract_id=cid,channel_id='CH-'+k,valid_from=f'{y}-01-01',valid_to=f'{y+1}-01-01',fee_type='PERCENT_BASE' if k.startswith('AG') else 'FIXED_PER_HIRE' if k=='JB' else 'ANNUAL_SUBSCRIPTION',fee_rate_pct=rate,fixed_fee_krw=900000 if k=='JB' else 12000000 if k=='DS' else '',guarantee_months=months,remedy=method,notice_days=14 if months else '',eligibility='VOLUNTARY_OR_CONTRACT_ELIGIBLE_REVIEW' if months else 'NONE',contract_document_ref=f'DEMO-CONTRACT-{cid}',currency='KRW'))
  if k=='AG1':
   for lo,hi,pct in [(0,1,100),(1,2,70),(2,3,50)]:bands.append(dict(contract_id=cid,from_month_inclusive=lo,to_month_exclusive=hi,refund_pct=pct))
  elif k=='AG3':bands.append(dict(contract_id=cid,from_month_inclusive=0,to_month_exclusive=6,refund_pct=50))
  elif k=='JB':bands.append(dict(contract_id=cid,from_month_inclusive=0,to_month_exclusive=1,refund_pct=100))
save('vendor_contracts',contracts);save('contract_refund_bands',bands); cont={x['contract_id']:x for x in contracts}; bandg=group(bands,'contract_id');reqdetail=[];funnel=[];participants=[];offers=[];costs=[];refunds=[];bottlenecks=[];overrides=[]
for r in reqs:
 rid=r['requisition_id']; approval=D(r['approved_date']); eid=r['filled_employee_id'];e=emp.get(eid); c=cands.get(r['accepted_candidate_id']); org=r['org_id']; hm=leader(org,approval); purpose='REPLACEMENT' if rng.random()<.27 else 'GROWTH';
 # replacement target only if known earlier exit from same group; otherwise unassigned, no fake link
 previous=[x for x in term if D(x['exit_date'])<=approval and O[x['last_org_id']]['group_code']==O[org]['group_code']]; replaced=previous[-1]['employee_id'] if purpose=='REPLACEMENT' and previous else ''; purpose='GROWTH' if purpose=='REPLACEMENT' and not replaced else purpose
 reqdetail.append(dict(requisition_id=rid,purpose=purpose,replaced_employee_id=replaced,hiring_manager_id=hm,requested_date=fmt(dateadd(approval,-rng.randint(2,9))),approved_date=r['approved_date'],recruiting_started_date=r['approved_date'],target_start_date=r['target_start_date'],filled_employee_id=eid,actual_start_date=e['hire_date'] if e else '',ats_reference=f'DEMO-ATS-{rid}',source='SYNTHETIC_V2'))
 cc=reqc[rid]; reached={s:sum(any(ev['stage']==s for ev in events[ca['candidate_id']]) for ca in cc) for s in ['Applied','Screen','Interview','Offer','Accepted','Joined']};funnel.append(dict(requisition_id=rid,**{s.lower()+'_ever':v for s,v in reached.items()},interview_1_vs_2='UNKNOWN_BASELINE_SINGLE_INTERVIEW',source='BASELINE_STAGE_EVENTS'))
 if hm:
  participants.append(dict(requisition_id=rid,employee_id=hm,role='HIRING_MANAGER',stage='ALL',participation_date=fmt(approval),record_basis='SYNTHETIC_PANEL_ASSIGNMENT'))
  pool=[p for p in E if p['employee_id']!=hm and valid(p,approval) and O.get(org_at(p['employee_id'],approval),{}).get('group_code')==O[org]['group_code']];
  if pool and reached['Interview']:
   for j,p in enumerate(rng.sample(pool,min(2,len(pool))),1):participants.append(dict(requisition_id=rid,employee_id=p['employee_id'],role='INTERVIEWER',stage=f'INTERVIEW_{j}',participation_date=fmt(approval),record_basis='SYNTHETIC_PANEL_ASSIGNMENT_NOT_ACTUAL_ATTENDANCE'))
 for ca in cc:
  es=events[ca['candidate_id']]; of=next((v['event_date'] for v in es if v['stage']=='Offer'),''); ac=next((v['event_date'] for v in es if v['stage']=='Accepted'),'');rej=next((v['event_date'] for v in es if v['stage']=='Rejected' and of and v['event_date']>=of),'');
  if not of:continue
  co=C[eid][0] if e and ca['candidate_id']==r['accepted_candidate_id'] else None
  ch=ca['channel'];channel=pick(['CH-AG1','CH-AG2','CH-AG3']) if ch=='Agency' else {'Direct sourcing':'CH-DS','Job board':'CH-JB','Referral':'CH-REF','University':'CH-UNI'}.get(ch,'')
  if eid in ['NX0008','NX0046'] and ca['candidate_id']==r['accepted_candidate_id']:
   channel='CH-AG1';overrides.append(dict(candidate_id=ca['candidate_id'],employee_id=eid,baseline_channel=ch,proposed_channel='Agency',reason='격리된 V2 데모에서 조기퇴사 환급 연계 검수; 원본 미수정'))
  currency=co['currency'] if co else ('KRW' if r['work_country']=='KR' else 'USD'); base=int(co['annual_base']) if co else (int(r['annual_base_budget_krw']) or 90000000)//(1400 if currency=='USD' else 1); pbb=int(co['annual_pbb_target']) if co else money(base*.18);outcome='ACCEPTED' if ac else 'DECLINED' if rej else 'PENDING';
  offers.append(dict(offer_id='OF-'+ca['candidate_id'],candidate_id=ca['candidate_id'],requisition_id=rid,employee_id=eid if co else '',channel_id=channel,offer_date=of,outcome_date=ac or rej,outcome=outcome,drop_reason=pick(['COMPENSATION','COMPETING_OFFER','COUNTER_OFFER','ROLE','UNKNOWN']) if rej else '',currency=currency,proposed_base=base,target_pbb=pbb,stock_options=next((int(g['shares_granted']) for g in grants.get(eid,[]) if g['grant_date']==e['hire_date']), '') if False else '',source='SYNTHETIC_V2'))
  if co:
   year=D(e['hire_date']).year; contract=cont.get(f'VC-{channel[3:]}-{year}'); cost=money(int(co['annual_base_krw'])*int(contract['fee_rate_pct'])/100) if contract and contract['fee_type']=='PERCENT_BASE' else int(contract['fixed_fee_krw']) if contract and contract['fee_type']=='FIXED_PER_HIRE' else 2000000 if channel=='CH-REF' else 0
   costid='COST-'+eid; costs.append(dict(cost_id=costid,employee_id=eid,requisition_id=rid,candidate_id=ca['candidate_id'],channel_id=channel,contract_id=contract['contract_id'] if contract else '',cost_type='DIRECT',currency='KRW',amount=cost,incurred_date=e['hire_date'],status='PAID' if cost else 'NO_DIRECT_FEE',source='SYNTHETIC_V2'))
   if contract and int(contract['guarantee_months']) and e['exit_date']:
    h=D(e['hire_date']); ex=D(e['exit_date']);deadline=monthadd(h,int(contract['guarantee_months'])); eligible=ex<deadline; pct=next((b['refund_pct'] for b in bandg[contract['contract_id']] if monthadd(h,b['from_month_inclusive'])<=ex<monthadd(h,b['to_month_exclusive'])),0); estimate=money(cost*pct/100); actual=estimate if eligible and eid=='NX0008' else 0
    refunds.append(dict(refund_id='RF-'+eid,employee_id=eid,cost_id=costid,contract_id=contract['contract_id'],hire_date=e['hire_date'],exit_effective_date=e['exit_date'],guarantee_end_exclusive=fmt(deadline),notice_deadline=fmt(dateadd(ex,int(contract['notice_days']))) if eligible else '',review_required='YES' if eligible else 'NO',remedy=contract['remedy'],estimated_refund_krw=estimate,actual_refund_krw=actual,status='REFUNDED' if actual else 'REVIEW_REQUIRED' if eligible else 'OUTSIDE_GUARANTEE',source='SYNTHETIC_V2'))
 if reached['Offer'] and (e or c) and rng.random()<.35:
  first=min(D(ev['event_date']) for ca in cc for ev in events[ca['candidate_id']] if ev['stage']=='Offer'); span=(first-approval).days
  if span>12:
   start=dateadd(approval,5); end=dateadd(start,min(12,span-5));bottlenecks.append(dict(bottleneck_id='BN-'+rid,requisition_id=rid,category=pick(['SOURCING','HM_REVIEW','INTERVIEW_SCHEDULING','DECISION_DELAY','REQUIREMENT_CHANGE']),start_date=fmt(start),end_date=fmt(end),owner_employee_id=hm,note='가상 병목 구간; 실제 채용 기록 아님'))
for y in range(2022,2027):costs.append(dict(cost_id=f'COST-SUB-{y}',employee_id='',requisition_id='',candidate_id='',channel_id='CH-DS',contract_id=f'VC-DS-{y}',cost_type='SHARED',currency='KRW',amount=12000000,incurred_date=f'{y}-01-01',status='PAID',source='SYNTHETIC_V2'))
save('requisition_details',reqdetail);save('recruiting_funnel',funnel);save('recruiting_participants',participants);save('offers',offers);save('recruitment_costs',costs);save('recruitment_refunds',refunds);save('recruiting_bottlenecks',bottlenecks);save('channel_override_proposals',overrides)
# independent hypothetical edge cases: no linkage to core IDs, no aggregation
cases=[]
for i,(start,exit,remedy,pct,actual,status) in enumerate([('2026-01-10','2026-01-25','REFUND',100,18000000,'REFUNDED'),('2026-01-10','2026-02-20','REFUND',70,12600000,'REFUNDED'),('2026-01-10','2026-03-25','REFUND',50,0,'REVIEW_REQUIRED'),('2026-01-10','2026-02-10','REPLACEMENT',0,0,'REPLACEMENT_PENDING'),('2026-01-10','2026-02-12','REFUND',70,0,'EXCLUDED_BY_CONTRACT'),('2026-01-10','2026-04-10','REFUND',0,0,'OUTSIDE_GUARANTEE')],1):cases.append(dict(fixture_id=f'FX-REF-{i}',hire_date=start,exit_date=exit,guarantee_end_exclusive='2026-04-10',fee_krw=18000000,remedy=remedy,nominal_rate_pct=pct,actual_refund_krw=actual,expected_status=status,aggregate_exclusion='YES'))
save('refund_test_fixtures',cases)
# baseline copies + manifest, verify core and enrichment
for f in P.glob('data*/*.csv'):
 target=OUT/'baseline'/f.parent.name/f.name;target.parent.mkdir(exist_ok=True);shutil.copy2(f,target) if f.resolve()!=target.resolve() else None
checks=[]
def check(label,ok,detail):checks.append(dict(check=label,result='PASS' if ok else 'FAIL',detail=str(detail)));assert ok,(label,detail)
check('기존 사번 225명 유지',len(emp)==225 and {x['employee_id'] for x in profiles}==set(emp),len(emp));check('재직 180 / 퇴사 45',len(active)==180 and len(term)==45,f'{len(active)} / {len(term)}');check('가상 이름 중복 없음',len(used)==225,len(used));check('재직 국가 KR144 US36',collections.Counter(e['work_country'] for e in active)=={'KR':144,'US':36},collections.Counter(e['work_country'] for e in active));check('채용 계획 41석',sum(r['plan_id']=='2027-Q1-41' for r in reqs)==41,'2027-Q1-41');check('현재 휴직 4명 / 예정 3명',sum(x['status']=='ON_LEAVE' for x in leaveplus)==4 and sum(x['status']=='SCHEDULED' for x in leaveplus)==3,'재직 HC 유지');check('휴직 날짜 및 재직 유효성',all(valid(emp[x['employee_id']],D(x['start_date'])) and x['planned_return_date']>x['start_date'] for x in leaveplus),'13 추가');check('근태 일수 수지',all(x['scheduled_weekdays']==x['worked_days']+x['leave_days'] for x in att),len(att));check('연봉 평가 연결 동일 사번 및 확정일',all(not x['review_id'] or any(r['review_id']==x['review_id'] and r['employee_id']==x['employee_id'] and r['finalized_date']<x['effective_date'] for r in R) for x in pay),len(pay));check('평가 목표 가중치 100%',all(sum(x['weight_pct'] for x in gg)==100 for gg in group(goals,'review_id').values()),len(goals));check('신규 징계/포상 발생일 재직 유효',all(valid(emp[x['employee_id']],D(x['decision_date'])) for x in discipline) and all(valid(emp[x['employee_id']],D(x['award_date'])) for x in awards),'8 / 50');check('퇴사면담 사번/날짜',all(x['exit_effective_date']==emp[x['employee_id']]['exit_date'] and (not x['interview_date'] or x['notice_date']<=x['interview_date']<x['exit_effective_date']) for x in exits),len(exits));check('비용/계약 참조 무결성',all(not x['contract_id'] or x['contract_id'] in cont for x in costs),len(costs));check('환급 실제액 <= 비용',all(0<=x['actual_refund_krw']<=next(c['amount'] for c in costs if c['cost_id']==x['cost_id']) for x in refunds),len(refunds));check('환급 사례 2건 보증 내',all(any(r['employee_id']==eid and r['review_required']=='YES' for r in refunds) for eid in ['NX0008','NX0046']),'채널 변경 제안 2건, 명시적');check('원천 보존',all(f.read_bytes()==(OUT/'baseline'/f.parent.name/f.name).read_bytes() for f in P.glob('data*/*.csv')),'42개 CSV byte-identical');save('validation_results',checks)
manifest=[]
for f in sorted(OUT.glob('**/*.csv')):
 with f.open(encoding='utf-8-sig') as x:n=max(0,sum(1 for _ in csv.reader(x))-1)
 manifest.append(dict(path=str(f.relative_to(OUT)),rows=n,sha256=hashlib.sha256(f.read_bytes()).hexdigest()))
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print('files',len(manifest),'rows',sum(x['rows'] for x in manifest),'enrichment',[(x['path'],x['rows']) for x in manifest if x['path'].startswith('enrichment')]); print('checks',len(checks));print('leave',[(x['employee_id'],x['status']) for x in leaveplus[:7]])
