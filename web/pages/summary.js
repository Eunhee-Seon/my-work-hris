App.page({title: 'People Analytics 요약', crumb: [['summary.html', 'People Analytics']], desc: '게시된 분석 스냅샷 기준 (검증 통과본). 인사 데이터 변경은 스냅샷 재생성 후 반영',
  actions: me => `<a class="btn" href="analytics.html">상세 분석</a>`, render: async (el, {me, meta}) => {
  const ws = await App.api('/api/workspace');
  let a = null;
  let html = '';
  if (me.actions.includes('analytics')) {
    a = await App.api('/api/analytics/latest').catch(e => { html += `<div class="note">게시된 분석 스냅샷이 없습니다 (${App.esc(e.message)}). 아래 인력 구성은 DB에서 바로 집계합니다.</div>`; return null; });
  }
  if (a) {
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
  if (me.actions.includes('analytics')) {
    html += `<div class="panel" id="wf"><div class="sect"><h3>인력 구성</h3><form class="filters" id="wff" style="margin:0"><label>조직(하위 포함)<select name="org_id"><option value="">전체</option></select></label>
        <label>기준일<input type="date" name="as_of" value="${App.esc(App.qs.get('as_of') || meta.business_date)}"></label><button class="primary">조회</button></form></div><div id="wfb"><div class="empty">불러오는 중…</div></div></div>`;
  }
  const pend = ws.pending;
  html += `<div class="grid2"><div class="panel"><h2>대응 과제 · 확인 필요</h2>
    ${pend.hr_change_requests !== undefined ? `<div>인사 변경 승인 대기 <b>${pend.hr_change_requests}</b>건 · <a href="corehr.html">처리</a></div>` : ''}
    ${pend.certificate_requests !== undefined ? `<div>증명서 검토 대기 <b>${pend.certificate_requests}</b>건 · <a href="certificates.html">처리</a></div>` : ''}
    ${pend.quality_open_items ? '<h2 style="margin-top:12px">검증 미해결 항목</h2>' + App.table([{key: 'rule_id', label: '규칙'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'error_count', label: '건수', num: 1}, {key: 'description', label: '설명'}], pend.quality_open_items) : ''}
    ${pend.visa_expiring_90d ? '<h2 style="margin-top:12px">비자 90일 내 만료 (제한 정보)</h2>' + App.table([{key: 'employee_id', label: '사번', render: r => `<a href="employee.html?id=${App.esc(r.employee_id)}">${App.esc(r.employee_id)}</a>`}, {key: 'visa_type', label: '비자'}, {key: 'visa_expiry', label: '만료일'}], pend.visa_expiring_90d) : ''}
    <h2 style="margin-top:12px">대응 과제</h2>${App.table([{key: 'title', label: '과제'}, {key: 'source_metric', label: '근거 지표'}, {key: 'owner_user_id', label: '담당'}, {key: 'due_date', label: '기한'}, {key: 'status', label: '상태'}], ws.actions, {empty: '등록된 과제 없음'})}
    ${me.actions.includes('analytics') ? `<form class="inline" id="act" style="margin-top:8px"><label>과제<input name="title" required size="28"></label><label>근거 지표<input name="source_metric" placeholder="예: TURNOVER"></label><label>기한<input type="date" name="due_date" required></label><button>등록</button></form>` : ''}
    </div><div class="panel"><h2>예정 입·퇴사</h2><div class="sub">확정 예정 입·퇴사. 입사·퇴사 처리되면 Completed로 바뀌어 전망에서 중복 집계되지 않음</div>
    ${App.table([{key: 'effective_date', label: '효력일'}, {key: 'event_type', label: '유형'}, {key: 'org_id', label: '조직'}, {key: 'requisition_id', label: 'TO'}, {key: 'employee_id', label: '사번'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], ws.upcoming_events)}</div></div>
    <div class="panel"><h2>적용 중인 정책 결정</h2>${App.table([{key: 'description', label: '내용'}, {key: 'value', label: '값'}], meta.decisions)}${App.dev(meta.decisions.map(d => d.key).join(', '), '설정 키')}</div>`;
  el.innerHTML = html;
  if (a) {
    const p = a.payload;
    App.chart(document.getElementById('hc'), {xAxis: {type: 'category', data: p.trends.map(t => t.start.slice(0, 7) + (t.partial ? '*' : ''))}, yAxis: {type: 'value', name: '명'},
      series: [{type: 'line', name: 'HC', data: p.trends.map(t => t.headcount), showSymbol: false}]});
  }
  // 인력 구성: live DB aggregates (사번 distinct, 휴직 포함), filtered by org subtree; no fields inferred (없으면 미확인)
  const wff = document.getElementById('wff');
  if (wff) {
    const E = App.esc, F = App.fmt, T = App.table, sel = wff.querySelector('select');
    const orgs = await App.orgList();
    sel.innerHTML += orgs.slice().sort((x, y) => x.org_name.localeCompare(y.org_name)).map(o => `<option value="${E(o.org_id)}" ${App.qs.get('org_id') === o.org_id ? 'selected' : ''}>${E(o.org_name)}</option>`).join('');
    const pc = v => v === null || v === undefined ? '<span class="blank">미확인</span>' : F(v, 1) + '%';
    const yr = v => v === null || v === undefined ? '<span class="blank">미확인</span>' : F(v, 1) + '년';
    const bar = (id, rows) => App.chart(document.getElementById(id), {grid: {left: 40, right: 12, top: 26, bottom: 28}, xAxis: {type: 'category', data: rows.map(r => r.label)}, yAxis: {type: 'value'},
      series: [{type: 'bar', data: rows.map(r => r.n), label: {show: true, position: 'top'}}]});
    const top = (rows, label) => T([{key: 'name', label}, {key: 'n', label: '명', num: 1}], rows, {empty: '미확인'});
    const loadWf = async () => {
      const v = App.form(wff), w = await App.api('/api/analytics/workforce?' + new URLSearchParams(v)), D = w.definitions, S = w.status;
      const u = new URLSearchParams(location.search); Object.entries(v).forEach(([k, x]) => x ? u.set(k, x) : u.delete(k)); history.replaceState(null, '', '?' + u);
      document.getElementById('wfb').innerHTML = `<div class="kpis">
        <div class="kpi"><b>${F(w.headcount)}</b><span>재직 (휴직 포함 · 사번 distinct)</span></div>
        ${w.gender.status === 'OK' ? `<div class="kpi"><b>${F(w.gender.female)} · ${F(w.gender.male)}</b><span>여성 ${F(w.gender.female_pct, 1)}% · 남성 ${F(w.gender.male_pct, 1)}%${w.gender.unknown ? ` · 미확인 ${w.gender.unknown}` : ''} (${E(w.gender.note)})</span></div>`
          : `<div class="kpi"><b class="blank">${E(w.gender.status)}</b><span>성별 인원·비율 (${E(w.gender.note)})</span></div>`}
        <div class="kpi"><b>${pc(w.research_adv.pct)}</b><span>연구직(Tech) 석·박사 ${w.research_adv.adv}/${w.research_adv.n}</span></div>
        <div class="kpi"><b>${pc(w.tech.pct)}</b><span>Tech ${w.tech.tech} / Non-Tech ${w.tech.non_tech}</span></div>
        <div class="kpi"><b>${pc(w.entry.new_pct)}</b><span>신입 ${w.entry.new} / 경력 ${w.entry.experienced} 입사</span></div></div>
        <div class="kpis"><div class="kpi"><b>${w.age.suppressed ? '<span class="blank">비공개</span>' : yr(w.age.avg)}</b><span>평균 연령 (기록 ${w.age.known} · 미확인 ${w.age.unknown})</span></div>
        <div class="kpi"><b>${yr(w.experience.avg)}</b><span>평균 실무경력</span></div><div class="kpi"><b>${yr(w.tenure.avg)}</b><span>평균 재직기간</span></div>
        <div class="kpi"><b>${F(S.leaders)} · ${F(S.concurrent)}</b><span>직책자 · 겸직자</span></div><div class="kpi"><b>${F(S.on_leave)} · ${F(S.research_service)}</b><span>휴직자 · 전문연구요원 (복무 중)</span></div></div>
        <div class="grid2"><div><h2>최종학력</h2><div class="sub">${E(D.degree)}</div><div id="wd" class="chart" style="height:220px"></div></div>
          <div><h2>연령대</h2><div class="sub">${E(D.age)}</div>${w.age.bands.length ? '<div id="wa" class="chart" style="height:220px"></div>' : `<div class="empty">${w.age.suppressed ? '소집단 비공개' : '미확인 (생년월일 기록 없음)'}</div>`}</div></div>
        <div class="grid2"><div><h2>실무경력 구간</h2><div class="sub">${E(D.experience)}</div><div id="we" class="chart" style="height:220px"></div></div>
          <div><h2>근속 구간</h2><div id="wt" class="chart" style="height:220px"></div></div></div>
        <div class="grid2"><div><h2>근무 국가</h2>${top(w.country, '국가')}</div><div><h2>고용형태</h2>${top(w.employment_type, '고용형태')}</div></div>
        <div class="grid3" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px"><div><h2>주요 출신 대학</h2>${top(w.schools, '대학')}</div><div><h2>주요 전공</h2>${top(w.majors, '전공')}</div><div><h2>주요 이전 근무 기업</h2>${top(w.employers, '기업')}</div></div>
        <div class="hint">${E(D.tech)} · ${E(D.top)} · 학교·회사명은 가상 이력의 라벨입니다.</div>`;
      bar('wd', w.degrees); bar('we', w.experience.bands); bar('wt', w.tenure.bands); if (w.age.bands.length) bar('wa', w.age.bands);
    };
    wff.onsubmit = e => { e.preventDefault(); loadWf().catch(x => App.toast(x.message, true)); };
    await loadWf();
  }
  const act = document.getElementById('act');
  if (act) act.onsubmit = async e => { e.preventDefault(); try { await App.api('/api/actions', {method: 'POST', body: {...App.form(act), source_version: a && a.run_id}}); location.reload(); } catch (x) { alert(x.message); } };
}});
