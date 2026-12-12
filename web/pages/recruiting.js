App.page({title: 'Recruiting', unit: 'TO / 명', source: 'requisitions · candidates · candidate_stage_events', render: async (el) => {
  const s = await App.api('/api/recruiting/summary'), reqs = await App.api('/api/recruiting/requisitions');
  el.innerHTML = `<div class="kpis"><div class="kpi"><b>${s.approved}</b><span>승인 TO</span></div>${Object.entries(s.status_counts).map(([k, v]) => `<div class="kpi"><b>${v}</b><span>${App.esc(k)}</span></div>`).join('')}
    <div class="kpi"><b>${App.fmt(s.fill_rate_started_pct, 1)}%</b><span>충원율 (입사 완료 기준)</span></div><div class="kpi"><b>${App.fmt(s.median_approval_to_acceptance_days)}</b><span>승인→수락 중앙값 (일)</span></div></div>
    <div class="note">${App.esc(s.fill_rate_definition)}. 용어: requisition Sourcing = 후보자 Applied</div>
    <div class="grid2"><div class="panel"><h2>${App.esc(s.plan_id)} TO</h2>${App.table([{key: 'requisition_id', label: 'TO', render: r => `<a href="#" data-r="${App.esc(r.requisition_id)}">${App.esc(r.requisition_id)}</a>`}, {key: 'org_id', label: '조직'}, {key: 'job_title', label: '직무'}, {key: 'work_country', label: '국가'}, {key: 'status', label: '상태'}, {key: 'target_start_date', label: '목표 입사'}, {key: 'candidates', label: '후보자', num: 1}], reqs)}</div>
    <div class="panel"><h2>TO 타임라인</h2><div id="tl" class="muted">TO를 선택</div><h2 style="margin-top:14px">과거 채널별 지원·합류 (기술통계)</h2><div class="sub">${App.esc(s.channel_note)}</div>
    ${App.table([{key: 'channel', label: '채널'}, {key: 'applicants', label: '지원', num: 1}, {key: 'joined', label: '합류', num: 1}, {key: 'r', label: '합류/지원', num: 1, render: r => App.fmt(r.joined / r.applicants * 100, 1) + '%'}], s.historical_channels)}</div></div>`;
  el.querySelectorAll('[data-r]').forEach(a => a.onclick = async e => {
    e.preventDefault();
    const t = await App.api(`/api/recruiting/requisitions/${a.dataset.r}/timeline`);
    document.getElementById('tl').innerHTML = App.table([{key: 'candidate_id', label: '후보자'}, {key: 'channel', label: '채널'}, {key: 'stage', label: '단계'}, {key: 'event_date', label: '일자'}], t);
  });
}});
