/* HR Workspace: daily HR work first. Executives land on People Analytics, employees on their own record card. */
(async () => {
  let me;
  try { me = await App.api('/api/me'); } catch (e) { return; }
  if (!me.actions.includes('directory')) {
    if (me.actions.includes('analytics')) { location.replace('summary.html'); return; }
    if (me.employee_id) { location.replace('employee.html?id=' + encodeURIComponent(me.employee_id)); return; }
  }
  App.page({title: 'HR Workspace', desc: '오늘 처리할 인사 업무와 확인 필요 항목', render: async (el, {me, today}) => {
    const has = a => me.actions.includes(a);
    const [ws, act, lv] = await Promise.all([App.api('/api/workspace'), App.api('/api/employees?limit=1'), App.api('/api/employees?status=ON_LEAVE&limit=1')]);
    const in30 = new Date(today); in30.setDate(in30.getDate() + 30); const lim = in30.toISOString().slice(0, 10);
    const soon = ws.upcoming_events.filter(e => e.effective_date <= lim && e.status === 'Scheduled');
    const pend = ws.pending;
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
    el.innerHTML = `<div class="kpis">
        <a class="kpi" href="employees.html"><b>${App.fmt(act.total)}</b><span>재직 인원 (${App.esc(today)})</span></a>
        <a class="kpi" href="employees.html?status=ON_LEAVE"><b>${App.fmt(lv.total)}</b><span>휴직 중</span></a>
        ${pend.hr_change_requests !== undefined ? `<a class="kpi" href="corehr.html"><b>${App.fmt(pend.hr_change_requests)}</b><span>인사 결재 대기</span></a>` : ''}
        <a class="kpi" href="#soon"><b>${App.fmt(soon.length)}</b><span>30일 내 입·퇴사 예정</span></a></div>
      ${has('analytics') ? '<div class="panel brief" id="brief"><div class="empty">People Analytics 요약 불러오는 중…</div></div>' : ''}
      <div class="panel"><h2>빠른 업무</h2><div class="quick">${quick.map(q => `<a href="${q[0]}">${App.esc(q[1])}<small>${App.esc(q[2])}</small></a>`).join('')}</div></div>
      <div class="grid2"><div class="panel" id="inbox"></div>
      <div><div class="panel" id="soon"><div class="ph"><h2>주요 일정</h2><div class="acts"><button class="sm" data-w="7">7일</button><button class="sm" data-w="30">30일</button><a class="btn sm" href="calendar.html">캘린더</a></div></div><div id="soonb"><div class="empty">불러오는 중…</div></div></div>
      <div class="panel"><h2>확인 필요</h2><ul class="list-plain">
        ${pend.certificate_requests !== undefined ? `<li>증명서 검토 대기 <b>${pend.certificate_requests}</b>건<a class="r" href="certificates.html">처리</a></li>` : ''}
        ${(pend.visa_expiring_90d || []).map(v => `<li>비자 만료 임박 · <a href="employee.html?id=${App.esc(v.employee_id)}&tab=restricted">${App.esc(v.employee_id)}</a> ${App.esc(v.visa_type)} ${App.esc(v.visa_expiry)}</li>`).join('')}
        ${(pend.refund_reviews || []).length ? `<li>헤드헌팅 환급 확인 <b>${pend.refund_reviews.length}</b>건 · ${pend.refund_reviews.map(r => App.esc(r.display_name)).join(', ')}<a class="r" href="recruit_channels.html#refunds">처리</a></li>` : ''}
        ${pend.quality_open_items ? `<li>데이터 검증 경고 <b>${pend.quality_open_items.filter(q => q.status !== 'INFO').length}</b>건 · 참고 ${pend.quality_open_items.filter(q => q.status === 'INFO').length}건<a class="r" href="quality.html">보기</a></li>` : ''}
      </ul></div></div></div>`;
    if (has('analytics')) brief(document.getElementById('brief'));
    // 주요 일정: HR Calendar의 같은 API (기존 데이터에서 모은 일정, 권한별)
    const d30 = await App.api(`/api/calendar?from=${today}&to=${lim}`).catch(() => null);
    const showSoon = w => {
      document.querySelectorAll('#soon [data-w]').forEach(b => b.classList.toggle('primary', b.dataset.w === String(w)));
      const end = new Date(today); end.setDate(end.getDate() + w); const e2 = end.toISOString().slice(0, 10);
      const evs = d30 ? d30.events.filter(e => e.date <= e2) : [];
      document.getElementById('soonb').innerHTML = !d30 ? '<div class="empty">일정을 불러오지 못했습니다</div>' : evs.length ? `<div class="sub">${App.esc(today)} ~ ${App.esc(e2)} · ${evs.length}건</div><div class="home-cal">${evs.slice(0, 15).map(e =>
        `<div class="cal-li" style="--c:${App.CAL_COLORS[e.group]}"><span class="dt">${App.esc(e.date.slice(5))}</span><a class="cal-ev" href="${App.esc(e.link || 'calendar.html?m=' + e.date.slice(0, 7))}"><b>${App.esc(e.label)}</b> ${App.esc(e.name || e.ref || '')}</a>${e.detail ? `<div class="dd">${App.esc(e.detail)}</div>` : ''}</div>`).join('')}</div>
        ${evs.length > 15 ? `<a href="calendar.html">외 ${evs.length - 15}건 · 캘린더에서 보기</a>` : ''}` : `<div class="empty">${w}일 내 일정 없음</div>`;
    };
    document.querySelectorAll('#soon [data-w]').forEach(b => b.onclick = () => showSoon(+b.dataset.w));
    showSoon(7);
    if (pend.hr_change_requests !== undefined) App.requests(document.getElementById('inbox'), {me, title: '결재함 (승인 대기)'});
    else document.getElementById('inbox').innerHTML = '<h2>결재함</h2><div class="empty">결재 권한 없음</div>';
  }});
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
