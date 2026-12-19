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

  // ------------------------------------------------------------------ Executive Dashboard (HR Lead = 경영진). Server aggregator exec_dashboard() → shared renderer (same as the report)
  async function execDash(el) {
    const p = await App.api('/api/exec/dashboard');
    ExecView(el, p, {head: `<div class="ds-actbar" style="margin:0 0 8px"><a class="btn sm" href="report.html">Executive Report (주간 스냅샷) →</a></div>`});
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
