App.page({title: 'Executive Summary', unit: '명 / KRW', source: 'snapshot_runs (게시본) + DB', render: async (el, {me, meta}) => {
  const ws = await App.api('/api/workspace');
  let a = null;
  let html = '';
  if (me.actions.includes('analytics')) {
    a = await App.api('/api/analytics/latest');
    const p = a.payload, o = p.overview, f = p.forecast, r = p.recruiting;
    html += `<div class="kpis">
      <div class="kpi"><b>${App.fmt(o.headcount)}</b><span>재직 HC (사번 distinct)</span></div>
      <div class="kpi"><b>${Object.entries(o.countries).map(([k, v]) => App.esc(k + ' ' + v)).join(' / ')}</b><span>근무국가</span></div>
      <div class="kpi"><b>${App.fmt(o.on_leave)}</b><span>휴직 중 (HC 포함)</span></div>
      <div class="kpi"><b>${App.fmt(o.terminated_total)}</b><span>누적 퇴사</span></div>
      <div class="kpi"><b>${App.fmt(r.approved)}</b><span>승인 TO (${App.esc(r.plan_id)})</span></div>
      <div class="kpi"><b>${App.fmt(f.confirmed_headcount)} → ${App.fmt(f.expected_headcount, 1)}</b><span>${App.esc(f.horizon)} 확정 → 기대값(가정)</span></div>
      <div class="kpi"><b>${App.fmt(o.stock_holders)}</b><span>옵션 보유 재직자</span></div></div>
      <div class="panel"><h2>월말 재직 인원 추이</h2><div class="sub">* 부분 월(${App.esc(p.as_of)}) — 완결 월과 직접 비교하지 않음 · 스냅샷 ${App.esc(a.run_id)} · 독립 검증 ${p.verification.checked}건 불일치 ${p.verification.mismatches}</div><div id="hc" class="chart"></div></div>`;
  }
  const pend = ws.pending;
  html += `<div class="grid2"><div class="panel"><h2>Action Center</h2>
    ${pend.hr_change_requests !== undefined ? `<div>인사 변경 승인 대기 <b>${pend.hr_change_requests}</b>건 · <a href="corehr.html">처리</a></div>` : ''}
    ${pend.certificate_requests !== undefined ? `<div>증명서 검토 대기 <b>${pend.certificate_requests}</b>건 · <a href="certificates.html">처리</a></div>` : ''}
    ${pend.quality_open_items ? '<h2 style="margin-top:12px">검증 미해결 항목</h2>' + App.table([{key: 'rule_id', label: '규칙'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'error_count', label: '건수', num: 1}, {key: 'description', label: '설명'}], pend.quality_open_items) : ''}
    ${pend.visa_expiring_90d ? '<h2 style="margin-top:12px">비자 90일 내 만료 (제한 정보)</h2>' + App.table([{key: 'employee_id', label: '사번', render: r => `<a href="employee.html?id=${App.esc(r.employee_id)}">${App.esc(r.employee_id)}</a>`}, {key: 'visa_type', label: '비자'}, {key: 'visa_expiry', label: '만료일'}], pend.visa_expiring_90d) : ''}
    <h2 style="margin-top:12px">대응 과제</h2>${App.table([{key: 'title', label: '과제'}, {key: 'source_metric', label: '근거 지표'}, {key: 'owner_user_id', label: '담당'}, {key: 'due_date', label: '기한'}, {key: 'status', label: '상태'}], ws.actions, {empty: '등록된 과제 없음'})}
    ${me.actions.includes('analytics') ? `<form class="inline" id="act" style="margin-top:8px"><label>과제<input name="title" required size="28"></label><label>근거 지표<input name="source_metric" placeholder="예: TURNOVER"></label><label>기한<input type="date" name="due_date" required></label><button>등록</button></form>` : ''}
    </div><div class="panel"><h2>HR Calendar — 예정 이벤트</h2><div class="sub">확정 예정 입·퇴사. 입사·퇴사 처리되면 Completed로 바뀌어 전망에서 중복 집계되지 않음</div>
    ${App.table([{key: 'effective_date', label: '효력일'}, {key: 'event_type', label: '유형'}, {key: 'org_id', label: '조직'}, {key: 'requisition_id', label: 'TO'}, {key: 'employee_id', label: '사번'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], ws.upcoming_events)}</div></div>
    <div class="panel"><h2>적용 중인 정책 결정</h2>${App.table([{key: 'key', label: '키'}, {key: 'value', label: '값'}, {key: 'description', label: '설명'}], meta.decisions)}</div>`;
  el.innerHTML = html;
  if (a) {
    const p = a.payload;
    App.chart(document.getElementById('hc'), {xAxis: {type: 'category', data: p.trends.map(t => t.start.slice(0, 7) + (t.partial ? '*' : ''))}, yAxis: {type: 'value', name: '명'},
      series: [{type: 'line', name: 'HC', data: p.trends.map(t => t.headcount), showSymbol: false}]});
  }
  const act = document.getElementById('act');
  if (act) act.onsubmit = async e => { e.preventDefault(); try { await App.api('/api/actions', {method: 'POST', body: {...App.form(act), source_version: a && a.run_id}}); location.reload(); } catch (x) { alert(x.message); } };
}});
