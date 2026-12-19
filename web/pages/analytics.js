App.page({title: 'People Analytics 상세', crumb: [['summary.html', 'People Analytics'], '상세'], desc: '게시된 검증 통과 스냅샷 기준. 전망은 가정이며 인과·유의성을 주장하지 않습니다', render: async (el, {me}) => {
  const a = await App.api('/api/analytics/latest').catch(e => e);
  if (a instanceof Error) {                      // no published snapshot: the live forecast (DB 실시간) still works
    el.innerHTML = `<div class="note">게시된 분석 스냅샷이 없습니다 (${App.esc(a.message)}). 아래 인력 전망은 DB에서 바로 계산합니다.</div><div id="fcx"></div>`;
    return window.renderForecast(document.getElementById('fcx'));
  }
  const p = a.payload;
  const T = App.table, c = p.change, k = p.contribution_ytd, f = p.forecast;
  el.innerHTML = `<div class="note">스냅샷 ${App.esc(a.run_id)} (${App.esc(a.status)}, ${App.esc(a.created_at)}) · 정의 ${App.esc(p.definition_version)} · 품질 FAIL ${p.quality.fail} / WARN ${p.quality.warn} · 독립 SQL ${p.verification.checked}건 불일치 ${p.verification.mismatches}
    ${a.latest_attempt && a.latest_attempt.status === 'FAILED' ? `<br><b>최근 게시 시도 ${App.esc(a.latest_attempt.run_id)} 실패 — 직전 정상 스냅샷을 표시 중</b>` : ''}
    ${me.actions.includes('corehr.approve') ? ' <button id="pub">스냅샷 재생성·검증·게시</button>' : ''}</div>
    <div class="tabs">${['개요·추이', '변화 판정', '기여도', '채용', '전망', '보상', 'R&D', '평가', '정의·한계'].map((t, i) => `<button data-i="${i}" class="${i ? '' : 'on'}">${t}</button>`).join('')}</div><div id="tab"></div>`;
  const kv = rows => T([{key: 'k', label: '항목'}, {key: 'v', label: '값', num: 1, d: 2}], rows);
  const tabs = [
    () => `<div class="panel"><h2>월말 HC · 입사 · 퇴사</h2><div class="sub">* 부분 월. 퇴사율 = 퇴사 / ((기초 + 기말) / 2). 휴직자는 HC 포함</div><div class="grid2"><div><h3>월말 재직 인원</h3><div id="c1" class="chart"></div></div><div><h3>월별 입사 · 퇴사</h3><div id="c1b" class="chart"></div></div></div>
      ${T([{key: 'start', label: '월', render: r => App.esc(r.start.slice(0, 7)) + (r.partial ? '*' : '')}, {key: 'opening', label: '기초', num: 1}, {key: 'hires', label: '입사', num: 1}, {key: 'exits', label: '퇴사', num: 1}, {key: 'headcount', label: '기말', num: 1}, {key: 'turnover_pct', label: '퇴사율 %', num: 1, d: 2}, {key: 'on_leave', label: '휴직', num: 1}], [...p.trends].reverse())}</div>`,
    () => `<div class="panel"><h2>${App.esc(c.previous_period)} → ${App.esc(c.current_period)} (완결 월)</h2><div class="note">${App.esc(c.note)} 임계치 ±${c.threshold_pct}%</div>
      ${T([{key: 'metric', label: '지표'}, {key: 'previous', label: '이전', num: 1, d: 2}, {key: 'current', label: '현재', num: 1, d: 2}, {key: 'abs_change', label: '절대 변화', num: 1, d: 2}, {key: 'rel_change_pct', label: '상대 변화 %', num: 1, d: 2},
        {key: 'flags', label: '판정', render: r => [r.denominator_zero ? App.tag('분모 0') : '', r.small_sample ? App.tag('작은 표본', {'작은 표본': 't-warn'}) : '', r.over_threshold ? App.tag('임계치 초과', {'임계치 초과': 't-info'}) : ''].join(' ')}], c.items)}
      ${c.partial_month ? `<div class="note">부분 월 ${App.esc(c.partial_month.period)} (~${App.esc(c.partial_month.as_of)}): 입사 ${c.partial_month.hires}, 퇴사 ${c.partial_month.exits} — 비교 제외</div>` : ''}</div>`,
    () => `<div class="panel"><h2>그룹별 순변화 분해 ${App.esc(k.start)} ~ ${App.esc(k.end)}</h2><div class="note">${App.esc(k.note)} 이동 유입 = 유출: ${k.transfers_net_zero}</div><div id="c2" class="chart"></div>
      ${T([{key: 'group', label: '그룹'}, {key: 'opening', label: '기초', num: 1}, {key: 'hire_in', label: '입사', num: 1}, {key: 'exit_out', label: '퇴사', num: 1}, {key: 'transfer_in', label: '이동 유입', num: 1}, {key: 'transfer_out', label: '이동 유출', num: 1}, {key: 'closing', label: '기말', num: 1}, {key: 'net', label: '순변화', num: 1},
        {key: 'reconciles', label: '검산', render: r => App.statusTag(r.reconciles ? 'PASS' : 'FAIL')}], [...k.rows, {...k.total, group: '합계', reconciles: true}])}</div>`,
    () => { const r = p.recruiting; return `<div class="panel"><h2>${App.esc(r.plan_id)}</h2><div class="note">${App.esc(r.fill_rate_definition)}</div>
      ${kv([...Object.entries(r.status_counts).map(([k2, v]) => ({k: 'TO ' + k2, v})), {k: '충원(입사 완료)', v: r.filled_and_started}, {k: '충원율 % (입사 완료)', v: r.fill_rate_started_pct}, {k: '승인→수락 중앙값(일, 전체 이력)', v: r.median_approval_to_acceptance_days}])}
      <h2 style="margin-top:12px">후보자가 도달한 단계 (누적)</h2>${kv(Object.entries(r.funnel_candidates_reached_stage).map(([k2, v]) => ({k: k2, v})))}</div>`; },
    () => `<div id="fcx"></div><div class="panel"><h2>게시 스냅샷 기준 ${App.esc(f.horizon)}까지 HC 시나리오 (TO 단계별 전환 확률)</h2><div class="note">${App.esc(f.assumptions)}. 확률 ${App.esc(JSON.stringify(f.probability_assumptions))}</div>${kv([
      {k: '기준 HC', v: p.overview.headcount}, {k: '확정 입사 (예정 이벤트)', v: f.confirmed_hires}, {k: '확정 퇴사 (예정 이벤트)', v: -f.confirmed_exits}, {k: '등록된 미래 입사 (사번 발급 완료)', v: f.recorded_future_hires}, {k: '등록된 미래 퇴사', v: -f.recorded_future_exits},
      {k: '확정 HC', v: f.confirmed_headcount}, {k: '미확정 TO 기대 입사 (가정)', v: f.expected_additional_hires}, {k: '기대 HC (가정)', v: f.expected_headcount}, {k: '전량 충원 시', v: f.full_plan_headcount}])}</div>`,
    () => { const m = p.compensation; if (!m) return '<div class="muted">보상 집계 권한 없음</div>'; return `<div class="panel"><h2>Base run-rate / 목표 PBB (KRW, ${App.esc(m.fx)})</h2><div class="note">${App.esc(m.note)}. 그룹 n &lt; ${m.min_group_size}는 보완 억제 포함 비공개</div>
      <div class="kpis"><div class="kpi"><b>${App.won(m.total_base_run_rate_krw, {short: true})}</b><span>연 Base run-rate</span></div><div class="kpi"><b>${App.won(m.total_pbb_target_krw, {short: true})}</b><span>연 목표 PBB</span></div></div>
      ${T([{key: 'grp', label: '그룹'}, {key: 'n', label: '인원', num: 1}, {key: 'base_krw', label: 'Base 합', won: 1}, {key: 'avg_base_krw', label: '평균 Base', won: 1}, {key: 'pbb_target_krw', label: '목표 PBB 합', won: 1}, {key: 'suppressed', label: '억제', render: r => r.suppressed ? App.tag('억제', {'억제': 't-warn'}) : ''}], m.by_group)}
      <h2 style="margin-top:12px">성과급 실지급 (성과연도별, 다음 해 1/1 재직자)</h2>${T([{key: 'year', label: '성과연도'}, {key: 'n', label: '건', num: 1}, {key: 'paid_krw', label: '지급액', won: 1}], m.bonus_paid_by_review_year)}
      <h2 style="margin-top:12px">고정 OT (기본급에 주 ${m.fixed_ot.hours_per_week_included_in_base}시간 포함)</h2><div class="note">${App.esc(m.fixed_ot.cap_rule)} · ${App.esc(m.fixed_ot.limitation)}</div>
      ${kv([{k: '근태 월 레코드', v: m.fixed_ot.attendance_months}, {k: '한도 초과 월', v: m.fixed_ot.months_over_cap}])}</div>`; },
    () => { const r = p.rnd; return `<div class="panel"><h2>R&D</h2><div class="note">${App.esc(r.note)}</div>${kv([{k: '고유 특허', v: r.patents_unique}, {k: '발명자 참여 건', v: r.inventor_participations}, {k: '고유 발명자', v: r.unique_inventors}, {k: '고유 논문', v: r.publications_unique}, {k: '저자 참여 건', v: r.author_participations}])}
      <h2 style="margin-top:12px">출원연도별 특허</h2>${T([{key: 'year', label: '연도'}, {key: 'patents', label: '특허', num: 1}], r.patents_by_filed_year)}</div>`; },
    () => { const r = p.performance; if (!r) return '<div class="muted">평가 집계 권한 없음</div>'; return `<div class="panel"><h2>확정(FINAL) 등급 분포</h2><div class="note">${App.esc(r.note)}</div>${T([{key: 'year', label: '연도'}, {key: 'grade', label: '등급'}, {key: 'n', label: '인원', num: 1}], r.final_distribution)}
      <h2 style="margin-top:12px">미확정 (분포 제외)</h2>${T([{key: 'year', label: '연도'}, {key: 'status', label: '상태'}, {key: 'n', label: '건', num: 1}], r.not_final)}</div>`; },
    () => `<div class="panel"><h2>지표 정의</h2>${T([{key: 'metric_id', label: 'ID'}, {key: 'metric_name', label: '지표'}, {key: 'calculation', label: '계산'}, {key: 'source_tables', label: '원천'}, {key: 'unit', label: '단위'}, {key: 'limitation', label: '한계'}], p.definitions)}
      <h2 style="margin-top:12px">한계</h2><ul>${p.limits.map(l => `<li>${App.esc(l)}</li>`).join('')}</ul></div>`,
  ];
  const show = i => {
    document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', +b.dataset.i === i));
    document.getElementById('tab').innerHTML = tabs[i]();
    if (i === 0) { const xs = {type: 'category', data: p.trends.map(t => t.start.slice(0, 7) + (t.partial ? '*' : ''))};   // one axis per chart (no dual axis)
      App.chart(document.getElementById('c1'), {xAxis: xs, yAxis: {type: 'value', name: '명', scale: true}, series: [{type: 'line', name: 'HC', data: p.trends.map(t => t.headcount), showSymbol: false}]});
      App.chart(document.getElementById('c1b'), {legend: {}, xAxis: xs, yAxis: {type: 'value', name: '명', minInterval: 1}, series: [{type: 'bar', name: '입사', data: p.trends.map(t => t.hires)}, {type: 'bar', name: '퇴사', data: p.trends.map(t => t.exits)}]}); }
    if (i === 4) window.renderForecast(document.getElementById('fcx')).catch(x => { document.getElementById('fcx').innerHTML = `<div class="note">${App.esc(x.message)}</div>`; });
    if (i === 2) App.chart(document.getElementById('c2'), {legend: {}, xAxis: {type: 'category', data: k.rows.map(r => r.group)}, yAxis: {type: 'value', name: '명'},
      series: [['hire_in', '입사', 1], ['transfer_in', '이동 유입', 1], ['exit_out', '퇴사', -1], ['transfer_out', '이동 유출', -1]].map(([key, name, s]) => ({type: 'bar', stack: 'x', name, data: k.rows.map(r => s * r[key])}))});
  };
  document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => show(+b.dataset.i));
  const t0 = +App.qs.get('tab'); show(t0 >= 0 && t0 < tabs.length ? t0 : 0);
  const pub = document.getElementById('pub');
  if (pub) pub.onclick = async () => { const r = await App.api('/api/analytics/publish', {method: 'POST'}); alert(`${r.run_id}: ${r.status} (FAIL ${r.quality.fail}, 불일치 ${r.verify.mismatches})`); location.reload(); };
}});
