/* 홈.
   - Executive Dashboard: HR Lead와 경영진의 기본 홈 (같은 지표·산출 기준·레이아웃). 경영진 계정이 볼 수 있는 집계 API만 사용 → 두 역할이 같은 화면.
   - HR Workspace: 일반 HR 담당자의 기본 홈, HR Lead는 메뉴 'HR Workspace'(workspace.html)로 진입. 처리할 업무 → 결재·일정 → 인사 변화 → 빠른 업무.
   - 그 밖: 분석 권한만 있으면 People Analytics, 직원은 본인 인사기록카드. 홈 구성은 화면 선택일 뿐 권한을 바꾸지 않습니다(서버가 모든 API를 다시 검사). */
(async () => {
  let me;
  try { me = await App.api('/api/me'); } catch (e) { return; }
  const WS = location.pathname.endsWith('workspace.html');
  if (!WS && App.execHome(me)) return App.page({title: 'Executive Dashboard', desc: '주요 인력 지표 · 인건비 · 채용/퇴사 · 평가·보상 진행 · 전망과 확인 사항 (합성 데이터)', render: execDash});
  if (!me.actions.includes('directory')) {
    if (me.actions.includes('analytics')) { location.replace('summary.html'); return; }
    if (me.employee_id) { location.replace('employee.html?id=' + encodeURIComponent(me.employee_id)); return; }
  }
  App.page({title: 'HR Workspace', desc: '처리할 인사 업무 · 결재와 일정 · 주요 인사 변화 · 빠른 업무', render: workspace});

  // ------------------------------------------------------------------ HR Workspace
  async function workspace(el, {me, today}) {
    const has = a => me.actions.includes(a), E = App.esc, F = App.fmt, D = App.ds;
    const [ws, act, lv] = await Promise.all([App.api('/api/workspace'), App.api('/api/employees?limit=1'), App.api('/api/employees?status=ON_LEAVE&limit=1')]);
    const in30 = new Date(today); in30.setDate(in30.getDate() + 30); const lim = in30.toISOString().slice(0, 10);
    const soon = ws.upcoming_events.filter(e => e.effective_date <= lim && e.status === 'Scheduled');
    const pend = ws.pending;
    const ON = Object.fromEntries((await App.orgList().catch(() => [])).map(o => [o.org_id, o.org_name]));
    const quick = [
      has('corehr.request') && ['hire.html', '신규 직원 등록', 'TO 연계 · 직접 등록'],
      has('directory') && ['employees.html', '임직원 조회', '검색 · 인사기록카드'],
      has('corehr.request') && ['corehr.html?new=1', '인사발령', '소속 · 직무 변경'],
      has('org.request') && ['org.html', '조직개편', '신설 · 폐지 · 조직장'],
      has('corehr.request') && ['lifecycle.html?tab=exit', '퇴사 처리', '영향 미리보기'],
      (has('cert.issue') || has('cert.request')) && ['certificates.html', '증명서 발급', '재직 · 경력'],
      (has('excel.import') || has('excel.export') || has('org.request')) && ['excel.html', 'Excel 업로드', '양식 · 검증 · 반영'],
      has('corehr.request') && ['leave.html', '휴직 · 복직', '현재 휴직자'],
    ].filter(Boolean);
    const qw = (pend.quality_open_items || []).filter(q => q.status !== 'INFO').length, qi = (pend.quality_open_items || []).filter(q => q.status === 'INFO').length;
    const todo = [
      pend.hr_change_requests !== undefined && {label: '인사 결재 대기', value: F(pend.hr_change_requests), href: 'corehr.html'},
      pend.certificate_requests !== undefined && {label: '증명서 검토 대기', value: F(pend.certificate_requests), href: 'certificates.html'},
      (pend.refund_reviews || []).length && {label: '헤드헌팅 환급 확인', value: F(pend.refund_reviews.length), href: 'recruit_channels.html#refunds', sub: pend.refund_reviews.map(r => E(r.display_name)).join(', ')},
      pend.quality_open_items && {label: '데이터 검증 경고', value: F(qw), href: 'quality.html', sub: `참고 ${F(qi)}건`},
      (pend.visa_expiring_90d || []).length && {label: '비자 만료 임박 (90일)', value: F(pend.visa_expiring_90d.length), href: '#visa'},
    ].filter(Boolean);
    el.innerHTML = `${D.sec('처리할 업무', {sub: `${today} 기준 · 누르면 해당 화면으로 이동`})}
      ${todo.length ? D.stats(todo, {n: Math.min(todo.length, 5)}) : D.callout('처리 권한이 있는 대기 업무가 없습니다')}
      ${(pend.visa_expiring_90d || []).length ? `<div class="panel" id="visa"><h2>비자 만료 임박</h2><ul class="list-plain">${pend.visa_expiring_90d.map(v => `<li><a href="employee.html?id=${E(v.employee_id)}&tab=restricted">${E(v.employee_id)}</a> ${E(v.visa_type)} ${E(v.visa_expiry)}</li>`).join('')}</ul></div>` : ''}
      <div class="grid2"><div class="panel" id="inbox"></div>
        <div class="panel" id="soon"><div class="ph"><h2>주요 일정</h2><div class="acts"><button class="sm" data-w="7">7일</button><button class="sm" data-w="30">30일</button><a class="btn sm" href="calendar.html">캘린더</a></div></div><div id="soonb"><div class="empty">불러오는 중…</div></div></div></div>
      <div class="panel">${D.sec('주요 인사 변화', {sub: '재직·휴직 현황과 30일 내 입·퇴사 예정'})}
        ${D.stats([{label: `재직 인원 (${today})`, value: F(act.total), href: 'employees.html'}, {label: '휴직 중', value: F(lv.total), href: 'employees.html?status=ON_LEAVE'},
          {label: '30일 내 입·퇴사 예정', value: F(soon.length), href: '#soon'}])}
        ${soon.length ? App.table([{key: 'effective_date', label: '예정일'}, {key: 'event_type', label: '구분', render: e => E(e.event_type === 'Planned hire' ? '입사 예정' : e.event_type === 'Planned exit' ? '퇴사 예정' : e.event_type)},
          {key: 'org_id', label: '조직', render: e => E(ON[e.org_id] || e.org_id)}, {key: 'certainty', label: '확실도'}], soon) : ''}</div>
      <div class="panel"><h2>빠른 업무</h2><div class="quick">${quick.map(q => `<a href="${q[0]}">${E(q[1])}<small>${E(q[2])}</small></a>`).join('')}</div></div>
      ${has('analytics') && !App.execHome(me) ? '<div class="panel brief" id="brief"><div class="empty">People Analytics 요약 불러오는 중…</div></div>' : ''}
      ${App.execHome(me) ? D.callout('경영 지표 요약은 <a href="index.html">Executive Dashboard</a>(홈)에 있습니다', 'info') : ''}`;
    if (has('analytics') && !App.execHome(me)) brief(document.getElementById('brief'));
    // 주요 일정: HR Calendar의 같은 API (기존 데이터에서 모은 일정, 권한별)
    const d30 = await App.api(`/api/calendar?from=${today}&to=${lim}`).catch(() => null);
    const showSoon = w => {
      document.querySelectorAll('#soon [data-w]').forEach(b => b.classList.toggle('primary', b.dataset.w === String(w)));
      const end = new Date(today); end.setDate(end.getDate() + w); const e2 = end.toISOString().slice(0, 10);
      const evs = d30 ? d30.events.filter(e => e.date <= e2) : [];
      document.getElementById('soonb').innerHTML = !d30 ? '<div class="empty">일정을 불러오지 못했습니다</div>' : evs.length ? `<div class="sub">${E(today)} ~ ${E(e2)} · ${evs.length}건</div><div class="home-cal">${evs.slice(0, 15).map(e =>
        `<div class="cal-li" style="--c:${App.CAL_COLORS[e.group]}"><span class="dt">${E(e.date.slice(5))}</span><a class="cal-ev" href="${E(e.link || 'calendar.html?m=' + e.date.slice(0, 7))}"><b>${E(e.label)}</b> ${E(e.name || e.ref || '')}</a>${e.detail ? `<div class="dd">${E(e.detail)}</div>` : ''}</div>`).join('')}</div>
        ${evs.length > 15 ? `<a href="calendar.html">외 ${evs.length - 15}건 · 캘린더에서 보기</a>` : ''}` : `<div class="empty">${w}일 내 일정 없음</div>`;
    };
    document.querySelectorAll('#soon [data-w]').forEach(b => b.onclick = () => showSoon(+b.dataset.w));
    showSoon(7);
    if (pend.hr_change_requests !== undefined) App.requests(document.getElementById('inbox'), {me, title: '결재함 (승인 대기)'});
    else document.getElementById('inbox').innerHTML = '<h2>결재함</h2><div class="empty">결재 권한 없음</div>';
  }

  // ------------------------------------------------------------------ Executive Dashboard (HR Lead = 경영진, 같은 API·같은 레이아웃)
  async function execDash(el, {today}) {
    const E = App.esc, F = App.fmt, D = App.ds;
    const ok = p => p.then(x => x, () => null);
    const [ins, pace, att, fc, latest, pc, ws, track] = await Promise.all([App.api('/api/analytics/insights'), ok(App.api('/api/analytics/headcount-pace')), ok(App.api('/api/analytics/attrition')),
      ok(App.api('/api/analytics/org-forecast')), ok(App.api('/api/analytics/latest')), ok(App.api('/api/analytics/perfcomp')), ok(App.api('/api/workspace')), ok(App.api('/api/comp/tracking'))]);
    const ON = Object.fromEntries((await App.orgList().catch(() => [])).map(o => [o.org_id, o.org_name]));
    const h = ins.facts.headcount, cur = h.compare && h.compare.current, prev = h.compare && h.compare.previous;
    const ly = [...ins.facts.attrition.by_year].reverse().find(y => !y.partial), ee = ins.facts.attrition.early_exit;
    const snap = latest && latest.payload, ov = snap && snap.overview;
    const runKrw = ov ? ov.annual_base_run_rate_krw + ov.annual_pbb_target_krw : null;
    const fcv = Object.values(h.forecast_by_method || {}).map(m => m.year_end);
    const won = v => v === null || v === undefined ? '—' : `₩${F(Math.round(v / 1e6))}<small>백만</small>`;
    const kpis = [{label: '재직 인원', value: F(h.now), unit: '명', sub: h.target ? `${h.target_year}년 목표 ${F(h.target)}명` : `${h.target_year}년 목표 미입력`},
      cur && {label: '최근 12개월 입사 / 퇴사', value: `+${F(cur.hires)} / −${F(cur.exits)}`, sub: prev ? `이전 12개월 +${F(prev.hires)} / −${F(prev.exits)}` : ''},
      ly && {label: `${ly.year}년 퇴사율`, value: F(ly.rate_pct, 1), unit: '%', sub: `퇴사 ${ly.exits}명 · 평균 인원 ${F(ly.avg_headcount)}`},
      ee && {label: '1년 미만 조기 퇴사 비중', value: F(ee.share_of_exits_pct, 1), unit: '%', sub: `입사 코호트 기준 ${F(ee.cohort_rate_pct, 1)}%`},
      runKrw !== null && {label: '월간 총인건비 (추정)', value: won(runKrw / 12), sub: `기본연봉+목표 PBB 연환산 ÷ 12 · 스냅샷 ${E(snap.as_of)}`},
      runKrw !== null && ov.headcount && {label: '1인당 평균 인건비 (월, 추정)', value: `₩${F(Math.round(runKrw / 12 / ov.headcount / 1e4))}<small>만</small>`, sub: `재직 ${F(ov.headcount)}명 기준 · 고정 OT 포함 기본연봉`},
    ].filter(Boolean);
    el.innerHTML = `${D.callout(`기준일 ${E(ins.as_of)} · 100% 합성 데이터 · 인건비는 연봉 기반 <b>추정</b>(실제 지급액 아님, 고정 OT는 기본연봉에 포함되어 별도 가산하지 않음) · 채용·평가 분포는 게시 스냅샷 ${E(snap ? snap.as_of : '—')} 기준`)}
      ${D.stats(kpis, {n: 6})}
      <div class="grid2"><div class="panel">${D.sec('인력 추이', {sub: '월말 재직 인원 · 점선 = 전망(과거 흐름 지속 가정)'})}<div class="chart" id="c-hc"></div></div>
        <div class="panel">${D.sec('조직별 인력 및 인건비', {sub: '본부 · 현재 인원 / 목표 / 전망 · 기본연봉 합계(n≥5만)'})}<div id="org"></div></div></div>
      <div class="grid3"><div class="panel">${D.sec('채용 현황', {sub: snap ? `${E(snap.recruiting.plan_id)} · 스냅샷` : ''})}<div id="rec"></div></div>
        <div class="panel">${D.sec('퇴사 현황', {sub: '최근 12개월 월별'})}<div class="chart" id="c-ex" style="height:200px"></div><div id="exs"></div></div>
        <div class="panel">${D.sec('평가·보상 진행')}<div id="pc"></div></div></div>
      <div class="grid3"><div class="panel">${D.sec('주요 인사 변화', {sub: '예정된 입·퇴사 (30일)'})}<div id="chg"></div></div>
        <div class="panel">${D.sec('예측 및 분석', {sub: '규칙 기반 (AI 아님) · 원인 판정 없음', acts: '<a class="btn sm" href="summary.html">People Analytics →</a>'})}<div id="ins"></div></div>
        <div class="panel">${D.sec('리스크 및 확인 필요 사항', {sub: '근거가 있는 항목만'})}<div id="risk"></div></div></div>`;
    // 인력 추이 + 전망
    const hist = fc ? fc.total.history.slice(-24) : [], rows = fc ? fc.total.rows : [];
    if (hist.length) {
      const xs = [...hist.map(x => x.month), ...rows.map(r => r.date.slice(0, 7))];
      App.chart(document.getElementById('c-hc'), {tooltip: {trigger: 'axis'}, legend: {data: ['실적', '전망'], top: 0}, xAxis: {type: 'category', data: xs}, yAxis: {type: 'value', scale: true},
        series: [{name: '실적', type: 'line', data: hist.map(x => x.hc), symbolSize: 4, lineStyle: {width: 2}},
          {name: '전망', type: 'line', data: [...hist.slice(0, -1).map(() => null), hist[hist.length - 1].hc, ...rows.map(r => Math.round(r.trend_hc))], lineStyle: {type: 'dashed', width: 2}, symbolSize: 4}]});
    } else document.getElementById('c-hc').innerHTML = D.empty('추이 데이터 없음');
    // 조직별
    const cost = Object.fromEntries(((pc && pc.comp.cost_by_group) || []).map(c => [c.group, c]));
    document.getElementById('org').innerHTML = pace ? App.table([{key: 'name', label: '본부'}, {key: 'headcount', label: '현재', num: 1}, {key: 'target', label: '목표', num: 1},
      {key: '_f', label: '전망 (최근 12개월)', num: 1, render: u => F(u.methods.RECENT12 && u.methods.RECENT12.proj, 0)},
      {key: '_c', label: '기본연봉 합계', num: 1, render: u => { const c = cost[u.name]; return c && c.n >= 5 ? `₩${F(Math.round(c.base_total_krw / 1e6))}백만` : '<span class="blank">비공개(n<5)</span>'; }}],
      pace.units.filter(u => u.headcount > 0)) : D.empty('권한 또는 데이터 없음');
    // 채용
    if (snap) { const r = snap.recruiting, sc = r.status_counts;
      document.getElementById('rec').innerHTML = D.stats([{label: '승인 TO', value: F(r.approved)}, {label: '충원(입사 완료)', value: F(r.filled_and_started), sub: `충원율 ${F(r.fill_rate_started_pct, 1)}%`}], {n: 2})
        + D.dist(Object.keys(sc).map(k => ({label: k, n: sc[k]})), {label: 'TO 진행 상태'})
        + `<div class="hint">승인→수락 중앙값 ${F(r.median_approval_to_acceptance_days)}일 · ${E(r.fill_rate_definition)}</div>`; }
    else document.getElementById('rec').innerHTML = D.empty('게시된 스냅샷 없음');
    // 퇴사
    if (att) { const m = att.monthly.slice(-12);
      App.chart(document.getElementById('c-ex'), {grid: {left: 32, right: 8, top: 24, bottom: 28}, legend: {top: 0, data: ['자발', '기타']}, xAxis: {type: 'category', data: m.map(x => x.month.slice(2))}, yAxis: {type: 'value', minInterval: 1},
        series: [{name: '자발', type: 'bar', stack: 'x', data: m.map(x => x.voluntary)}, {name: '기타', type: 'bar', stack: 'x', data: m.map(x => x.exits - x.voluntary)}]});
      document.getElementById('exs').innerHTML = `<div class="hint">12개월 퇴사 ${F(m.reduce((a, x) => a + x.exits, 0))}명 (자발 ${F(m.reduce((a, x) => a + x.voluntary, 0))}) · <a href="attrition.html">퇴사 분석 →</a></div>`; }
    // 평가·보상
    if (pc) { const yrs = pc.performance.by_year, y = yrs[yrs.length - 1], rd = pc.comp.rounds[pc.comp.rounds.length - 1];
      document.getElementById('pc').innerHTML = `${D.stats([{label: `${y.year}년 평가 완료율`, value: F(y.completion_pct, 1), unit: '%', meter: y.completion_pct, sub: `확정 ${F(y.final)} / 대상 ${F(y.n)}`}], {n: 1})}
        <div class="hint">${y.final ? `${y.year}년 확정 등급 분포` : `${yrs[yrs.length - 2].year}년 확정 등급 분포 (참고)`}</div>${App.ds.gradeDist(y.final ? y : yrs[yrs.length - 2])}
        ${rd ? `<div class="hint" style="margin-top:8px">최근 연봉조정: ${E(rd.name)} · 효력 ${E(rd.effective_date)} · 반영 증가액 ₩${F(Math.round((rd.applied_increase_krw || 0) / 1e6))}백만</div>` : ''}`; }
    else document.getElementById('pc').innerHTML = D.empty('권한 또는 데이터 없음');
    // 인사 변화
    const in30 = new Date(today); in30.setDate(in30.getDate() + 30); const lim = in30.toISOString().slice(0, 10);
    const evs = ws ? ws.upcoming_events.filter(e => e.effective_date <= lim && e.status === 'Scheduled') : [];
    const nh = evs.filter(e => e.event_type === 'Planned hire').length, nx = evs.filter(e => e.event_type === 'Planned exit').length;
    document.getElementById('chg').innerHTML = D.stats([{label: '입사 예정', value: F(nh)}, {label: '퇴사 예정', value: F(nx)}], {n: 2})
      + (evs.length ? App.table([{key: 'effective_date', label: '예정일'}, {key: 'event_type', label: '구분', render: e => E(e.event_type === 'Planned hire' ? '입사' : e.event_type === 'Planned exit' ? '퇴사' : e.event_type)}, {key: 'org_id', label: '조직', render: e => E(ON[e.org_id] || e.org_id)}], evs) : D.empty('30일 내 예정 없음'));
    // 예측·분석 (규칙 기반 문장 + 전망 범위)
    document.getElementById('ins').innerHTML = `${fcv.length ? `<div class="ds-stat" style="margin-bottom:10px"><span>${h.target_year}년 말 인원 전망</span><b>${F(Math.min(...fcv), 0)}~${F(Math.max(...fcv), 0)}<small>명</small></b><em>과거 흐름 지속 가정 · 두 방식의 범위 (현재 ${F(h.now)}명)</em></div>` : ''}
      <ol class="bl">${ins.rules.map(r => `<li><b>${E(r.title)}</b> ${E(r.detail)} <span class="muted">· ${E(r.basis)}</span></li>`).join('')}</ol>
      <div class="hint">${ins.ai_available ? 'AI 해석은 People Analytics 요약에서 요청할 수 있습니다 (집계값만 전송).' : 'AI 해석: 서버에 API 키가 설정되지 않아 규칙 기반 요약만 표시합니다.'}</div>`;
    // 리스크·확인 사항: 근거가 있는 항목만 (임의 점수 없음)
    const risks = [];
    if (h.target === null || h.target === undefined) risks.push(['인원 목표 미입력', `${h.target_year}년 목표가 없어 목표 대비 진척을 볼 수 없습니다`, 'headcount.html']);
    if (cur && prev && cur.exits > prev.exits) risks.push(['퇴사 증가', `최근 12개월 퇴사 ${cur.exits}명 (이전 ${prev.exits}명)`, 'attrition.html']);
    if (ee && ee.share_of_exits_pct >= 30) risks.push(['조기 퇴사 비중', `퇴사 중 1년 미만 ${F(ee.share_of_exits_pct, 1)}%`, 'attrition.html']);
    if (snap && snap.recruiting.approved && snap.recruiting.fill_rate_started_pct < 20) risks.push(['채용 충원', `승인 TO ${snap.recruiting.approved}건 중 입사 완료 ${snap.recruiting.filled_and_started}건`, 'recruiting.html']);
    if (pc) { const y = pc.performance.by_year[pc.performance.by_year.length - 1]; if (y.completion_pct < 100) risks.push(['평가 진행', `${y.year}년 평가 확정 ${F(y.completion_pct, 1)}% (${y.final}/${y.n})`, 'performance.html']); }
    (ws ? ws.actions.filter(a => a.status === 'OPEN') : []).forEach(a => risks.push(['열린 후속 조치', a.title, null]));
    document.getElementById('risk').innerHTML = risks.length ? `<ul class="list-plain">${risks.map(r => `<li><span><b>${E(r[0])}</b><br><span class="muted">${E(r[1])}</span></span>${r[2] ? `<a class="r" href="${r[2]}">보기</a>` : ''}</li>`).join('')}</ul>
      <div class="hint">기준값을 넘은 사실만 표시합니다 (점수화·원인 판정 없음). 기준: 전년 대비 퇴사 증가, 조기 퇴사 30% 이상, 충원율 20% 미만, 평가 미확정.</div>` : D.empty('표시할 확인 사항 없음');
  }

  // People Analytics 브리핑: the same rule-based insight API as the summary page (aggregates only, neutral sentences, no causal claims).
  async function brief(box) {
    const E = App.esc, F = App.fmt;
    let b; try { b = await App.api('/api/analytics/insights'); } catch (e) { box.innerHTML = `<h2>People Analytics 요약</h2><div class="empty">불러오지 못했습니다 (${E(e.message)})</div>`; return; }
    const h = b.facts.headcount, cur = h.compare && h.compare.current, prev = h.compare && h.compare.previous, yrs = b.facts.attrition.by_year;
    const ly = [...yrs].reverse().find(y => !y.partial), fc = Object.values(h.forecast_by_method || {}).map(m => m.year_end), ee = b.facts.attrition.early_exit;
    const kpi = (v, l, s) => `<div class="bk"><b>${v}</b><span>${l}</span>${s ? `<em>${s}</em>` : ''}</div>`;
    box.innerHTML = `<div class="ph"><h2>People Analytics 요약 <span class="muted" style="font-weight:400;font-size:12.5px">${E(b.as_of)} 기준 · ${E(b.facts.data)}</span></h2><a class="btn sm" href="summary.html">상세 분석 →</a></div>
      <div class="bks">${kpi(F(h.now) + '명', '재직 인원', h.target ? `${h.target_year}년 목표 ${F(h.target)}명` : '목표 미입력')}
        ${cur ? kpi(`+${F(cur.hires)} / −${F(cur.exits)}`, '최근 12개월 입사 / 퇴사', prev ? `이전 12개월 +${F(prev.hires)} / −${F(prev.exits)}` : '') : ''}
        ${ly ? kpi(F(ly.rate_pct, 1) + '%', `${ly.year}년 퇴사율`, `퇴사 ${ly.exits}명 · 평균 인원 ${F(ly.avg_headcount)}`) : ''}
        ${ee ? kpi(F(ee.share_of_exits_pct, 1) + '%', '1년 미만 조기 퇴사 비중', `입사 코호트 기준 ${F(ee.cohort_rate_pct, 1)}%`) : ''}
        ${fc.length ? kpi(`${F(Math.min(...fc), 0)}~${F(Math.max(...fc), 0)}명`, `${h.target_year}년 말 인원 전망`, '과거 흐름 지속 가정 · 범위') : ''}</div>
      <ol class="bl">${b.rules.map(r => `<li><b>${E(r.title)}</b> ${E(r.detail)} <span class="muted">· ${E(r.basis)}</span></li>`).join('')}</ol>
      <div class="hint">규칙 기반 요약 (AI 아님) · 수치는 집계이며 원인을 판정하지 않습니다.</div>`;
  }
})();
