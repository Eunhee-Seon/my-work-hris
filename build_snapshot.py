"""NEXORA synthetic HRIS: standard-library analytics starter. Run python build_snapshot.py."""
from pathlib import Path
import csv, json, sqlite3, collections, datetime as dt, calendar, statistics
ROOT=Path(__file__).resolve().parent
D=ROOT/"data"
OUT=ROOT/"output"; OUT.mkdir(exist_ok=True)
def load(name):
    with (D/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
E=load("employees"); A=load("assignments"); O=load("organizations"); C=load("compensation_history")
R=load("requisitions"); S=load("stock_grants"); V=load("planned_events"); ST=load("candidate_stage_events")
P=load("restricted_personal"); L=load("leave_history")
settings={r["key"]:r["value"] for r in load("assumptions")}
cut=settings["cutoff"]; horizon=settings["forecast_end"]
org={r["org_id"]:r for r in O}
def active(d):return {r["employee_id"] for r in E if r["hire_date"]<=d and (not r["exit_date"] or d<r["exit_date"])}
def valid(r,d):return r["valid_from"]<=d and (not r["valid_to"] or d<r["valid_to"])
def groups(d):
    ids=active(d); out=collections.Counter()
    for r in A:
        if r["employee_id"] in ids and r["assignment_type"]=="PRIMARY" and valid(r,d):
            out[org[r["org_id"]]["group_code"]]+=1
    return out
def snapshot(d):
    ids=active(d); cs=[r for r in C if r["employee_id"] in ids and valid(r,d)]
    return {"as_of":d,"headcount":len(ids),"groups":dict(groups(d)),
            "countries":dict(collections.Counter(r["work_country"] for r in E if r["employee_id"] in ids)),
            "annual_base_run_rate_krw":sum(int(r["annual_base_krw"]) for r in cs),
            "annual_pbb_target_krw":sum(int(r["annual_pbb_target_krw"]) for r in cs),
            "on_leave":len({r["employee_id"] for r in L if r["employee_id"] in ids and r["start_date"]<=d<r["return_date"]})}
def period(start,end):
    prior=(dt.date.fromisoformat(start)-dt.timedelta(days=1)).isoformat()
    opening=active(prior); closing=active(end)
    hires=sum(start<=r["hire_date"]<=end for r in E)
    exits=sum(bool(r["exit_date"]) and start<=r["exit_date"]<=end for r in E)
    denom=(len(opening)+len(closing))/2
    return {**snapshot(end),"start":start,"opening":len(opening),"hires":hires,"exits":exits,
            "turnover_pct":round(exits/denom*100,2) if denom else None}
monthly=[]
for y in range(2022,int(cut[:4])+1):
    for m in range(1,13):
        start=f"{y}-{m:02}-01"
        if start>cut:break
        end=min(cut,f"{y}-{m:02}-{calendar.monthrange(y,m)[1]:02}")
        monthly.append(period(start,end))
current=snapshot(cut)
last=monthly[-1]
prev=monthly[-2]
before=groups(prev["as_of"]); after=groups(cut)
contrib=[{"group":g,"previous":before[g],"current":after[g],"delta":after[g]-before[g]} for g in sorted(before.keys()|after.keys())]
plan=[r for r in R if r["plan_id"]=="2027-Q1-41" and r["approved_date"]<=cut]
counts=collections.Counter(r["status"] for r in plan)
events=[r for r in V if cut<r["effective_date"]<=horizon and r["certainty"]=="Confirmed" and r["status"]=="Scheduled"]
hires=sum(int(r["headcount_delta"]) for r in events if r["event_type"]=="Planned hire")
exits=-sum(int(r["headcount_delta"]) for r in events if r["event_type"]=="Planned exit")
probs={s:float(settings[s.lower()+"_probability"]) for s in ("Offer","Interview","Sourcing")}
eligible=[r for r in plan if r["status"] in probs and cut<r["target_start_date"]<=horizon]
expected=sum(probs[r["status"]] for r in eligible)
forecast={"horizon":horizon,"target_hires":len(plan),"target_headcount_if_all_hires_and_only_known_exits":current["headcount"]+len(plan)-exits,
          "confirmed_hires":hires,"confirmed_exits":exits,"confirmed_headcount":current["headcount"]+hires-exits,
          "expected_additional_hires":round(expected,2),"expected_headcount":round(current["headcount"]+hires-exits+expected,2),
          "full_plan_headcount":current["headcount"]+hires-exits+len(eligible),"probability_assumptions":probs,
          "limitation":"Scenario, not statistical prediction; no unexpected departures; probability not estimated from historical data."}
accepted_dates={r["candidate_id"]:r["event_date"] for r in ST if r["stage"]=="Accepted"}
times=[(dt.date.fromisoformat(accepted_dates[r["accepted_candidate_id"]])-dt.date.fromisoformat(r["approved_date"])).days for r in R if r["accepted_candidate_id"] in accepted_dates]
# Independent SQLite queries over raw CSV records, not JSON outputs.
db=sqlite3.connect(":memory:")
for name,rows in [("employees",E),("assignments",A),("compensation",C),("requisitions",R)]:
    keys=list(rows[0])
    db.execute("CREATE TABLE "+name+" ("+",".join('"'+k+'" TEXT' for k in keys)+")")
    db.executemany("INSERT INTO "+name+" VALUES ("+",".join("?" for _ in keys)+")",[[r[k] for k in keys] for r in rows])
sql_head="SELECT COUNT(DISTINCT employee_id) FROM employees WHERE hire_date<=? AND (exit_date='' OR exit_date>?)"
sql_hc=db.execute(sql_head,(cut,cut)).fetchone()[0]
sql_comp=db.execute("SELECT COALESCE(SUM(CAST(c.annual_base_krw AS INTEGER)),0) FROM compensation c JOIN employees e ON e.employee_id=c.employee_id WHERE e.hire_date<=? AND (e.exit_date='' OR e.exit_date>?) AND c.valid_from<=? AND (c.valid_to='' OR c.valid_to>?)",(cut,cut,cut,cut)).fetchone()[0]
sql_to=db.execute("SELECT COUNT(*) FROM requisitions WHERE plan_id='2027-Q1-41' AND approved_date<=?",(cut,)).fetchone()[0]
verify=[{"metric":k,"python":x,"sql":y,"pass":x==y} for k,x,y in [("headcount",current["headcount"],sql_hc),("annual_base_run_rate_krw",current["annual_base_run_rate_krw"],sql_comp),("approved_to",len(plan),sql_to)]]
for row in monthly:
    y=db.execute(sql_head,(row["as_of"],row["as_of"])).fetchone()[0]
    verify.append({"metric":"headcount:"+row["as_of"],"python":row["headcount"],"sql":y,"pass":row["headcount"]==y})
ids=active(cut)
primary=collections.Counter(r["employee_id"] for r in A if r["assignment_type"]=="PRIMARY" and valid(r,cut))
comp=collections.Counter(r["employee_id"] for r in C if valid(r,cut))
allids={r["employee_id"] for r in E}
quality=[
 ("unique_employee_id",len(E)-len(allids)),
 ("exit_not_before_hire",sum(bool(r["exit_date"]) and r["exit_date"]<r["hire_date"] for r in E)),
 ("primary_assignment_one_per_active",sum(primary[i]!=1 for i in ids)+sum(i not in ids for i in primary)),
 ("assignment_foreign_key",sum(r["org_id"] not in org or r["employee_id"] not in allids for r in A)),
 ("compensation_one_per_active",sum(comp[i]!=1 for i in ids)+sum(i not in ids for i in comp)),
 ("accepted_requires_candidate",sum(r["status"]=="Accepted" and not r["accepted_candidate_id"] for r in R)),
 ("visa_non_citizen",sum(r["nationality"]!=r["work_country"] and not next((p["visa_type"] for p in P if p["employee_id"]==r["employee_id"]),"") for r in E)),
 ("stock_vesting_bounds",sum(int(r["vested_shares_at_cutoff"])>int(r["shares_granted"]) or int(r["vested_shares_at_cutoff"])<0 for r in S)),
 ("monthly_headcount_reconciliation",sum(r["opening"]+r["hires"]-r["exits"]!=r["headcount"] for r in monthly)),
 ("group_headcount_reconciliation",sum(sum(r["groups"].values())!=r["headcount"] for r in monthly))]
result={"schema_version":"1.0","synthetic":True,"cutoff":cut,"summary":current,"monthly":monthly,"change":{"period":last,"previous":prev,"note":"Current December is partial. Avoid like-for-like rate comparison to full November."},"contribution":contrib,
        "recruitment":{"plan_id":"2027-Q1-41","approved":len(plan),"status_counts":dict(counts),"filled":counts["Filled"],"fill_rate_pct":counts["Filled"]/len(plan)*100 if plan else None,"median_approval_to_acceptance_days":statistics.median(times) if times else None},
        "forecast":forecast,"events":[{k:r[k] for k in ("event_type","effective_date","org_id","headcount_delta","certainty")} for r in events],
        "quality":[{"rule":k,"errors":n,"status":"PASS" if n==0 else "FAIL"} for k,n in quality],"definitions":load("metric_definitions"),
        "limits":["Synthetic records only","Current work country is treated as constant throughout employment","Current stock status is not used as historical stock ownership","Historical group leaders may be unassigned before the first modeled appointment","No causal experiment data; do not claim effects from channel comparisons","Aggregate snapshot is illustrative; real small-group salary/HR metrics need access controls and suppression"]}
(OUT/"snapshot.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
(OUT/"verify.json").write_text(json.dumps({"checked":len(verify),"mismatches":sum(not v["pass"] for v in verify),"items":verify},ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"headcount":current["headcount"],"recruitment":result["recruitment"],"forecast":forecast,"quality":result["quality"],"sql_checks":len(verify),"sql_mismatches":sum(not v["pass"] for v in verify)},ensure_ascii=False,indent=2))
