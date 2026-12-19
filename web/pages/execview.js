/* Executive Dashboard renderer shared by the home (live GET /api/exec/dashboard) and the Executive Report (a frozen run).
   Input = the exec_dashboard() payload: numbers only, formatted here, so the home, the report and the email show the same values. */
window.ExecView = (el, p, {wow = null, head = ''} = {}) => {
  const E = App.esc, F = App.fmt, D = App.ds, K = p.kpis;
  const won = v => App.won(v, {short: true});                                     // KPI: short form, exact won on hover
  const delta = k => { if (!wow || !(k in wow)) return ''; const d = wow[k]; return ` · 전주 대비 ${d > 0 ? '+' : ''}${K[k].unit === 'KRW' ? App.wonText(d, {short: true}) : F(d, Number.isInteger(d) ? 0 : 1)}`; };
  const card = (k, value, sub) => K[k] && {label: K[k].label, value, unit: ['KRW'].includes(K[k].unit) ? '' : K[k].unit, sub: (sub || '') + delta(k)};
  const kpis = [card('headcount', F(K.headcount.value), K.headcount.target ? `${K.headcount.target_year}년 목표 ${F(K.headcount.target)}명` : `${K.headcount.target_year}년 목표 미입력`),
    K.hires_12m && {label: '최근 12개월 입사 / 퇴사', value: `+${F(K.hires_12m.value)} / −${F(K.exits_12m.value)}`, sub: `이전 12개월 +${F(K.hires_12m.prev)} / −${F(K.exits_12m.prev)}${delta('exits_12m')}`},
    card('attrition_pct', F(K.attrition_pct && K.attrition_pct.value, 1), K.attrition_pct && `퇴사 ${F(K.attrition_pct.exits)}명`),
    card('early_exit_pct', F(K.early_exit_pct && K.early_exit_pct.value, 1), '퇴사자 중 재직 1년 미만'),
    card('monthly_cost_krw', won(K.monthly_cost_krw && K.monthly_cost_krw.value), K.monthly_cost_krw && `${E(K.monthly_cost_krw.month)} · 기본연봉+목표 PBB ÷ 12 (추정)`),
    card('per_head_monthly_krw', K.per_head_monthly_krw && won(K.per_head_monthly_krw.value), '고정 OT 포함 기본연봉 기준 (추정)'),
    card('open_to', F(K.open_to.value), '오픈 · 진행 · 오퍼 · 수락')].filter(Boolean);
  const box = id => `<div id="xv-${id}"></div>`;
  el.innerHTML = `${head}${D.callout(`기준일 ${E(p.as_of)} · ${E(p.data_note)} · ${p.notes.map(E).join(' · ')}`)}
    ${D.stats(kpis, {n: Math.min(kpis.length, 7)})}
    <div class="grid2"><div class="panel">${D.sec('인력 추이', {sub: '월말 재직 인원 · 점선 = 전망(과거 흐름 지속 가정)'})}<div class="chart" id="xv-hc"></div></div>
      <div class="panel">${D.sec('조직별 인력 및 인건비', {sub: `본부 · 현재 / 목표 / 전망${p.comp_visible ? ' · 월 인건비(추정, n≥5만)' : ''}`})}${box('org')}</div></div>
    <div class="grid3"><div class="panel">${D.sec('채용 현황', {sub: p.recruiting ? `${E(p.recruiting.plan_id)} · 스냅샷 ${E(p.recruiting.snapshot_as_of)}` : ''})}${box('rec')}</div>
      <div class="panel">${D.sec('퇴사 현황', {sub: '최근 12개월 월별'})}<div class="chart" id="xv-ex" style="height:200px"></div>${box('exs')}</div>
      <div class="panel">${D.sec('평가·보상 진행')}${box('pc')}</div></div>
    <div class="panel">${p.outlook ? D.sec('핵심 인사 이슈 · 전망', {sub: '먼저 볼 항목 3~5건 · 긴급 → 주의 순서 · 실제·확정·예측·가정 구분', acts: '<a class="btn sm" href="outlook.html">전체 분석 →</a>'})
      : D.sec('예측 및 분석', {sub: '규칙 기반 (AI 아님) · 원인 판정 없음', acts: '<a class="btn sm" href="summary.html">People Analytics →</a>'})}${box('ins')}</div>
    <div class="grid2"><div class="panel">${D.sec('주요 인사 변화', {sub: '예정된 입·퇴사 (30일)'})}${box('chg')}</div>
      <div class="panel">${D.sec('리스크 및 확인 필요 사항', {sub: '기준에 해당하는 사실만 (점수 없음)'})}${box('risk')}</div></div>`;
  const $ = id => document.getElementById('xv-' + id);
  if (p.trend && p.trend.history.length) {
    const hs = p.trend.history, xs = [...hs.map(x => x.month), ...p.trend.forecast.map(r => r.month)];
    App.chart($('hc'), {tooltip: {trigger: 'axis'}, legend: {data: ['실적', '전망'], top: 0}, xAxis: {type: 'category', data: xs}, yAxis: {type: 'value', scale: true},
      series: [{name: '실적', type: 'line', data: hs.map(x => x.hc), symbolSize: 4, lineStyle: {width: 2}},
        {name: '전망', type: 'line', data: [...hs.slice(0, -1).map(() => null), hs[hs.length - 1].hc, ...p.trend.forecast.map(r => r.hc)], lineStyle: {type: 'dashed', width: 2}, symbolSize: 4}]});
  } else $('hc').innerHTML = D.empty('추이 데이터 없음');
  $('org').innerHTML = p.org ? App.table([{key: 'name', label: '본부'}, {key: 'headcount', label: '현재', num: 1}, {key: 'target', label: '목표', num: 1},
    {key: 'proj', label: '전망 (최근 12개월)', num: 1, render: u => F(u.proj, 0)},
    ...(p.comp_visible ? [{key: 'monthly_cost_krw', label: '월 인건비', num: 1, render: u => u.cost_hidden ? '<span class="blank">비공개(n<5)</span>' : App.won(u.monthly_cost_krw)}] : [])], p.org) : D.empty('권한 또는 데이터 없음');
  const r = p.recruiting;
  $('rec').innerHTML = r ? D.stats([{label: '승인 TO', value: F(r.approved)}, {label: '충원(입사 완료)', value: F(r.filled), sub: `충원율 ${F(r.fill_rate_pct, 1)}%`}], {n: 2})
    + D.dist(Object.keys(r.status_counts).map(k => ({label: k, n: r.status_counts[k]})), {label: 'TO 진행 상태'}) + `<div class="hint">승인→수락 중앙값 ${F(r.median_days)}일 · <a href="recruiting.html">채용 관리 →</a></div>` : D.empty('게시된 스냅샷 없음');
  if (p.exits_monthly) { const m = p.exits_monthly;
    App.chart($('ex'), {grid: {left: 32, right: 8, top: 24, bottom: 28}, legend: {top: 0, data: ['자발', '기타']}, xAxis: {type: 'category', data: m.map(x => x.month.slice(2))}, yAxis: {type: 'value', minInterval: 1},
      series: [{name: '자발', type: 'bar', stack: 'x', data: m.map(x => x.voluntary)}, {name: '기타', type: 'bar', stack: 'x', data: m.map(x => x.exits - x.voluntary)}]});
    $('exs').innerHTML = `<div class="hint">12개월 퇴사 ${F(m.reduce((a, x) => a + x.exits, 0))}명 (자발 ${F(m.reduce((a, x) => a + x.voluntary, 0))}) · <a href="attrition.html">퇴사 분석 →</a></div>`; }
  else $('ex').innerHTML = D.empty('권한 또는 데이터 없음');
  const pc = p.perf;
  $('pc').innerHTML = pc ? `${D.stats([{label: `${pc.year}년 평가 완료율`, value: F(pc.completion_pct, 1), unit: '%', meter: pc.completion_pct, sub: `확정 ${F(pc.final)} / 대상 ${F(pc.n)}`}], {n: 1})}
      <div class="hint">${E(pc.grade_year)}년 확정 등급 분포${pc.grade_year !== pc.year ? ' (참고)' : ''}</div>${D.gradeDist(pc.grades)}
      ${pc.round ? `<div class="hint" style="margin-top:8px">최근 연봉조정: ${E(pc.round.name)} · 효력 ${E(pc.round.effective_date)}${pc.round.applied_increase_krw !== undefined ? ` · 반영 증가액 ${App.won(pc.round.applied_increase_krw)}` : ''}</div>` : ''}` : D.empty('권한 또는 데이터 없음');
  const c = p.changes;
  $('chg').innerHTML = D.stats([{label: '입사 예정', value: F(c.hires)}, {label: '퇴사 예정', value: F(c.exits)}], {n: 2})
    + (c.events.length ? App.table([{key: 'date', label: '예정일'}, {key: 'type', label: '구분'}, {key: 'org', label: '조직'}], c.events) : D.empty('30일 내 예정 없음'));
  const fr = p.forecast_range;
  $('ins').innerHTML = p.outlook && window.OutlookView ? OutlookView.top(p.outlook) + `<div class="hint">${p.ai_available ? 'AI 해석은 전망·대응 화면에서 요청할 수 있습니다 (집계값만 전송).' : 'AI 해석: 서버에 API 키가 설정되지 않아 규칙 기반 요약만 표시합니다.'}</div>` : `${fr ? `<div class="ds-stat" style="margin-bottom:10px"><span>${E(fr.year)}년 말 인원 전망</span><b>${F(fr.min, 0)}~${F(fr.max, 0)}<small>명</small></b><em>과거 흐름 지속 가정 · 두 방식의 범위 (현재 ${F(K.headcount.value)}명)</em></div>` : ''}
    <ol class="bl">${p.rules.map(x => `<li><b>${E(x.title)}</b> ${E(x.detail)} <span class="muted">· ${E(x.basis)}</span></li>`).join('')}</ol>
    <div class="hint">${p.ai_available ? 'AI 해석은 People Analytics 요약에서 요청할 수 있습니다 (집계값만 전송).' : 'AI 해석: 서버에 API 키가 설정되지 않아 규칙 기반 요약만 표시합니다.'}</div>`;
  $('risk').innerHTML = p.risks.length ? `<ul class="list-plain">${p.risks.map(x => `<li><span><b>${E(x.title)}</b><br><span class="muted">${E(x.detail)} · 기준: ${E(x.rule)}</span></span>${x.href ? `<a class="r" href="${E(x.href)}">보기</a>` : ''}</li>`).join('')}</ul>` : D.empty('표시할 확인 사항 없음');
};
